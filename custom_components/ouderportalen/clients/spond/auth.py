"""Authentication against the Spond API.

`POST auth2/login` with the e-mail address and password returns an
`accessToken` (`{token, expiration}`, valid for less than a day), sent as a
bearer token. A token that expired or that Spond rejects (401) is replaced by
signing in again, when the credentials are known; renewing it with the
`refreshToken` is not used, because its request is not known.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import json
import logging
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from .const import API_BASE, LOGIN_PATH, REQUEST_TIMEOUT

_LOGGER = logging.getLogger(__name__)

_TRANSPORT_ERRORS = (ClientError, TimeoutError)
# Sign in again this long before the access token expires.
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

    Pass `email` and `password`, and optionally a stored `access_token` to
    resume a session. Store `auth.access_token` after requests.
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
        self._token = token
        self._expires_at: datetime | None = None
        self._lock = asyncio.Lock()
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)

    @property
    def token(self) -> str | None:
        """Return the access token, to store and pass as `token=` next time."""
        return self._token

    @property
    def token_expires_at(self) -> datetime | None:
        """Return when the access token expires, if Spond said so."""
        return self._expires_at

    async def async_login(self) -> None:
        """Sign in with the e-mail address and password."""
        async with self._lock:
            await self._async_login()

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

        A token Spond rejects (401) is replaced once by signing in again, when
        the credentials are known; nothing else is retried: after a network
        error, a timeout or a server error, a `write` may have been carried
        out. A 403, or a 4xx answer to a `write`, raises `PortalApiError`.
        """
        token = await self._async_token()
        status, data = await self._async_send(method, path, params, json_body, token)
        if status == 401 and self._has_credentials:
            _LOGGER.debug("Token rejected, signing in again")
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
            msg = f"Spond returned {status}"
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

    async def _async_token(self) -> str:
        """Return the token, signing in first when there is none or it expired.

        The access token lives for less than a day; with credentials, an
        expired one is replaced before the request instead of after a 401.
        """
        async with self._lock:
            if self._token is None or (self._has_credentials and self._expired):
                await self._async_login()
            assert self._token is not None
            return self._token

    async def _async_replace_token(self, rejected: str) -> str:
        """Sign in again, unless another request already did."""
        async with self._lock:
            if self._token == rejected:
                await self._async_login()
            assert self._token is not None
            return self._token

    async def _async_login(self) -> None:
        if not self._has_credentials:
            msg = "No credentials to sign in with"
            raise PortalAuthError(msg)
        body = {"email": self._username, "password": self._password}
        try:
            async with self._session.post(
                API_BASE + LOGIN_PATH, json=body, timeout=self._timeout
            ) as resp:
                status = resp.status
                content = await resp.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with Spond: {err!r}"
            raise PortalConnectionError(msg) from err
        if _CLIENT_ERROR <= status < _SERVER_ERROR:
            msg = f"Spond refused the sign-in ({status})"
            raise PortalAuthError(msg)
        if status != _SUCCESS:
            msg = f"Spond sign-in returned {status}"
            raise PortalConnectionError(msg)
        try:
            data = json.loads(content)
        except ValueError as err:
            msg = "Spond returned an invalid sign-in response"
            raise PortalConnectionError(msg) from err
        parsed = (
            _parse_token(data.get("accessToken")) if isinstance(data, dict) else None
        )
        if parsed is None:
            msg = "Spond returned no access token"
            raise PortalAuthError(msg)
        self._token, self._expires_at = parsed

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
