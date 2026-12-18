"""Client for the JSON API of the KOVnet Ouderapp."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import date
from typing import Any

from ..errors import PortalConnectionError
from ..media import MediaStream
from .auth import KOVnetAuth
from .const import (
    CHAT_MESSAGES_PATH,
    CHATS_PATH,
    MESSAGES_PATH,
    NEWSLETTERS_PATH,
    PROFILE_PATH,
    SCHEDULE_PATH,
)
from .models import (
    Chat,
    ChatMessage,
    ChildContract,
    Message,
    Newsletter,
    Occupation,
    Profile,
    Schedule,
)

# The fields of an occupation that hold its times, sent as text like the app.
_TIME_FIELDS = (
    "starttime_hours",
    "starttime_minutes",
    "endtime_hours",
    "endtime_minutes",
)


def _as_object(data: Any, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response"
        raise PortalConnectionError(msg)
    return data


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        msg = f"Unexpected {what} response"
        raise PortalConnectionError(msg)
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

    async def async_report_absence(
        self,
        contract: ChildContract,
        day: date,
        occupation: Occupation,
        reason: str | None = None,
    ) -> None:
        """Sign a child off for a block of care, like "Afmelden" in the app.

        `occupation` is a block of `day` in the schedule of `contract`; the
        app sends one request per block. `reason` is free text.

        From the KOVnet Ouderapp 2.7.7: `POST contracts/{id}/schedule` with
        the block as an occupation of choice `free`. Not yet sent to a live
        account. A network error is not retried, as the request may have
        been carried out. Raises `ValueError` for a contract or block without
        the IDs and times the request needs, and `PortalApiError` when KOVnet
        refuses it.
        """
        times = [occupation.raw_data.get(key) for key in _TIME_FIELDS]
        if (
            contract.id is None
            or contract.parents_id is None
            or occupation.group_id is None
            or occupation.location_id is None
            or not all(isinstance(value, int) for value in times)
        ):
            msg = "the contract or the block of care is incomplete"
            raise ValueError(msg)
        flex_date = f"{day:%d-%m-%Y}"
        body = {
            "contract_id": contract.id,
            "occupation": {
                "choice": "free",
                "group_id": occupation.group_id,
                "flex_date": flex_date,
                "day": str(day.day),
                "month": str(day.month),
                "year": str(day.year),
                "switch_date": flex_date,
                "timeblock": "",
                **{
                    key: str(value)
                    for key, value in zip(_TIME_FIELDS, times, strict=True)
                },
                "absence_reason": reason or "",
                "remarks": "",
                "location_id": str(occupation.location_id),
                "contract_id": str(contract.id),
                "parents_id": str(contract.parents_id),
                "form_title": "Afmelding: ",
                "destroy": False,
            },
            "use_hours_bucket": False,
        }
        await self._auth.request(
            SCHEDULE_PATH.format(contract_id=contract.id), json_body=body
        )

    async def async_get_messages(self) -> list[Message]:
        """Return the notifications of the message list of the app."""
        data = await self._auth.request(MESSAGES_PATH)
        return [Message.from_api(item) for item in _as_list(data, "messages")]

    async def async_get_chats(self) -> list[Chat]:
        """Return the chats with the groups of the children."""
        data = await self._auth.request(CHATS_PATH)
        return [Chat.from_api(item) for item in _as_list(data, "chats")]

    async def async_get_chat_messages(
        self, group_id: int, contract_id: int
    ) -> list[ChatMessage]:
        """Return the messages of the chat with a group about a child.

        Take `group_id` and `contract_id` from a `Chat`. Checked against a
        live account: KOVnet requires both, and answered a chat without
        messages (`Chat.total_messages` 0) with an empty list. The shape of a
        message is inferred from `Chat.last_message`, and whether the answer
        covers only today, like the chat counters seem to, is not known yet.
        Opening a chat may mark its messages as read.
        """
        data = await self._auth.request(
            CHAT_MESSAGES_PATH,
            params={"group_id": str(group_id), "contract_id": str(contract_id)},
        )
        return [ChatMessage.from_api(item) for item in _as_list(data, "chat messages")]

    async def async_get_newsletters(self) -> list[Newsletter]:
        """Return the newsletters of the locations."""
        data = await self._auth.request(NEWSLETTERS_PATH)
        return [Newsletter.from_api(item) for item in _as_list(data, "newsletters")]

    async def async_download_media(self, url: str) -> bytes:
        """Download a file, like `Newsletter.attachment_url`."""
        async with self.async_open_media(url) as stream:
            return await stream.read()

    def async_open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        """Stream a file, like `ChatMessage.photo_url`, without holding all of it.

        async with client.async_open_media(newsletter.attachment_url) as stream:
            async for chunk in stream.iter_chunks():
                ...
        """
        return self._auth.open_media(url)
