"""Authentication with a Konnect ouderportaal tenant.

`PUT /auth-api/login` with username and password returns a short-lived JWT
(`authToken`, expiry in `expiration` as epoch milliseconds) and sets a
`__Host-refresh_token` cookie. `PUT /auth-api/token` with the JWT and that
cookie returns a new JWT. When renewing fails, the library signs in again.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout

from .exceptions import (
    OuderportaalAuthError,
    OuderportaalConnectionError,
    OuderportaalVerificationRequiredError,
)

REFRESH_COOKIE = "__Host-refresh_token"
API_PREFIX = "/restservices-parent"
# Renew the token this many seconds before it expires.
_EXPIRY_MARGIN = 60
# Assumed token lifetime when the portal does not send `expiration`.
_DEFAULT_LIFETIME = 15 * 60
_DEFAULT_TIMEOUT = ClientTimeout(total=30)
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


def unwrap(data: Any, path: str) -> Any:
    """Return the payload of a `{result, payload, messages}` envelope.

    Some envelopes carry extra keys next to the payload (the booking overview
    adds `availableCareTypes`); those are dropped. Responses without the
    envelope are returned as is.
    """
    if isinstance(data, dict) and {"result", "payload"} <= data.keys():
        if data.get("result") is False:
            msg = f"{path} returned an error: {_message_codes(data)}"
            raise OuderportaalConnectionError(msg)
        return data["payload"]
    return data


class OuderportaalAuth:
    """Sign in to an ouderportaal tenant and make authenticated requests.

    The tenant is the subdomain of `https://<tenant>.ouderportaal.nl`.
    """

    def __init__(
        self,
        session: ClientSession,
        tenant: str,
        username: str,
        password: str,
        *,
        timeout: ClientTimeout = _DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the authentication."""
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
        self._refresh_cookie: str | None = None
        self._lock = asyncio.Lock()

    async def async_login(self) -> None:
        """Sign in with username and password.

        Raises `OuderportaalVerificationRequiredError` when the portal asks
        for a second factor, a captcha or a password reset.
        """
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
                raise OuderportaalVerificationRequiredError(msg)
            msg = f"Login rejected: {codes or status}"
            raise OuderportaalAuthError(msg)
        if status != 200 or not isinstance(data, dict):
            msg = f"Login returned {status}"
            raise OuderportaalConnectionError(msg)
        if data.get("secondFactorRequired"):
            msg = "Login needs a second factor; sign in on the website first"
            raise OuderportaalVerificationRequiredError(msg)
        if data.get("mustResetPassword"):
            msg = "Login needs a password reset; sign in on the website first"
            raise OuderportaalVerificationRequiredError(msg)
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
        self, method: str, path: str, *, params: dict[str, str] | None = None
    ) -> Any:
        """Make an authenticated parent API request and return its payload.

        `path` is relative to `/restservices-parent`. A rejected token is
        renewed once before giving up.
        """
        status, data = await self._async_send(method, path, params)
        if status == 401:
            self._expires_at = 0.0
            status, data = await self._async_send(method, path, params)
        if status in (401, 403):
            msg = f"{path} returned {status}"
            raise OuderportaalAuthError(msg)
        if status != 200:
            msg = f"{path} returned {status}"
            raise OuderportaalConnectionError(msg)
        return unwrap(data, path)

    async def _async_send(
        self, method: str, path: str, params: dict[str, str] | None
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
                timeout=self._timeout,
            ) as resp:
                if resp.status != 200:
                    return resp.status, None
                return resp.status, await resp.json(content_type=None)
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the portal: {err!r}"
            raise OuderportaalConnectionError(msg) from err

    async def _async_renew(self) -> bool:
        """Renew the token with the refresh cookie; return whether it worked."""
        if self._token is None or self._refresh_cookie is None:
            return False
        status, data = await self._async_put_auth("token", {}, authenticated=True)
        if status in (400, 401, 403):
            return False
        if status != 200:
            msg = f"Token renewal returned {status}"
            raise OuderportaalConnectionError(msg)
        self._store(unwrap(data, "token"), "token")
        return True

    async def _async_put_auth(
        self, endpoint: str, body: dict[str, Any], *, authenticated: bool = False
    ) -> tuple[int, Any]:
        """PUT an auth-api endpoint; return the status and the JSON, if any."""
        headers = {"Accept": "application/json"}
        if authenticated:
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
            raise OuderportaalConnectionError(msg) from err

    def _keep_refresh_cookie(self, resp: ClientResponse) -> None:
        if (cookie := resp.cookies.get(REFRESH_COOKIE)) is not None:
            self._refresh_cookie = cookie.value

    def _store(self, data: Any, endpoint: str) -> None:
        """Store the token of a login or renewal response."""
        token = data.get("authToken") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            msg = f"auth-api/{endpoint} returned no token"
            raise OuderportaalConnectionError(msg)
        expiration = data.get("expiration")
        if isinstance(expiration, int | float) and not isinstance(expiration, bool):
            expires_at = expiration / 1000
        else:
            expires_at = time.time() + _DEFAULT_LIFETIME
        self._token = token
        self._expires_at = expires_at - _EXPIRY_MARGIN
