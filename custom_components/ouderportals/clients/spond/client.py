"""Client for the Spond API."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime
from typing import Any

from ..errors import PortalConnectionError
from ..media import MediaStream
from .auth import SpondAuth
from .const import (
    GROUPS_PATH,
    POSTS_PATH,
    RESPONSE_PATH,
    SPOND_PATH,
    SPONDS_PATH,
    UPDATES_PATH,
)
from .models import (
    ResponseStatus,
    Spond,
    SpondGroup,
    SpondPost,
    SpondUpdate,
    status_of,
)


def _api_time(value: datetime) -> str:
    """Return a time as an ISO string in UTC; naive values are local time."""
    moment = value.astimezone(UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def _api_bool(value: bool) -> str:
    return "true" if value else "false"


def _as_list(data: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        msg = f"Unexpected {what} response"
        raise PortalConnectionError(msg)
    return [item for item in data if isinstance(item, dict)]


def _as_object(data: Any, what: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        msg = f"Unexpected {what} response"
        raise PortalConnectionError(msg)
    return data


class SpondClient:
    """Read the events of the user's groups on Spond, and respond to them."""

    def __init__(self, auth: SpondAuth) -> None:
        """Initialize the client."""
        self.auth = auth

    async def async_get_sponds(
        self,
        *,
        min_end: datetime | None = None,
        max_start: datetime | None = None,
        max_events: int = 100,
        include_scheduled: bool = False,
    ) -> list[Spond]:
        """Return events, earliest first.

        `min_end` defaults to now, so events that are over are left out;
        `max_start` limits how far ahead. `include_scheduled` adds events whose
        invitations Spond sends later. Comments and profile details are not
        requested. The format of the times is inferred: ISO 8601 in UTC.
        """
        params = {
            "includeComments": "false",
            "addProfileInfo": "false",
            "scheduled": _api_bool(include_scheduled),
            "order": "asc",
            "max": str(max_events),
            "minEndTimestamp": _api_time(min_end or datetime.now(UTC)),
        }
        if max_start is not None:
            params["maxStartTimestamp"] = _api_time(max_start)
        data = await self.auth.request("GET", SPONDS_PATH, params=params)
        return [Spond.from_api(item) for item in _as_list(data, "sponds")]

    async def async_get_spond(self, spond_id: str) -> Spond:
        """Return one event; `spond_id` is `Spond.id`."""
        data = await self.auth.request(
            "GET",
            SPOND_PATH.format(spond_id=spond_id),
            params={"includeComments": "false", "addProfileInfo": "false"},
        )
        return Spond.from_api(_as_object(data, "spond"))

    async def async_get_updates(self, lang: str = "nl") -> list[SpondUpdate]:
        """Return the notifications about events, like cancellations."""
        data = await self.auth.request("GET", UPDATES_PATH, params={"lang": lang})
        return [SpondUpdate.from_api(item) for item in _as_list(data, "updates")]

    async def async_get_posts(self, max_posts: int = 20) -> list[SpondPost]:
        """Return the latest posts in the user's groups, with their read state.

        Seen in a capture of the web app: `GET posts` with `includeComments`,
        `includeReadStatus` and `max`; the fields follow the Android app.
        Not yet seen with posts in it.
        """
        params = {
            "includeComments": "false",
            "includeReadStatus": "true",
            "max": str(max_posts),
        }
        data = await self.auth.request("GET", POSTS_PATH, params=params)
        return [SpondPost.from_api(item) for item in _as_list(data, "posts")]

    def async_open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        """Stream a photo or video of a post."""
        return self.auth.open_media(url)

    async def async_get_groups(self) -> list[SpondGroup]:
        """Return the groups of the user, like the teams of a club.

        Seen in a capture of the web app: `GET groups`.
        """
        data = await self.auth.request("GET", GROUPS_PATH)
        return [SpondGroup.from_api(item) for item in _as_list(data, "groups")]

    async def async_respond(
        self, spond: Spond, member_id: str, *, accepted: bool
    ) -> ResponseStatus | None:
        """Accept or decline an invitation for a member, like a child.

        `member_id` is one of `spond.behalf_of_ids`. Returns the new response
        of the member, from Spond's answer.

        Seen in a capture of the web app: `PUT sponds/{id}/responses/{member}`
        with `{accepted}`, answered with the response lists of the event. Not
        yet sent by this library to a live account. Paid events and a reason to
        decline are not supported.

        A `PortalConnectionError`, like a timeout, does not tell whether the
        response was saved; it is not retried. Raises `ValueError` for a
        member the user does not answer for, and `PortalApiError` when Spond
        refuses it, like for an event that is closed.
        """
        if spond.id is None:
            msg = "event has no ID"
            raise ValueError(msg)
        if member_id not in spond.behalf_of_ids:
            msg = "the user does not answer for this member"
            raise ValueError(msg)
        data = await self.auth.request(
            "PUT",
            RESPONSE_PATH.format(spond_id=spond.id, member_id=member_id),
            json_body={"accepted": accepted},
            write=True,
        )
        return status_of(data, member_id) if isinstance(data, dict) else None
