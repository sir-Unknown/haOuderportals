"""Authentication against the JSON API of the KOVnet Ouderapp."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
import json
import logging
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from yarl import URL

from ..errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalError,
    PortalVerificationRequiredError,
)
from ..media import MediaStream, open_media
from .const import (
    API_BASE,
    CODE_ACCESS_DENIED,
    CODE_TWO_FACTOR_REQUIRED,
    CODE_WRONG_CREDENTIALS,
    LOGIN_PATH,
    REQUEST_TIMEOUT,
)
from .models import Account

_LOGGER = logging.getLogger(__name__)

_TRANSPORT_ERRORS = (ClientError, TimeoutError)


def token_expiry(token: str) -> datetime | None:
    """Return when a token expires (its `exp` claim), or None if unreadable.

    The token is only decoded, not verified.
    """
    try:
        part = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        return datetime.fromtimestamp(int(claims["exp"]), UTC)
    except IndexError, KeyError, TypeError, ValueError, OverflowError, OSError:
        return None


def _decode(content: bytes) -> dict[str, Any]:
    """Decode a `{success, code, title, body}` answer."""
    try:
        data = json.loads(content)
    except ValueError as err:
        msg = "KOVnet returned an invalid JSON response"
        raise PortalConnectionError(msg) from err
    if not isinstance(data, dict):
        msg = "KOVnet returned an unexpected response"
        raise PortalConnectionError(msg)
    return data


def _error(answer: dict[str, Any]) -> PortalError:
    """Return the error for a `{"success": false}` answer."""
    code = answer.get("code")
    title = answer.get("title")
    if code == CODE_ACCESS_DENIED:
        return PortalAuthError("KOVnet rejected the token")
    codes = [str(code)] if isinstance(code, int) else []
    message = title if isinstance(title, str) and title else "Unknown error"
    return PortalApiError(f"KOVnet error {code}: {message}", codes=codes)


class KOVnetAuth:
    """Sign in to the KOVnet app API and make authenticated requests.

    KOVnet hands out one bearer token per parent account, valid for about a
    year. Store `auth.token` and pass it as `token=` next time. With `email`
    and `password`, a missing or rejected token is replaced by signing in
    again; an account that uses two-factor sign-in then raises
    `PortalVerificationRequiredError`.
    """

    def __init__(
        self,
        session: ClientSession,
        *,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
        user_id: int | None = None,
    ) -> None:
        """Initialize the authentication.

        `user_id` picks one of the parent accounts of the e-mail address, as
        listed by `async_login`; by default the first one is used.
        """
        self._session = session
        self._username = username
        self._password = password
        self._token = token
        self._user_id = user_id
        self._accounts: list[Account] = []
        # The tokens of the parent accounts of the last sign-in, by user ID.
        self._tokens: dict[int, str] = {}
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)
        self._lock = asyncio.Lock()

    @property
    def token(self) -> str | None:
        """Return the token, to store and pass as `token=` next time.

        It changes when signing in again.
        """
        return self._token

    @property
    def token_expires_at(self) -> datetime | None:
        """Return when the current token expires, if known."""
        return token_expiry(self._token) if self._token else None

    @property
    def user_id(self) -> int | None:
        """Return the user ID of the signed-in account, once known."""
        return self._user_id

    @property
    def accounts(self) -> list[Account]:
        """Return the accounts of the e-mail address, after signing in."""
        return self._accounts

    def select(self, user_id: int) -> None:
        """Switch to another parent account of the last sign-in.

        Signing in again is not needed, so no new code is e-mailed.
        """
        if (token := self._tokens.get(user_id)) is None:
            msg = f"No parent account with user ID {user_id}"
            raise ValueError(msg)
        self._token = token
        self._user_id = user_id

    async def async_login(self, code: str | None = None) -> None:
        """Sign in with e-mail address and password, and the e-mailed code.

        Uses the token of the `user_id` account, or of the first parent
        account; `accounts` lists them all. Raises
        `PortalVerificationRequiredError` when KOVnet e-mailed a code: call
        again with `code=`.
        """
        async with self._lock:
            await self._async_login(code)

    async def request(
        self,
        path: str,
        *,
        params: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        """GET a path of the API, or POST `json_body`; return the `body`.

        A rejected token is replaced once by signing in again, when the
        credentials are known: KOVnet carried out nothing then. A network
        error is not retried, as a POST may have been carried out.
        """
        token = await self._async_valid_token()
        answer = await self._async_send(path, params, token, json_body)
        if (
            not answer.get("success")
            and answer.get("code") == CODE_ACCESS_DENIED
            and self._has_credentials
        ):
            _LOGGER.debug("Token rejected, signing in again")
            token = await self._async_replace_token(token)
            answer = await self._async_send(path, params, token, json_body)
        if not answer.get("success"):
            raise _error(answer)
        return answer.get("body")

    @asynccontextmanager
    async def open_media(self, url: str) -> AsyncIterator[MediaStream]:
        """Start downloading a file, like a newsletter attachment.

        A URL of the KOVnet app gets the token, as an API request does; other
        hosts get none. Inferred: KOVnet's URLs need the token.
        """
        headers = None
        if URL(url).host == URL(API_BASE).host:
            token = await self._async_valid_token()
            headers = {"Authorization": f"Bearer {token}"}
        async with open_media(self._session, url, headers) as stream:
            yield stream

    @property
    def _has_credentials(self) -> bool:
        return self._username is not None and self._password is not None

    async def _async_valid_token(self) -> str:
        """Return the token, signing in first when there is none."""
        if self._token is not None:
            return self._token
        if not self._has_credentials:
            msg = "No token and no credentials to sign in with"
            raise PortalAuthError(msg)
        async with self._lock:
            if self._token is None:
                await self._async_login(None)
        assert self._token is not None
        return self._token

    async def _async_replace_token(self, rejected: str) -> str:
        """Sign in again, unless another request already replaced `rejected`."""
        async with self._lock:
            if self._token == rejected:
                await self._async_login(None)
        assert self._token is not None
        return self._token

    async def _async_send(
        self,
        path: str,
        params: dict[str, str] | None,
        token: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send an authenticated GET, or POST of `json_body`; decode the answer."""
        headers = {"Accept": "application/json", "Authorization": f"Bearer {token}"}
        try:
            async with self._session.request(
                "GET" if json_body is None else "POST",
                API_BASE + path,
                params=params,
                json=json_body,
                headers=headers,
                timeout=self._timeout,
            ) as resp:
                status = resp.status
                content = await resp.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with KOVnet: {err!r}"
            raise PortalConnectionError(msg) from err
        if status in (401, 403):
            msg = f"KOVnet rejected the token ({status})"
            raise PortalAuthError(msg)
        if status != 200:
            msg = f"KOVnet returned {status}"
            raise PortalConnectionError(msg)
        return _decode(content)

    async def _async_login(self, code: str | None) -> None:
        """Sign in and store the token of the chosen parent account."""
        if self._username is None or self._password is None:
            msg = "No credentials to sign in with"
            raise PortalAuthError(msg)
        payload = {"email": self._username, "password": self._password}
        if code is not None:
            payload["code"] = code
        try:
            async with self._session.post(
                API_BASE + LOGIN_PATH,
                json=payload,
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            ) as resp:
                status = resp.status
                content = await resp.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with KOVnet: {err!r}"
            raise PortalConnectionError(msg) from err
        if status != 200:
            msg = f"KOVnet returned {status} while signing in"
            raise PortalConnectionError(msg)

        answer = _decode(content)
        if not answer.get("success"):
            error_code = answer.get("code")
            if error_code == CODE_TWO_FACTOR_REQUIRED and code is None:
                msg = "KOVnet e-mailed a verification code"
                raise PortalVerificationRequiredError(msg)
            if error_code == CODE_WRONG_CREDENTIALS:
                msg = "Wrong e-mail or password"
                raise PortalAuthError(msg)
            msg = f"Sign-in refused (code {error_code}: {answer.get('title')})"
            raise PortalAuthError(msg)

        body = answer.get("body")
        users = body.get("users") if isinstance(body, dict) else None
        # The token of each account; `Account` does not keep it.
        tokens = [
            (Account.from_api(user), user.get("token"))
            for user in users or []
            if isinstance(user, dict)
        ]
        candidates = [
            (account, token)
            for account, token in tokens
            if account.parent_user
            and isinstance(token, str)
            and self._user_id in (None, account.user_id)
        ]
        self._tokens = {
            account.user_id: token
            for account, token in candidates
            if account.user_id is not None
        }
        if not candidates:
            msg = (
                "No parent account found"
                if self._user_id is None
                else f"No parent account with user ID {self._user_id}"
            )
            raise PortalAuthError(msg)
        chosen, token = candidates[0]
        self._accounts = [account for account, _token in tokens]
        self._token = token
        self._user_id = chosen.user_id
