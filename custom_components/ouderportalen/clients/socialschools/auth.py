"""Authentication against Social Schools: login, token refresh and requests."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
import hashlib
import logging
import secrets
from typing import Any
from urllib.parse import parse_qs, urlsplit

from aiohttp import (
    ClientError,
    ClientResponse,
    ClientSession,
    ClientTimeout,
    ContentTypeError,
)
from bs4 import BeautifulSoup
from bs4.element import Tag
from yarl import URL

from .const import (
    API_BASE,
    AUTHORIZATION_ENDPOINT,
    CLIENT_ID,
    OAUTH_BASE,
    REDIRECT_URI,
    REQUEST_TIMEOUT,
    SCOPE,
    TOKEN_ENDPOINT,
)
from .exceptions import (
    SocialSchoolsApiError,
    SocialSchoolsAuthError,
    SocialSchoolsConnectionError,
)

_LOGGER = logging.getLogger(__name__)

# Refresh the access token this many seconds before it expires.
_EXPIRY_MARGIN = 30

# Minimal headers for the login flow.
_LOGIN_HEADERS = {
    "User-Agent": "pySocialSchoolsConnect",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

_ERROR_SELECTORS = (
    ".validation-summary-errors",
    ".validation-summary-valid",
    ".alert.alert-danger",
    ".alert-danger",
    ".error",
)

# Network failures, timeouts and undecodable JSON bodies.
_TRANSPORT_ERRORS = (ClientError, TimeoutError, ValueError)

# Media can be large: limit the time per network operation, not in total.
_MEDIA_TIMEOUT = ClientTimeout(sock_connect=REQUEST_TIMEOUT, sock_read=REQUEST_TIMEOUT)

# Size of the chunks a media stream yields by default, in bytes.
_MEDIA_CHUNK_SIZE = 64 * 1024
# Bounds of the HTTP status classes.
_SUCCESS = 200
_REDIRECT = 300
_CLIENT_ERROR = 400
_SERVER_ERROR = 500


def _pkce_challenge(verifier: str) -> str:
    """Return the PKCE challenge derived from a verifier."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _safe_url(value: str) -> str:
    """Return URL without query/fragment for logging."""
    return urlsplit(value)._replace(query="", fragment="").geturl()


def _parse_code_from_url(url: str) -> tuple[str | None, str | None]:
    """Parse authorization code and state from an URL."""
    query = parse_qs(urlsplit(url).query)
    code = next(iter(query.get("code", [])), None)
    state = next(iter(query.get("state", [])), None)
    return code, state


def _text_of(element: object) -> str | None:
    """Return the visible text of an HTML element, if it has any."""
    if isinstance(element, Tag) and (text := " ".join(element.stripped_strings)):
        return text
    return None


def _extract_error_text(html: str) -> str | None:
    """Extract a human-readable error message from HTML, if present."""
    soup = BeautifulSoup(html, "html.parser")
    for selector in _ERROR_SELECTORS:
        if text := _text_of(soup.select_one(selector)):
            return text
    return _text_of(soup.find("title")) or _text_of(soup.find(["h1", "h2"]))


def _absolute_oauth_url(path_or_url: str) -> str:
    """Return an absolute URL for a relative OAuth path."""
    if path_or_url.startswith(("http://", "https://")):
        return path_or_url
    return f"{OAUTH_BASE}/{path_or_url.lstrip('/')}"


def _as_object(data: Any, what: str) -> dict[str, Any]:
    """Return a JSON object, or raise for any other JSON value."""
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response: expected a JSON object"
        raise SocialSchoolsConnectionError(msg)
    return data


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    """Return the objects of a JSON array, or raise for any other JSON value."""
    if not isinstance(data, list):
        msg = f"Unexpected {what} response: expected a JSON array"
        raise SocialSchoolsConnectionError(msg)
    return [item for item in data if isinstance(item, dict)]


def _build_login_form(
    html: str, return_url: str, username: str, password: str
) -> tuple[str, dict[str, str] | None, dict[str, str]]:
    """Return the action URL, query parameters and payload of the login form.

    Social Schools occasionally changes input names, so derive them from the
    HTML and fall back to the historic names.
    """
    action_url = f"{OAUTH_BASE}/Account/Login"
    params: dict[str, str] | None = {"ReturnUrl": return_url}
    payload: dict[str, str] = {"ReturnUrl": return_url}

    soup = BeautifulSoup(html, "html.parser")
    form = next(
        (
            candidate
            for candidate in soup.find_all("form")
            if candidate.find("input", {"type": "password"})
        ),
        None,
    )

    if form is not None:
        action = form.get("action")
        if isinstance(action, str) and action:
            action_url = _absolute_oauth_url(action)

        # Do not send a second `ReturnUrl` if the action already has one.
        if "ReturnUrl=" in urlsplit(action_url).query:
            params = None

        for input_tag in form.find_all("input"):
            name = input_tag.get("name")
            if not isinstance(name, str) or not name:
                continue
            input_type = input_tag.get("type", "text")
            value = input_tag.get("value")

            if input_type == "hidden" and isinstance(value, str):
                payload.setdefault(name, value)
            if name.lower() == "returnurl":
                payload[name] = return_url
            if input_type in ("text", "email") and "username" in name.lower():
                payload[name] = username
            if input_type == "password" and "password" in name.lower():
                payload[name] = password

        for submit in (
            form.find("button", {"name": True, "value": True}),
            form.find("input", {"type": "submit", "name": True, "value": True}),
        ):
            if isinstance(submit, Tag):
                submit_name = submit.get("name")
                submit_value = submit.get("value")
                if isinstance(submit_name, str) and isinstance(submit_value, str):
                    payload.setdefault(submit_name, submit_value)

    payload.setdefault("Username", username)
    payload.setdefault("Password", password)
    payload.setdefault("button", "login")
    return action_url, params, payload


@dataclass(slots=True, frozen=True)
class _Tokens:
    """OAuth2 tokens returned by the token endpoint."""

    access_token: str
    refresh_token: str | None
    expires_in: int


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
            raise SocialSchoolsConnectionError(msg) from err

    async def read(self) -> bytes:
        """Return the whole content of the file."""
        try:
            return await self._response.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise SocialSchoolsConnectionError(msg) from err


class SocialSchoolsAuth:
    """Sign in to Social Schools and make authenticated API requests.

    Pass either a `refresh_token` from an earlier session, or a `username`
    and `password`, or both. The refresh token can change after any request;
    read `refresh_token` afterwards and store it.

    The login flow uses cookies. Pass a session with a cookie jar that is not
    shared with unrelated code.
    """

    def __init__(
        self,
        session: ClientSession,
        *,
        username: str | None = None,
        password: str | None = None,
        refresh_token: str | None = None,
    ) -> None:
        """Initialize the authentication."""
        self._session = session
        self._username = username
        self._password = password
        self._refresh_token = refresh_token
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)

        self._token_lock = asyncio.Lock()
        self._access_token: str | None = None
        self._expires_at = 0.0

    @property
    def refresh_token(self) -> str | None:
        """Return the current refresh token, if available."""
        return self._refresh_token

    async def async_get_access_token(self) -> str:
        """Return a valid access token, refreshing or signing in when needed."""
        if (token := self._valid_access_token()) is not None:
            return token

        async with self._token_lock:
            if (token := self._valid_access_token()) is not None:
                return token

            has_credentials = bool(self._username and self._password)
            if self._refresh_token:
                try:
                    tokens = await self._async_refresh()
                except SocialSchoolsAuthError:
                    self._refresh_token = None
                    if not has_credentials:
                        raise
                    _LOGGER.debug("Refresh token rejected, signing in again")
                else:
                    return self._store(tokens)

            if not has_credentials:
                msg = "No refresh token and no credentials to sign in"
                raise SocialSchoolsAuthError(msg)

            return self._store(await self._async_login())

    async def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        json: Any = None,
        write: bool = False,
    ) -> Any:
        """Make an authenticated API request and return the decoded JSON.

        A rejected access token is renewed once before giving up. Nothing else
        is retried: after a network error, a timeout or a server error, a
        `write` may have been carried out. A response without content returns
        `None`. A 403 (not allowed for the role), or a `write` that Social
        Schools refuses with a 4xx status, raises `SocialSchoolsApiError`.
        """
        status, data = await self._async_send(method, path, headers, params, json)
        if status == 401:
            self._access_token = None
            status, data = await self._async_send(method, path, headers, params, json)
        if status == 401:
            msg = f"API returned {status}"
            raise SocialSchoolsAuthError(msg)
        if status == 403:
            # Not allowed for this role, like a part the school did not
            # enable; signing in again does not help.
            msg = f"{path} is not available to this role ({status})"
            raise SocialSchoolsApiError(msg, status)
        if write and _CLIENT_ERROR <= status < _SERVER_ERROR:
            msg = f"API refused the request with {status}"
            raise SocialSchoolsApiError(msg, status)
        if not _SUCCESS <= status < _REDIRECT:
            msg = f"API returned {status}"
            raise SocialSchoolsConnectionError(msg)
        return data

    @asynccontextmanager
    async def open_media(self, url: str) -> AsyncIterator[MediaStream]:
        """Start downloading a file from a signed media URL.

        Media URLs carry their own signature, so no access token is sent, and
        the URL is sent as is: re-encoding it would invalidate the signature.
        Each network operation times out separately, so large files can take
        longer than one API request.
        """
        try:
            resp = await self._session.get(
                URL(url, encoded=True), timeout=_MEDIA_TIMEOUT
            )
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise SocialSchoolsConnectionError(msg) from err
        try:
            if resp.status != 200:
                msg = f"Media download returned {resp.status}"
                raise SocialSchoolsConnectionError(msg)
            yield MediaStream(resp)
        finally:
            resp.release()

    async def download(self, url: str) -> bytes:
        """Download a file from a signed media URL and return its content."""
        async with self.open_media(url) as media:
            return await media.read()

    async def _async_send(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None,
        params: dict[str, str] | None,
        json: Any = None,
    ) -> tuple[int, Any]:
        """Send an API request; return the status and, on success, the JSON."""
        access_token = await self.async_get_access_token()
        request_headers = {
            "Accept": "application/json",
            **(headers or {}),
            "Authorization": f"Bearer {access_token}",
        }
        try:
            async with self._session.request(
                method,
                f"{API_BASE}{path}",
                headers=request_headers,
                params=params,
                json=json,
                timeout=self._timeout,
            ) as resp:
                if not _SUCCESS <= resp.status < _REDIRECT:
                    return resp.status, None
                if not await resp.read():
                    return resp.status, None
                return resp.status, await resp.json(content_type=None)
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the Social Schools API: {err!r}"
            raise SocialSchoolsConnectionError(msg) from err

    def _valid_access_token(self) -> str | None:
        """Return the access token if it has not expired yet."""
        if self._access_token and asyncio.get_running_loop().time() < self._expires_at:
            return self._access_token
        return None

    def _store(self, tokens: _Tokens) -> str:
        """Store new tokens and return the access token."""
        self._access_token = tokens.access_token
        if tokens.refresh_token:
            self._refresh_token = tokens.refresh_token
        self._expires_at = (
            asyncio.get_running_loop().time() + tokens.expires_in - _EXPIRY_MARGIN
        )
        return tokens.access_token

    async def _async_refresh(self) -> _Tokens:
        """Get new tokens with the refresh token."""
        assert self._refresh_token is not None
        return await self._async_post_tokens(
            {
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
                "client_id": CLIENT_ID,
            }
        )

    async def _async_post_tokens(self, data: dict[str, str]) -> _Tokens:
        """Call the token endpoint and return the parsed tokens."""
        try:
            async with self._session.post(
                TOKEN_ENDPOINT,
                data=data,
                headers={"Accept": "application/json"},
                timeout=self._timeout,
            ) as resp:
                if resp.status != 200:
                    detail = await self._async_error_detail(resp)
                    msg = f"Token endpoint returned {resp.status}{detail}"
                    if resp.status in (400, 401):
                        raise SocialSchoolsAuthError(msg)
                    raise SocialSchoolsConnectionError(msg)
                payload = _as_object(await resp.json(), "token endpoint")
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with the token endpoint: {err!r}"
            raise SocialSchoolsConnectionError(msg) from err

        _LOGGER.debug("Token response keys: %s", sorted(payload))

        access_token = payload.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            msg = "Token endpoint response did not contain an access token"
            raise SocialSchoolsConnectionError(msg)
        refresh_token = payload.get("refresh_token")
        try:
            expires_in = int(payload.get("expires_in", 3600))
        except (TypeError, ValueError) as err:
            msg = "Token endpoint returned an invalid expires_in"
            raise SocialSchoolsConnectionError(msg) from err

        return _Tokens(
            access_token=access_token,
            refresh_token=refresh_token if isinstance(refresh_token, str) else None,
            expires_in=expires_in,
        )

    @staticmethod
    async def _async_error_detail(resp: ClientResponse) -> str:
        """Return the OAuth error description of a failed response, if any."""
        try:
            payload = await resp.json(content_type=None)
        except (ContentTypeError, ValueError):
            return ""
        if isinstance(payload, dict) and (
            detail := payload.get("error_description") or payload.get("error")
        ):
            return f": {detail}"
        return ""

    async def _async_get_page(
        self, method: str, url: str, step: str, **kwargs: Any
    ) -> tuple[str, str]:
        """Load a login page, following redirects; return final URL and HTML."""
        try:
            async with self._session.request(
                method,
                url,
                allow_redirects=True,
                timeout=self._timeout,
                **kwargs,
            ) as resp:
                if resp.history:
                    _LOGGER.debug(
                        "%s redirect chain: %s",
                        step,
                        " -> ".join(_safe_url(str(h.url)) for h in resp.history),
                    )
                final_url = str(resp.url)
                html = await resp.text()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error during {step}: {err!r}"
            raise SocialSchoolsConnectionError(msg) from err

        _LOGGER.debug("%s ended at %s", step, _safe_url(final_url))
        if urlsplit(final_url).path == "/home/error":
            raise SocialSchoolsAuthError(
                _extract_error_text(html) or "Sign-in ended at an error page"
            )
        return final_url, html

    async def _async_login(self) -> _Tokens:
        """Sign in with username and password (OAuth2 authorization code + PKCE)."""
        assert self._username is not None
        assert self._password is not None

        code_verifier = secrets.token_urlsafe(64)
        state = secrets.token_urlsafe(16)

        # 1. Start the authorize flow like a browser, so the server sets the
        # cookies and the ReturnUrl of the login page itself.
        authorize_url, authorize_html = await self._async_get_page(
            "GET",
            AUTHORIZATION_ENDPOINT,
            "authorize",
            headers=_LOGIN_HEADERS,
            params={
                "client_id": CLIENT_ID,
                "redirect_uri": REDIRECT_URI,
                "response_type": "code",
                "scope": SCOPE,
                "state": state,
                "code_challenge": _pkce_challenge(code_verifier),
                "code_challenge_method": "S256",
                "response_mode": "query",
                "prompt": "login",
                "suppressed_prompt": "login",
            },
        )

        code, returned_state = _parse_code_from_url(authorize_url)
        if code is None:
            code, returned_state = await self._async_submit_login(
                authorize_url, authorize_html
            )

        if returned_state != state:
            msg = "State mismatch during sign-in"
            raise SocialSchoolsConnectionError(msg)

        # 3. Exchange the authorization code for tokens.
        return await self._async_post_tokens(
            {
                "grant_type": "authorization_code",
                "redirect_uri": REDIRECT_URI,
                "code": code,
                "code_verifier": code_verifier,
                "client_id": CLIENT_ID,
            }
        )

    async def _async_submit_login(
        self, login_page_url: str, login_html: str
    ) -> tuple[str, str | None]:
        """Submit the login form and return the authorization code and state."""
        assert self._username is not None
        assert self._password is not None

        return_url = next(
            iter(parse_qs(urlsplit(login_page_url).query).get("ReturnUrl", [])), None
        )
        if not return_url:
            msg = "Sign-in page did not provide a ReturnUrl"
            raise SocialSchoolsConnectionError(msg)

        # 2. Post the login form.
        action_url, params, payload = _build_login_form(
            login_html, return_url, self._username, self._password
        )
        headers = {**_LOGIN_HEADERS, "Referer": login_page_url}
        final_url, post_html = await self._async_get_page(
            "POST", action_url, "login", params=params, data=payload, headers=headers
        )
        code, state = _parse_code_from_url(final_url)
        if code is not None:
            return code, state

        # Some flows only redirect to the authorize callback after the login
        # POST has completed (browser navigation). Mimic that explicitly.
        callback_url, _ = await self._async_get_page(
            "GET",
            _absolute_oauth_url(return_url),
            "authorize callback",
            headers=headers,
        )
        code, state = _parse_code_from_url(callback_url)
        if code is not None:
            return code, state

        raise SocialSchoolsAuthError(
            _extract_error_text(post_html)
            or "Sign-in did not complete; check the username and password"
        )
