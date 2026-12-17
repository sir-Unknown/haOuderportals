"""Client for the ouderportaal parent API."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Any

from .auth import MediaStream, OuderportaalAuth
from .exceptions import OuderportaalConnectionError
from .models import (
    Album,
    AlbumDetails,
    Booking,
    CalendarDay,
    Child,
    Location,
    LogbookConversation,
    LogbookDetails,
    Newsletter,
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

    async def async_get_newsletter(self, newsletter_id: str) -> Newsletter:
        """Return a newsletter with its full HTML in `full_source`.

        `newsletter_id` is `Newsletter.id`. The portal may mark the newsletter
        as read.
        """
        data = await self._async_get(f"/newsletter/generated/{newsletter_id}")
        return Newsletter(_as_object(data, "newsletter"))

    async def async_get_albums(self) -> list[Album]:
        """Return the photo albums of the children."""
        data = await self._async_get("/v2/albums/overview")
        return [Album(item) for item in _as_list(data, "albums")]

    async def async_get_album(
        self, child_id: str, index: int = 0, nr_of_photos: int = 40
    ) -> AlbumDetails:
        """Return the album of a child with `nr_of_photos` photos from `index`.

        `child_id` is `Child.id` or `Album.child.id`; `index` is the number of
        the first photo. For the next page, add `nr_of_photos` to `index`; a
        page with fewer photos is the last one.
        """
        params = {"index": str(index), "nrOfPhotos": str(nr_of_photos)}
        data = await self._async_get(f"/children/{child_id}/album", params)
        return AlbumDetails(_as_object(data, "album"))

    async def async_download_media(self, url: str) -> bytes:
        """Download a photo or video, like `Photo.full_size_url`.

        The URLs are signed and expire; get the timeline or album again for
        fresh ones. For large files, like videos, use `async_open_media`.
        """
        return await self.auth.download(url)

    def async_open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        """Stream a photo or video, without holding all of it in memory.

        async with client.async_open_media(photo.full_size_url) as stream:
            async for chunk in stream.iter_chunks():
                ...
        """
        return self.auth.open_media(url)
