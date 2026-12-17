"""Client for the JSON API of the KOVnet Ouderapp."""

from __future__ import annotations

from typing import Any

from .auth import KOVnetAuth
from .const import (
    CHATS_PATH,
    MESSAGES_PATH,
    NEWSLETTERS_PATH,
    PROFILE_PATH,
    SCHEDULE_PATH,
)
from .exceptions import KOVnetConnectionError
from .models import Chat, Message, Newsletter, Profile, Schedule


def _as_object(data: Any, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response"
        raise KOVnetConnectionError(msg)
    return data


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        msg = f"Unexpected {what} response"
        raise KOVnetConnectionError(msg)
    return [item for item in data if isinstance(item, dict)]


class KOVnetClient:
    """Read the data of the KOVnet Ouderapp."""

    def __init__(self, auth: KOVnetAuth) -> None:
        """Initialize the client."""
        self._auth = auth

    async def async_get_profile(self) -> Profile:
        """Return the children of the user and their locations."""
        data = await self._auth.request(PROFILE_PATH)
        return Profile.from_api(_as_object(data, "profile"))

    async def async_get_schedule(
        self, contract_id: int, year: int, month: int
    ) -> Schedule:
        """Return the schedule of a contract for one month.

        `contract_id` is one of `Child.contract_ids`.
        """
        data = await self._auth.request(
            SCHEDULE_PATH.format(contract_id=contract_id),
            params={"month": str(month), "year": str(year)},
        )
        return Schedule.from_api(_as_object(data, "schedule"))

    async def async_get_messages(self) -> list[Message]:
        """Return the notifications of the message list of the app."""
        data = await self._auth.request(MESSAGES_PATH)
        return [Message.from_api(item) for item in _as_list(data, "messages")]

    async def async_get_chats(self) -> list[Chat]:
        """Return the chats with the groups of the children."""
        data = await self._auth.request(CHATS_PATH)
        return [Chat.from_api(item) for item in _as_list(data, "chats")]

    async def async_get_newsletters(self) -> list[Newsletter]:
        """Return the newsletters of the locations."""
        data = await self._auth.request(NEWSLETTERS_PATH)
        return [Newsletter.from_api(item) for item in _as_list(data, "newsletters")]
