"""Client for the KOVnet parent app."""

from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import NavigableString

from .auth import KOVnetAuth
from .const import (
    CHATS_PATH,
    CHILDREN_PATH,
    CONTRACT_ROSTER_PATH,
    CONTRACTS_PATH,
    DAILY_REPORTS_PATH,
)
from .exceptions import KOVnetConnectionError, KOVnetError
from .models import Chat, Child, Contract, ContractRoster, DailyReport, Location

_UNREAD_RE = re.compile(r"\[\s*(\d+)\s*\]\s*$")
_TODAY_MARKER = "(groep van vandaag)"


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        msg = f"Unexpected {what} response"
        raise KOVnetConnectionError(msg)
    return [item for item in data if isinstance(item, dict)]


def _parse_chats(html: str) -> list[Chat]:
    """Parse the chats page.

    Each chat is a link like `[2] <a href="/chats/KEY">Location /
    <strong>Group</strong> : <strong>Child (groep van vandaag)</strong></a>`,
    where the number is the count of unread messages.
    """
    chats: list[Chat] = []
    for link in BeautifulSoup(html, "html.parser").select('a[href^="/chats/"]'):
        strongs = link.select("strong")
        if len(strongs) < 2:
            continue
        child = strongs[1].get_text(" ", strip=True)
        data: dict[str, Any] = {
            "chat_key": str(link.get("href")).removeprefix("/chats/"),
            "group": strongs[0].get_text(" ", strip=True),
            "child": child.replace(_TODAY_MARKER, "").strip(),
            "is_today_group": _TODAY_MARKER in child,
        }
        if isinstance(first := link.contents[0], NavigableString):
            data["location"] = first.strip().removesuffix("/").strip()
        previous = link.previous_sibling
        if isinstance(previous, NavigableString) and (
            match := _UNREAD_RE.search(previous)
        ):
            data["unread_count"] = int(match.group(1))
        chats.append(Chat(data))
    return chats


class KOVnetClient:
    """Read data from the KOVnet parent app.

    Methods that take an optional `location_id` use the signed-in location
    when it is omitted.
    """

    def __init__(self, auth: KOVnetAuth) -> None:
        """Initialize the client."""
        self._auth = auth

    async def async_get_locations(self) -> list[Location]:
        """Return the locations of the account, as found during sign-in."""
        await self._auth.async_ensure_login()
        return [Location(location) for location in self._auth.locations]

    async def async_get_children(self, location_id: int | None = None) -> list[Child]:
        """Return the children at a location."""
        location = await self._async_location_id(location_id)
        data = await self._auth.request(CHILDREN_PATH.format(location_id=location))
        return [Child(item) for item in _as_list(data, "children")]

    async def async_get_contracts(
        self, location_id: int | None = None
    ) -> list[Contract]:
        """Return the contracts at a location."""
        location = await self._async_location_id(location_id)
        data = await self._auth.request(CONTRACTS_PATH.format(location_id=location))
        return [Contract(item) for item in _as_list(data, "contracts")]

    async def async_get_contract_roster(self, roster_id: int) -> ContractRoster:
        """Return the schedule of a contract."""
        data = await self._auth.request(
            CONTRACT_ROSTER_PATH.format(roster_id=roster_id)
        )
        if not isinstance(data, dict):
            msg = "Unexpected contract roster response"
            raise KOVnetConnectionError(msg)
        return ContractRoster(data)

    async def async_get_daily_reports(
        self, child_id: int, location_id: int | None = None
    ) -> list[DailyReport]:
        """Return the daily reports about a child."""
        location = await self._async_location_id(location_id)
        data = await self._auth.request(
            DAILY_REPORTS_PATH.format(location_id=location, child_id=child_id)
        )
        return [DailyReport(item) for item in _as_list(data, "daily reports")]

    async def async_get_chats(self) -> list[Chat]:
        """Return the chats with the groups of the children."""
        return _parse_chats(await self._auth.request_html(CHATS_PATH))

    async def _async_location_id(self, location_id: int | None) -> int:
        """Return the given location ID, or the signed-in one."""
        if location_id is not None:
            return location_id
        await self._auth.async_ensure_login()
        if self._auth.location_id is None:
            msg = "The signed-in location is unknown; pass location_id"
            raise KOVnetError(msg)
        return self._auth.location_id
