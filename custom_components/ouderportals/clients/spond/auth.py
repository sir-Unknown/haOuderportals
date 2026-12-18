"""Authentication against the Spond API.

`POST auth2/login` with the e-mail address and password returns an
`accessToken` (`{token, expiration}`, valid for less than a day), sent as a
bearer token, and a `refreshToken`. An expired or rejected access token is
renewed with `POST auth2/login/refresh` (`{"value": refreshToken}`); when that
is refused too, the client signs in again with the credentials.

With two-factor authentication, the sign-in returns a challenge (`token`, and
`phoneNumber` or `channel`) instead of tokens; `POST auth2/2fa/verify` with
that token and the code Spond sent returns the tokens. Inferred: the refresh
and verify requests and their answers come from the Android app (4.68.1), not
from a live account.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
import json
import logging
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

from ..errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from ..media import MediaStream, open_media
from .const import API_BASE, LOGIN_PATH, REFRESH_PATH, REQUEST_TIMEOUT, VERIFY_PATH

_LOGGER = logging.getLogger(__name__)

_TRANSPORT_ERRORS = (ClientError, TimeoutError)
# Renew the access token this long before it expires.
_EXPIRY_MARGIN = timedelta(minutes=1)
# Bounds of the HTTP status classes.
_SUCCESS = 200
_REDIRECT = 300
_CLIENT_ERROR = 400
_SERVER_ERROR = 500


def _parse_token(value: Any) -> tuple[str, datetime | None] | None:
    """Return the token and its expiry from an `accessToken` value.

    Like `passwordToken`, it may be `{token, expiration}`; a plain string is
    accepted too.
    """
    if isinstance(value, str) and value:
        return value, None
    if isinstance(value, dict) and isinstance(token := value.get("token"), str):
        expiration = value.get("expiration")
        expires = None
        if isinstance(expiration, str):
            try:
                expires = datetime.fromisoformat(expiration)
            except ValueError:
                expires = None
        return (token, expires) if token else None
    return None


class SpondAuth:
    """Sign in to Spond and make authenticated requests.

    Pass `username` (the e-mail address) and `password`, and optionally a
    stored `token` to resume a session. Store `auth.token` after requests: it
    is the refresh token, which outlives the access token.
    """

    def __init__(
        self,
        session: ClientSession,
        *,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
    ) -> None:
        """Initialize the authentication."""
        self._session = session
        self._username = username
        self._password = password
        self._access_token: str | None = None
        self._expires_at: datetime | None = None
        self._refresh_token = token
        # The token of a two-factor challenge, until it is answered.
        self._challenge: str | None = None
        self._lock = asyncio.Lock()
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)

    @property
    def token(self) -> str | None:
        """Return the token to store and pass as `token=` next time.

        The refresh token; like the app, the access token when Spond sent none.
        """
        return self._refresh_token or self._access_token

    @property
    def token_expires_at(self) -> datetime | None:
        """Return when the access token expires, if Spond said so."""
        return self._expires_at

    async def async_login(self, code: str | None = None) -> None:
        """Sign in, with the stored token or else the e-mail address and password.

        Raises `PortalVerificationRequiredError` when Spond sent a code for
        two-factor authentication: call again with `code=`, on the same
        instance. Without a pending challenge a code is not sent: signing in
        again makes Spond send a new code.
        """
        async with self._lock:
            if code is not None and self._challenge is not None:
                await self._async_verify(self._challenge, code)
            else:
                await self._async_renew()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        write: bool = False,
    ) -> Any:
        """Make an authenticated request and return the decoded JSON.

        A token Spond rejects (401) is renewed once; nothing else is retried:
        after a network error, a timeout or a server error, a `write` may have
        been carried out. A 403, or a 4xx answer to a `write`, raises
        `PortalApiError`.
        """
        token = await self._async_token()
        status, data = await self._async_send(method, path, params, json_body, token)
        if status == 401:
            _LOGGER.debug("Token rejected, renewing it")
            token = await self._async_replace_token(token)
            status, data = await self._async_send(
                method, path, params, json_body, token
            )
        if status == 401:
            msg = "Spond rejected the token"
            raise PortalAuthError(msg)
        if status == 403:
            msg = f"{path} is not available to this account ({status})"
            raise PortalApiError(msg, status=status)
        if write and _CLIENT_ERROR <= status < _SERVER_ERROR:
            msg = f"Spond refused the request with {status}"
            raise PortalApiError(msg, status=status)
        if not _SUCCESS <= status < _REDIRECT:
            # Use only the resource name, not IDs, query parameters or content.
            resource = path.partition("/")[0]
            msg = f"Spond returned {status} for {method} {resource}"
            raise PortalConnectionError(msg)
        return data

    @property
    def _expired(self) -> bool:
        expires = self._expires_at
        if expires is None:
            return False
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        return datetime.now(UTC) >= expires - _EXPIRY_MARGIN

    @property
    def _has_credentials(self) -> bool:
        return self._username is not None and self._password is not None

    @asynccontextmanager
    async def open_media(self, url: str) -> AsyncIterator[MediaStream]:
        """Start downloading a file, like a photo of a post.

        A URL of the API gets the token, as an API request does; other hosts,
        like Spond's image servers, get none. Inferred, not yet seen.
        """
        headers = None
        if URL(url).host == URL(API_BASE).host:
            headers = {"Authorization": f"Bearer {await self._async_token()}"}
        async with open_media(self._session, url, headers) as stream:
            yield stream

    async def _async_token(self) -> str:
        """Return the access token, renewed first when missing or expiring."""
        async with self._lock:
            if self._access_token is None or self._expired:
                await self._async_renew()
            assert self._access_token is not None
            return self._access_token

    async def _async_replace_token(self, rejected: str) -> str:
        """Renew the access token, unless another request already did."""
        async with self._lock:
            if self._access_token == rejected:
                await self._async_renew()
            assert self._access_token is not None
            return self._access_token

    async def _async_renew(self) -> None:
        """Renew with the refresh token; sign in again when it is refused."""
        if self._refresh_token is not None:
            status, data = await self._async_post(
                REFRESH_PATH, {"value": self._refresh_token}
            )
            if status == _SUCCESS:
                self._store_tokens(data)
                return
            if not _CLIENT_ERROR <= status < _SERVER_ERROR:
                msg = f"Spond token refresh returned {status}"
                raise PortalConnectionError(msg)
            _LOGGER.debug("Refresh token refused (%s), signing in again", status)
            self._refresh_token = None
        if not self._has_credentials:
            msg = "Spond rejected the token and there are no credentials"
            raise PortalAuthError(msg)
        await self._async_password_login()

    async def _async_password_login(self) -> None:
        self._challenge = None
        status, data = await self._async_post(
            LOGIN_PATH, {"email": self._username, "password": self._password}
        )
        if _CLIENT_ERROR <= status < _SERVER_ERROR:
            msg = f"Spond refused the sign-in ({status})"
            raise PortalAuthError(msg)
        if status != _SUCCESS:
            msg = f"Spond sign-in returned {status}"
            raise PortalConnectionError(msg)
        if (
            isinstance(data, dict)
            and "accessToken" not in data
            and isinstance(challenge := data.get("token"), str)
            and challenge
        ):
            self._challenge = challenge
            msg = "Spond sent a code for two-factor authentication"
            raise PortalVerificationRequiredError(msg)
        self._store_tokens(data)

    async def _async_verify(self, challenge: str, code: str) -> None:
        status, data = await self._async_post(
            VERIFY_PATH, {"token": challenge, "code": code}
        )
        if _CLIENT_ERROR <= status < _SERVER_ERROR:
            msg = f"Spond refused the code ({status})"
            raise PortalVerificationRequiredError(msg)
        if status != _SUCCESS:
            msg = f"Spond code verification returned {status}"
            raise PortalConnectionError(msg)
        self._challenge = None
        self._store_tokens(data)

    def _store_tokens(self, data: Any) -> None:
        """Take the tokens of a sign-in, verification or refresh answer."""
        if not isinstance(data, dict):
            data = {}
        parsed = _parse_token(data.get("accessToken"))
        if parsed is None:
            msg = "Spond returned no access token"
            raise PortalAuthError(msg)
        self._access_token, self._expires_at = parsed
        if (refresh := _parse_token(data.get("refreshToken"))) is not None:
            self._refresh_token = refresh[0]

    async def _async_post(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        """POST to an unauthenticated path; return the status and the JSON."""
        try:
            async with self._session.post(
                API_BASE + path, json=body, timeout=self._timeout
            ) as resp:
                status = resp.status
                content = await resp.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with Spond: {err!r}"
            raise PortalConnectionError(msg) from err
        if status != _SUCCESS:
            return status, None
        try:
            return status, json.loads(content)
        except ValueError as err:
            msg = "Spond returned an invalid sign-in response"
            raise PortalConnectionError(msg) from err

    async def _async_send(
        self,
        method: str,
        path: str,
        params: dict[str, str] | None,
        json_body: Any,
        token: str,
    ) -> tuple[int, Any]:
        """Send a request; return the status and, on success, the JSON."""
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        try:
            async with self._session.request(
                method,
                API_BASE + path,
                params=params,
                json=json_body,
                headers=headers,
                timeout=self._timeout,
            ) as resp:
                status = resp.status
                content = await resp.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with Spond: {err!r}"
            raise PortalConnectionError(msg) from err
        if not _SUCCESS <= status < _REDIRECT or not content:
            return status, None
        try:
            return status, json.loads(content)
        except ValueError as err:
            msg = "Spond returned an invalid JSON response"
            raise PortalConnectionError(msg) from err
