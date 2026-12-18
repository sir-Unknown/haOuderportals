"""Authentication with a Konnect ouderportaal tenant.

`PUT /auth-api/login` with username and password returns a short-lived JWT
(`authToken`, expiry in `expiration` as epoch milliseconds) and sets a
`__Host-refresh_token` cookie. `PUT /auth-api/token` with the JWT and that
cookie returns a new JWT. When renewing fails, the library signs in again.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import re
import time
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout
from yarl import URL

from ..errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)

REFRESH_COOKIE = "__Host-refresh_token"
API_PREFIX = "/restservices-parent"
# Renew the token this many seconds before it expires.
_EXPIRY_MARGIN = 60
# Assumed token lifetime when the portal does not send `expiration`.
_DEFAULT_LIFETIME = 15 * 60
_DEFAULT_TIMEOUT = ClientTimeout(total=30)
# Media can be large: limit the time per network operation, not in total.
_MEDIA_TIMEOUT = ClientTimeout(sock_connect=30, sock_read=30)
# Size of the chunks a media stream yields by default, in bytes.
_MEDIA_CHUNK_SIZE = 64 * 1024
_TENANT_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
# Login message codes that need a step on the website.
_VERIFICATION_CODES = frozenset(
    {
        "login.result.blocked",
        "login.result.second_factor_update_app",
        "login.result.login_code_mail_unavailable",
    }
)
_TRANSPORT_ERRORS = (ClientError, TimeoutError)


def _message_codes(data: Any) -> list[str]:
    """Return the message codes of an API error response."""
    messages = data.get("messages") if isinstance(data, dict) else None
    if not isinstance(messages, list):
        return []
    return [
        code
        for message in messages
        if isinstance(message, dict)
        and isinstance(code := message.get("messageCode"), str)
    ]


def unwrap(data: Any, path: str, *, write: bool = False) -> Any:
    """Return the payload of a `{result, payload, messages}` envelope.

    Some envelopes carry extra keys next to the payload (the booking overview
    adds `availableCareTypes`); those are dropped. Responses without the
    envelope are returned as is. An envelope with `result: false` is an
    error: for a `write` the portal refused the request
    (`PortalApiError`), otherwise the response is unusable.
    """
    if isinstance(data, dict) and {"result", "payload"} <= data.keys():
        if data.get("result") is False:
            codes = _message_codes(data)
            if write:
                msg = f"{path} was refused: {codes}"
                raise PortalApiError(msg, codes=codes)
            msg = f"{path} returned an error: {codes}"
            raise PortalConnectionError(msg)
        return data["payload"]
    return data


class MediaStream:
    """A media file being downloaded; read it inside `open_media`."""

    def __init__(self, response: ClientResponse) -> None:
        """Initialize the stream."""
        self._response = response

    @property
    def content_type(self) -> str:
        """Return the MIME type of the file, like `image/jpeg`."""
        return self._response.content_type

    @property
    def content_length(self) -> int | None:
        """Return the size of the file in bytes, if the server sent it."""
        return self._response.content_length

    async def iter_chunks(
        self, chunk_size: int = _MEDIA_CHUNK_SIZE
    ) -> AsyncIterator[bytes]:
        """Yield the content of the file in chunks of at most `chunk_size`."""
        try:
            async for chunk in self._response.content.iter_chunked(chunk_size):
                yield chunk
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise PortalConnectionError(msg) from err

    async def read(self) -> bytes:
        """Return the whole content of the file."""
        try:
            return await self._response.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise PortalConnectionError(msg) from err


class OuderportaalAuth:
    """Sign in to an ouderportaal tenant and make authenticated requests.

    The tenant is the subdomain of `https://<tenant>.ouderportaal.nl`.
    """

    def __init__(
        self,
        session: ClientSession,
        tenant: str,
        *,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
        timeout: ClientTimeout = _DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the authentication.

        `token` is the refresh cookie of an earlier session (`auth.token`).
        """
        tenant = tenant.strip().lower()
        if not _TENANT_RE.match(tenant):
            msg = f"Not a valid tenant name: {tenant!r}"
            raise ValueError(msg)
        self._session = session
        self.tenant = tenant
        self.base_url = f"https://{tenant}.ouderportaal.nl"
        self._username = username
        self._password = password
        self._timeout = timeout
        self._token: str | None = None
        self._expires_at = 0.0
        self._refresh_cookie = token or None
        self._lock = asyncio.Lock()

    @property
    def token(self) -> str | None:
        """Return the refresh cookie, to store and pass as `token=` next time.

        Renewing with only the cookie, without the access token of the earlier
        session, is inferred; when the portal refuses it, the client signs in
        with the credentials.
        """
        return self._refresh_cookie

    async def async_login(self) -> None:
        """Sign in with username and password.

        Raises `PortalVerificationRequiredError` when the portal asks
        for a second factor, a captcha or a password reset.
        """
        if self._username is None or self._password is None:
            msg = "No credentials to sign in with"
            raise PortalAuthError(msg)
        body = {
            "username": self._username,
            "password": self._password,
            "childMinder": False,
            "secondFactorSupported": False,
        }
        status, data = await self._async_put_auth("login", body)
        codes = _message_codes(data)
        if status in (400, 401, 403):
            if _VERIFICATION_CODES.intersection(codes):
                msg = f"Login needs a step on the website: {codes}"
                raise PortalVerificationRequiredError(msg)
            msg = f"Login rejected: {codes or status}"
            raise PortalAuthError(msg)
        if status != 200 or not isinstance(data, dict):
            msg = f"Login returned {status}"
            raise PortalConnectionError(msg)
        if data.get("secondFactorRequired"):
            msg = "Login needs a second factor; sign in on the website first"
            raise PortalVerificationRequiredError(msg)
        if data.get("mustResetPassword"):
            msg = "Login needs a password reset; sign in on the website first"
            raise PortalVerificationRequiredError(msg)
        self._store(data, "login")

    async def async_logout(self) -> None:
        """End the session on the portal and forget the token."""
        if self._token is not None:
            await self._async_put_auth("logout", {}, authenticated=True)
        self._token = None
        self._expires_at = 0.0
        self._refresh_cookie = None

    async def async_get_access_token(self) -> str:
        """Return a valid token; renew it or sign in again when needed."""
        async with self._lock:
            if self._token is not None and time.time() < self._expires_at:
                return self._token
            if not await self._async_renew():
                await self.async_login()
            assert self._token is not None
            return self._token

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        write: bool = False,
    ) -> Any:
        """Make an authenticated parent API request and return its payload.

        `path` is relative to `/restservices-parent`. A rejected token is
        renewed once before giving up. Nothing else is retried: after a
        network error, a timeout or a server error, a `write` may have been
        carried out. A write the portal refuses raises `PortalApiError`.
        """
        status, data = await self._async_send(method, path, params, json)
        if status == 401:
            self._expires_at = 0.0
            status, data = await self._async_send(method, path, params, json)
        if status == 401:
            msg = f"{path} returned {status}"
            raise PortalAuthError(msg)
        if status == 403:
            # A part of the portal the organisation did not enable for the
            # account; signing in again does not help.
            msg = f"{path} is not available to this account ({status})"
            raise PortalApiError(msg, status=status)
        if status != 200:
            msg = f"{path} returned {status}"
            raise PortalConnectionError(msg)
        return unwrap(data, path, write=write)

    @asynccontextmanager
    async def open_media(self, url: str) -> AsyncIterator[MediaStream]:
        """Start downloading a file from a signed media URL.

        Media URLs carry their own signature, so no token is sent, and the URL
        is sent as is: re-encoding it would invalidate the signature. Each
        network operation times out separately, so large files can take longer
        than one API request.
        """
        try:
            resp = await self._session.get(
                URL(url, encoded=True), timeout=_MEDIA_TIMEOUT
            )
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise PortalConnectionError(msg) from err
        try:
            if resp.status != 200:
                msg = f"Media download returned {resp.status}"
                raise PortalConnectionError(msg)
            yield MediaStream(resp)
        finally:
            resp.release()

    async def download(self, url: str) -> bytes:
        """Download a file from a signed media URL and return its content."""
        async with self.open_media(url) as media:
            return await media.read()

    async def _async_send(
        self, method: str, path: str, params: dict[str, str] | None, json: Any
    ) -> tuple[int, Any]:
        """Send an API request; return the status and, on success, the JSON."""
        token = await self.async_get_access_token()
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        try:
            async with self._session.request(
                method,
                f"{self.base_url}{API_PREFIX}{path}",
                headers=headers,
                params=params,
                json=json,
                timeout=self._timeout,
            ) as resp:
                if resp.status != 200:
                    return resp.status, None
                return resp.status, await resp.json(content_type=None)
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the portal: {err!r}"
            raise PortalConnectionError(msg) from err

    async def _async_renew(self) -> bool:
        """Renew the token with the refresh cookie; return whether it worked."""
        if self._refresh_cookie is None:
            return False
        status, data = await self._async_put_auth("token", {}, authenticated=True)
        if status in (400, 401, 403):
            return False
        if status != 200:
            msg = f"Token renewal returned {status}"
            raise PortalConnectionError(msg)
        self._store(unwrap(data, "token"), "token")
        return True

    async def _async_put_auth(
        self, endpoint: str, body: dict[str, Any], *, authenticated: bool = False
    ) -> tuple[int, Any]:
        """PUT an auth-api endpoint; return the status and the JSON, if any."""
        headers = {"Accept": "application/json"}
        if authenticated:
            if self._token is not None:
                headers["Authorization"] = f"Bearer {self._token}"
            if self._refresh_cookie is not None:
                headers["Cookie"] = f"{REFRESH_COOKIE}={self._refresh_cookie}"
        try:
            async with self._session.put(
                f"{self.base_url}/auth-api/{endpoint}",
                json=body,
                headers=headers,
                timeout=self._timeout,
            ) as resp:
                self._keep_refresh_cookie(resp)
                try:
                    data = await resp.json(content_type=None)
                except ValueError:
                    data = None
                return resp.status, data
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the portal: {err!r}"
            raise PortalConnectionError(msg) from err

    def _keep_refresh_cookie(self, resp: ClientResponse) -> None:
        if (cookie := resp.cookies.get(REFRESH_COOKIE)) is not None:
            self._refresh_cookie = cookie.value

    def _store(self, data: Any, endpoint: str) -> None:
        """Store the token of a login or renewal response."""
        token = data.get("authToken") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            msg = f"auth-api/{endpoint} returned no token"
            raise PortalConnectionError(msg)
        expiration = data.get("expiration")
        if isinstance(expiration, int | float) and not isinstance(expiration, bool):
            expires_at = expiration / 1000
        else:
            expires_at = time.time() + _DEFAULT_LIFETIME
        self._token = token
        self._expires_at = expires_at - _EXPIRY_MARGIN
