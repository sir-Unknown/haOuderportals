"""Cookie-session sign-in and authenticated requests for KOVnet."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

from aiohttp import ClientError, ClientSession, ClientTimeout
from bs4 import BeautifulSoup
from yarl import URL

from .const import (
    APP_BASE,
    AUTH_BASE,
    CHECK_USERS_PATH,
    REQUEST_TIMEOUT,
    SIGNIN_PATH,
)
from .exceptions import KOVnetAuthError, KOVnetConnectionError
from .models import Location

_LOGGER = logging.getLogger(__name__)

_TRANSPORT_ERRORS = (ClientError, TimeoutError)
_LOCATION_RE = re.compile(r"/locations/(\d+)")
_TWO_FACTOR_RESULTS = frozenset({"2fa", "2fa_error", "2fa_blocked"})
_AUTH_HOST = URL(AUTH_BASE).host


def _csrf_token(html: str) -> str | None:
    """Return the Rails authenticity token of the sign-in page."""
    soup = BeautifulSoup(html, "html.parser")
    for tag, attribute in (
        (soup.select_one('input[name="authenticity_token"]'), "value"),
        (soup.select_one('meta[name="csrf-token"]'), "content"),
    ):
        if tag is not None and isinstance(value := tag.get(attribute), str) and value:
            return value
    return None


def _parse_check_users(text: str) -> tuple[str, list[dict[str, Any]]]:
    """Return the result and the locations of a `check_users` response.

    KOVnet sends `{"result": ..., "locations": [...]}` as HTML.
    """
    msg = "Unexpected response while checking the credentials"
    try:
        data = json.loads(text)
    except ValueError as err:
        raise KOVnetConnectionError(msg) from err
    if not isinstance(data, dict) or not isinstance(data.get("result"), str):
        raise KOVnetConnectionError(msg)
    locations = data.get("locations")
    if not isinstance(locations, list):
        locations = []
    return data["result"], [loc for loc in locations if isinstance(loc, dict)]


class KOVnetAuth:
    """Sign in to KOVnet and make authenticated requests to the parent app.

    KOVnet uses a cookie session. Pass a session whose cookie jar is not
    shared with unrelated code. The session is signed in on the first request
    and signed in again when KOVnet rejects it.

    Accounts with access to several locations sign in to one of them: pass
    `location_id` to pick one, otherwise the first location is used.
    Two-factor authentication is not supported.
    """

    def __init__(
        self,
        session: ClientSession,
        *,
        username: str,
        password: str,
        location_id: int | None = None,
    ) -> None:
        """Initialize the authentication."""
        self._session = session
        self._username = username
        self._password = password
        self._location_id = location_id
        self._locations: list[dict[str, Any]] = []
        self._timeout = ClientTimeout(total=REQUEST_TIMEOUT)
        self._lock = asyncio.Lock()
        # Number of successful sign-ins; 0 means not signed in yet.
        self._generation = 0

    @property
    def location_id(self) -> int | None:
        """Return the ID of the signed-in location, once known."""
        return self._location_id

    @property
    def locations(self) -> list[dict[str, Any]]:
        """Return the locations of the account, as found during sign-in."""
        return self._locations

    async def async_login(self) -> None:
        """Sign in, replacing the current session."""
        await self._async_login_once(self._generation)

    async def async_ensure_login(self) -> None:
        """Sign in, unless already signed in."""
        if self._generation == 0:
            await self._async_login_once(0)

    async def request(self, path: str, *, params: dict[str, str] | None = None) -> Any:
        """GET a path of the parent app and return the decoded JSON."""
        text = await self._async_get(path, params, "application/json")
        try:
            return json.loads(text)
        except ValueError as err:
            msg = "KOVnet returned an invalid JSON response"
            raise KOVnetConnectionError(msg) from err

    async def request_html(
        self, path: str, *, params: dict[str, str] | None = None
    ) -> str:
        """GET a page of the parent app and return its HTML."""
        return await self._async_get(path, params, "text/html")

    async def _async_get(
        self, path: str, params: dict[str, str] | None, accept: str
    ) -> str:
        """GET a path, signing in again once when the session is rejected."""
        await self.async_ensure_login()
        generation = self._generation
        status, text = await self._async_send(path, params, accept)
        if _signed_out(status):
            _LOGGER.debug("Session expired, signing in again")
            await self._async_login_once(generation)
            status, text = await self._async_send(path, params, accept)
        if _signed_out(status) or status == 403:
            msg = f"KOVnet rejected the session ({status})"
            raise KOVnetAuthError(msg)
        if status != 200:
            msg = f"KOVnet returned {status}"
            raise KOVnetConnectionError(msg)
        return text

    async def _async_send(
        self, path: str, params: dict[str, str] | None, accept: str
    ) -> tuple[int, str]:
        """Send a GET request; return the status and, on success, the body."""
        try:
            async with self._session.get(
                f"{APP_BASE}{path}",
                params=params,
                headers={"Accept": accept},
                allow_redirects=False,
                timeout=self._timeout,
            ) as resp:
                if resp.status != 200:
                    return resp.status, ""
                return resp.status, await resp.text()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with KOVnet: {err!r}"
            raise KOVnetConnectionError(msg) from err

    async def _async_login_once(self, generation: int) -> None:
        """Sign in, unless another task signed in since `generation`."""
        async with self._lock:
            if self._generation != generation:
                return
            await self._async_login()
            self._generation += 1

    async def _async_login(self) -> None:
        """Sign in with the flow of the KOVnet sign-in page."""
        _url, page = await self._async_auth_call("GET", SIGNIN_PATH)
        if (token := _csrf_token(page)) is None:
            msg = "No authenticity token on the sign-in page"
            raise KOVnetConnectionError(msg)

        credentials = {
            "session[email]": self._username,
            "session[password]": self._password,
        }
        _url, checked = await self._async_auth_call(
            "POST",
            CHECK_USERS_PATH,
            data={**credentials, "code": ""},
            headers={"X-CSRF-Token": token, "X-Requested-With": "XMLHttpRequest"},
        )
        result, locations = _parse_check_users(checked)
        if result == "none":
            msg = "Invalid username or password"
            raise KOVnetAuthError(msg)
        if result in _TWO_FACTOR_RESULTS:
            msg = "Two-factor authentication is not supported"
            raise KOVnetAuthError(msg)
        if result == "many":
            location = self._select_location(locations)
            self._locations = locations
        elif result == "one":
            location = ""
        else:
            msg = f"Unexpected sign-in result {result!r}"
            raise KOVnetConnectionError(msg)

        final_url, home = await self._async_auth_call(
            "POST",
            SIGNIN_PATH,
            data={
                "utf8": "\u2713",
                "authenticity_token": token,
                **credentials,
                "location_id": location,
                "code": "",
            },
        )
        if URL(final_url).host == _AUTH_HOST:
            msg = "KOVnet rejected the sign-in"
            raise KOVnetAuthError(msg)
        if self._location_id is None and (
            match := _LOCATION_RE.search(f"{final_url} {home}")
        ):
            self._location_id = int(match.group(1))
        if result == "one" and self._location_id is not None:
            self._locations = [{"id": self._location_id}]

    def _select_location(self, locations: list[dict[str, Any]]) -> str:
        """Pick the location to sign in to and return its form value."""
        ids = [i for loc in locations if (i := Location(loc).id) is not None]
        if not ids:
            msg = "The account has no locations"
            raise KOVnetAuthError(msg)
        if self._location_id is None:
            self._location_id = ids[0]
        elif self._location_id not in ids:
            msg = f"Location {self._location_id} is not available to this account"
            raise KOVnetAuthError(msg)
        return str(self._location_id)

    async def _async_auth_call(
        self,
        method: str,
        path: str,
        *,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Call the sign-in service; return the final URL and the body."""
        try:
            async with self._session.request(
                method,
                f"{AUTH_BASE}{path}",
                data=data,
                headers=headers,
                timeout=self._timeout,
            ) as resp:
                if resp.status != 200:
                    msg = f"Sign-in returned {resp.status}"
                    raise KOVnetConnectionError(msg)
                return str(resp.url), await resp.text()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error communicating with KOVnet: {err!r}"
            raise KOVnetConnectionError(msg) from err


def _signed_out(status: int) -> bool:
    """Return whether a status means the session is not signed in.

    The app redirects to its sign-in page when the session has expired.
    """
    return status == 401 or 300 <= status < 400
