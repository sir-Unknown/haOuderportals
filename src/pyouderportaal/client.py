"""Client for the ouderportaal parent API."""

from __future__ import annotations

from datetime import date
from typing import Any

from .auth import OuderportaalAuth
from .exceptions import OuderportaalConnectionError
from .models import (
    Album,
    Booking,
    CalendarDay,
    Child,
    Location,
    LogbookConversation,
    LogbookDetails,
    Newsletters,
    Notifications,
    Parent,
    TimelineCard,
)


def _api_date(value: date) -> str:
    """Return a date as the API expects it."""
    return f"{value:%Y%m%d}"


def _as_object(data: Any, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response"
        raise OuderportaalConnectionError(msg)
    return data


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        msg = f"Unexpected {what} response"
        raise OuderportaalConnectionError(msg)
    return [item for item in data if isinstance(item, dict)]


class OuderportaalClient:
    """Read data from the ouderportaal parent API."""

    def __init__(self, auth: OuderportaalAuth) -> None:
        """Initialize the client."""
        self.auth = auth

    async def _async_get(self, path: str, params: dict[str, str] | None = None) -> Any:
        return await self.auth.request("GET", path, params=params)

    async def async_get_parent(self) -> Parent:
        """Return the signed-in parent."""
        return Parent(_as_object(await self._async_get("/parent"), "parent"))

    async def async_get_children(self) -> list[Child]:
        """Return the active children of the parent."""
        data = _as_object(await self._async_get("/children"), "children")
        return [
            Child(item) for item in _as_list(data.get("activeChildren"), "children")
        ]

    async def async_get_locations(self) -> list[Location]:
        """Return the locations of the children."""
        data = _as_object(await self._async_get("/location/locations"), "locations")
        return [Location(item) for item in _as_list(data.get("locations"), "locations")]

    async def async_get_notifications(self) -> Notifications:
        """Return the counts of unread items."""
        data = await self._async_get("/notification/notifications")
        return Notifications(_as_object(data, "notifications"))

    async def async_get_timeline(self, offset: int = 0) -> list[TimelineCard]:
        """Return timeline cards, newest first, starting at card number `offset`.

        For the next page, add the number of cards received to `offset`.
        """
        data = await self._async_get(f"/timeline/cards/v2/{offset}")
        return [TimelineCard(item) for item in _as_list(data, "timeline")]

    async def async_get_logbook(
        self, start: date, end: date
    ) -> list[LogbookConversation]:
        """Return the conversations with a latest message from start to end."""
        params = {"from": _api_date(start), "to": _api_date(end)}
        data = await self._async_get("/logbook/overview", params)
        return [LogbookConversation(item) for item in _as_list(data, "logbook")]

    async def async_get_logbook_details(self, conversation_hash: str) -> LogbookDetails:
        """Return a conversation with its messages.

        `conversation_hash` is `LogbookConversation.hash`. The portal may mark
        the conversation as read.
        """
        data = await self._async_get(
            f"/logbook/details/{conversation_hash}/summary/true"
        )
        return LogbookDetails(_as_object(data, "logbook details"))

    async def async_get_calendar(self, start: date, end: date) -> list[CalendarDay]:
        """Return the calendar days from start to end."""
        path = f"/calendar/{_api_date(start)}/until/{_api_date(end)}"
        data = _as_object(await self._async_get(path), "calendar")
        return [CalendarDay(item) for item in _as_list(data.get("days"), "calendar")]

    async def async_get_bookings(self, index: int = 0) -> list[Booking]:
        """Return a page of booking requests; `index` is the page number."""
        data = await self._async_get("/booking/parent/overview", {"index": str(index)})
        return [Booking(item) for item in _as_list(data, "bookings")]

    async def async_get_newsletters(self, start: date, end: date) -> Newsletters:
        """Return the newsletters and service messages sent from start to end."""
        params = {"from": _api_date(start), "to": _api_date(end)}
        data = await self._async_get("/newsletter", params)
        return Newsletters(_as_object(data, "newsletters"))

    async def async_get_albums(self) -> list[Album]:
        """Return the photo albums of the children."""
        data = await self._async_get("/v2/albums/overview")
        return [Album(item) for item in _as_list(data, "albums")]
