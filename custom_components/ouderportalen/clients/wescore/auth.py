"""Authentication against WeScore: sign-in, token renewal and GraphQL requests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout

from ..errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from .const import (
    API_URL,
    GUARDIAN_PERMISSION,
    LOGIN_USER,
    LOGOUT_USER,
    ME,
    REQUEST_TIMEOUT,
    TOKEN_HEADER,
)

_LOGGER = logging.getLogger(__name__)

# A subdomain label, like `swimschool` of `swimschool.we-score.nl`.
_SCHOOL_PATTERN = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

# Categories of GraphQL errors that mean the access token is missing,
# expired or lacks the abilities for a field. The web app signs out on both.
_AUTH_CATEGORIES = frozenset({"authentication", "authorization"})

# HTTP statuses that mean the session is not accepted (419: session expired).
_AUTH_STATUSES = frozenset({401, 403, 419})

# Network failures, timeouts and undecodable JSON bodies.
_TRANSPORT_ERRORS = (ClientError, TimeoutError, ValueError)


class _TokenRejectedError(Exception):
    """The API refused the access token, or the token lacks an ability."""

    def __init__(self, message: str, category: str | None) -> None:
        super().__init__(message)
        self.category = category


def _codes(category: str | None) -> list[str]:
    """Return the GraphQL error category as the codes of an API error."""
    return [category] if category else []


@dataclass(slots=True, frozen=True)
class _Response:
    """A decoded GraphQL response and the access token sent along, if any."""

    payload: dict[str, Any]
    token: str | None


def _as_object(data: Any, what: str) -> dict[str, Any]:
    """Return a JSON object, or raise for any other JSON value."""
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response: expected a JSON object"
        raise PortalConnectionError(msg)
    return data


def _errors(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the GraphQL errors of a response."""
    errors = payload.get("errors")
    if not isinstance(errors, list):
        return []
    return [error for error in errors if isinstance(error, dict)]


def _category(error: dict[str, Any]) -> str | None:
    """Return the Lighthouse category of a GraphQL error, like `validation`."""
    extensions = error.get("extensions")
    if isinstance(extensions, dict):
        category = extensions.get("category")
        if isinstance(category, str):
            return category
    return None


def _error_text(errors: list[dict[str, Any]]) -> str:
    """Return the messages of GraphQL errors as one line."""
    messages = [m for e in errors if isinstance(m := e.get("message"), str) and m]
    return "; ".join(messages) or "Unknown GraphQL error"


def _api_error(errors: list[dict[str, Any]], category: str | None) -> PortalApiError:
    """Return the error for refused GraphQL errors, with their explanation.

    Like the web app, take the `reason` and the `validation` messages per
    input field from the extensions of the first error.
    """
    extensions = errors[0].get("extensions")
    if not isinstance(extensions, dict):
        extensions = {}
    reason = extensions.get("reason")
    if not isinstance(reason, str) or not reason:
        reason = None
    fields = extensions.get("validation")
    validation = {
        field: [m for m in messages if isinstance(m, str)]
        for field, messages in (fields.items() if isinstance(fields, dict) else ())
        if isinstance(messages, list)
    }
    parts = [] if reason is None else [reason]
    parts += [f"{field}: {', '.join(m)}" for field, m in validation.items() if m]
    text = _error_text(errors)
    if parts:
        text = f"{text} ({'; '.join(parts)})"
    details: dict[str, Any] = {"validation": validation}
    if reason is not None:
        details["reason"] = reason
    codes = [code for code in (category, reason) if code]
    return PortalApiError(text, codes=codes, details=details)


class WeScoreAuth:
    """Sign in to the WeScore parent app of a swim school and make requests.

    `school` is the subdomain of the parent app of the swim school: `example`
    for `https://example.we-score.nl`. Pass an `access_token` from an earlier
    session, or an `email` and `password`, or both. The API can renew the
    token in any response; read `access_token` afterwards and store it.
    """

    def __init__(
        self,
        session: ClientSession,
        school: str,
        *,
        email: str | None = None,
        password: str | None = None,
        access_token: str | None = None,
    ) -> None:
        """Initialize the authentication."""
        school = school.strip().lower()
        if not _SCHOOL_PATTERN.fullmatch(school):
            msg = (
                f"Invalid school {school!r}: use the subdomain of <school>.we-score.nl"
            )
            raise ValueError(msg)
        self._session = session
        self._school = school
        self._url = API_URL.format(school=school)
        self._email = email
        self._password = password
        self._access_token = access_token or None
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)
        self._lock = asyncio.Lock()

    @property
    def school(self) -> str:
        """Return the subdomain of the swim school."""
        return self._school

    @property
    def access_token(self) -> str | None:
        """Return the current access token, if signed in."""
        return self._access_token

    async def async_get_access_token(self) -> str:
        """Return the access token, signing in when there is none."""
        token, _ = await self._async_token()
        return token

    async def async_login(self) -> None:
        """Sign in with the email and password, replacing the access token."""
        if not self._has_credentials:
            msg = "No credentials to sign in"
            raise PortalAuthError(msg)
        await self._async_renew(self._access_token)

    async def async_logout(self) -> None:
        """Sign out; the access token is invalid afterwards."""
        async with self._lock:
            token, self._access_token = self._access_token, None
        if token is None:
            return
        try:
            await self._async_execute(LOGOUT_USER, None, token)
        except _TokenRejectedError:
            _LOGGER.debug("Access token was already invalid at sign-out")

    async def request(
        self, query: str, variables: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a GraphQL query and return its `data`.

        A rejected access token is renewed once, with the email and
        password, before giving up. Network errors, timeouts and server
        errors are never retried: a mutation is only sent again after the
        API refused the token.
        """
        token, fresh = await self._async_token()
        try:
            return await self._async_execute(query, variables, token)
        except _TokenRejectedError as err:
            # A token that still works for `me` lacks an ability for this
            # query: signing in again would not change that.
            if fresh or await self._async_token_works(token):
                raise PortalApiError(str(err), codes=_codes(err.category)) from None
            _LOGGER.debug("Access token rejected, signing in again")
        token = await self._async_renew(token)
        try:
            return await self._async_execute(query, variables, token)
        except _TokenRejectedError as err:
            raise PortalApiError(str(err), codes=_codes(err.category)) from None

    @property
    def _has_credentials(self) -> bool:
        return bool(self._email and self._password)

    async def _async_token(self) -> tuple[str, bool]:
        """Return the access token and whether it was just obtained."""
        if (token := self._access_token) is not None:
            return token, False
        return await self._async_renew(None), True

    async def _async_renew(self, rejected: str | None) -> str:
        """Sign in again, unless another request already replaced `rejected`."""
        async with self._lock:
            current = self._access_token
            if current is not None and current != rejected:
                return current
            self._access_token = None
            if not self._has_credentials:
                msg = (
                    "No access token and no credentials to sign in"
                    if rejected is None
                    else "Access token rejected and no credentials to sign in again"
                )
                raise PortalAuthError(msg)
            self._access_token = await self._async_login()
            return self._access_token

    async def _async_token_works(self, token: str) -> bool:
        """Return whether the API accepts the access token for `me`."""
        try:
            await self._async_execute(ME, None, token)
        except _TokenRejectedError:
            return False
        return True

    async def _async_post(
        self, query: str, variables: dict[str, Any] | None, token: str | None
    ) -> _Response:
        """Post a GraphQL document; return the decoded response."""
        headers = {"Accept": "application/json"}
        if token is not None:
            headers[TOKEN_HEADER] = token
        try:
            async with self._session.post(
                self._url,
                json={"query": query, "variables": variables or {}},
                headers=headers,
                timeout=self._timeout,
            ) as resp:
                if resp.status in _AUTH_STATUSES:
                    msg = f"API returned {resp.status}"
                    raise _TokenRejectedError(msg, None)
                if resp.status != 200:
                    msg = f"API returned {resp.status}"
                    raise PortalConnectionError(msg)
                payload = await resp.json()
                new_token = resp.headers.get(TOKEN_HEADER) or None
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the WeScore API: {err!r}"
            raise PortalConnectionError(msg) from err
        return _Response(_as_object(payload, "GraphQL"), new_token)

    async def _async_execute(
        self, query: str, variables: dict[str, Any] | None, token: str
    ) -> dict[str, Any]:
        """Run a GraphQL document with an access token; return its `data`."""
        response = await self._async_post(query, variables, token)
        if response.token not in (None, token) and self._access_token == token:
            _LOGGER.debug("API renewed the access token")
            self._access_token = response.token

        if errors := _errors(response.payload):
            text = _error_text(errors)
            categories = [_category(error) for error in errors]
            if auth := next((c for c in categories if c in _AUTH_CATEGORIES), None):
                raise _TokenRejectedError(text, auth)
            if "internal" in categories:
                raise PortalConnectionError(f"API error: {text}")
            raise _api_error(errors, categories[0])
        return _as_object(response.payload.get("data"), "GraphQL data")

    async def _async_login(self) -> str:
        """Sign in with the email and password; return the access token."""
        assert self._email is not None
        assert self._password is not None

        try:
            response = await self._async_post(
                LOGIN_USER, {"email": self._email, "password": self._password}, None
            )
        except _TokenRejectedError as err:
            msg = f"Sign-in failed: {err}"
            raise PortalAuthError(msg) from None

        if errors := _errors(response.payload):
            text = _error_text(errors)
            if any(_category(error) == "internal" for error in errors):
                raise PortalConnectionError(f"Sign-in failed: {text}")
            raise PortalAuthError(f"Sign-in failed: {text}")

        data = _as_object(response.payload.get("data"), "sign-in")
        login = _as_object(data.get("loginUser"), "sign-in")
        if next_step := login.get("next_step"):
            msg = f"Sign-in needs a second step ({next_step}), which is not supported"
            raise PortalAuthError(msg)

        user = login.get("user")
        permissions = user.get("permissions") if isinstance(user, dict) else None
        if isinstance(permissions, list) and GUARDIAN_PERMISSION not in permissions:
            msg = "The account has no access to the parent app"
            raise PortalAuthError(msg)

        token = login.get("access_token")
        if not isinstance(token, str) or not token:
            token = response.token
        if token is None:
            msg = "Sign-in response did not contain an access token"
            raise PortalConnectionError(msg)
        _LOGGER.debug("Signed in to %s", self._school)
        return token
