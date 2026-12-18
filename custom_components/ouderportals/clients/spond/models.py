"""Data models of the Spond API.

Each model wraps a JSON object of the API in `raw_data` and exposes its fields
as typed properties, with the API's field names in snake case. `from_api`
keeps only the fields a model exposes: an event never keeps the member list of
its group (names, e-mail addresses, phone numbers of other members and their
guardians), its comments, or the responses and tasks of members the user does
not answer for. A field that is missing or has an unexpected type reads as `None`
(or an empty list). Moments are aware `datetime`s; the strings sent by the
API stay in `raw_data`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, ClassVar, Self

from ..model import ApiModel, Fields, trim
from ..times import parse_datetime


class ResponseStatus(StrEnum):
    """The response of a member to an invitation."""

    ACCEPTED = "accepted"
    DECLINED = "declined"
    UNANSWERED = "unanswered"
    WAITING_LIST = "waitinglist"
    UNCONFIRMED = "unconfirmed"


# The lists of member IDs of a response, per status.
_RESPONSE_LISTS = {status: f"{status.value}Ids" for status in ResponseStatus}


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _strs(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _ids(data: dict[str, Any], key: str) -> list[str]:
    """Return member IDs of a list of strings or of objects with an `id`."""
    value = data.get(key)
    if not isinstance(value, list):
        return []
    ids = [item.get("id") if isinstance(item, dict) else item for item in value]
    return [item for item in ids if isinstance(item, str)]


def _own_responses(responses: Any, own: set[str]) -> dict[str, list[str]]:
    """Return the response lists with only the members the user answers for."""
    if not isinstance(responses, dict):
        return {}
    return {
        key: [member for member in _strs(responses, key) if member in own]
        for key in _RESPONSE_LISTS.values()
        if key in responses
    }


def status_of(responses: dict[str, Any], member_id: str) -> ResponseStatus | None:
    """Return the status of a member in `{acceptedIds, declinedIds, ...}`."""
    for status, key in _RESPONSE_LISTS.items():
        if member_id in _strs(responses, key):
            return status
    return None


@dataclass(frozen=True, slots=True)
class SpondMember(ApiModel):
    """A member the user answers for, like a child."""

    FIELDS: ClassVar[Fields] = {"id": None, "firstName": None}

    @property
    def id(self) -> str | None:
        """Return the member ID."""
        return _str(self.raw_data, "id")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "firstName")


@dataclass(frozen=True, slots=True)
class SpondTask(ApiModel):
    """A task of an event, like driving or bringing fruit."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "name": None,
        "type": None,
        "adultsOnly": None,
        "accepted": {"id": None},
        "declined": {"id": None},
        "unanswered": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the task."""
        return _str(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name, like `Rijden`."""
        return _str(self.raw_data, "name")

    @property
    def type(self) -> str | None:
        """Return the type, like `ASSIGNED`."""
        return _str(self.raw_data, "type")

    @property
    def adults_only(self) -> bool | None:
        """Return whether only adults can take the task."""
        return _bool(self.raw_data, "adultsOnly")

    @property
    def accepted_ids(self) -> list[str]:
        """Return the IDs of the members who accepted the task.

        Of an event, only the members the user answers for are kept.
        """
        return _ids(self.raw_data, "accepted")

    @property
    def declined_ids(self) -> list[str]:
        """Return the IDs of the members who declined the task."""
        return _ids(self.raw_data, "declined")

    @property
    def unanswered_ids(self) -> list[str]:
        """Return the IDs of the members the task is assigned to, unanswered."""
        return _ids(self.raw_data, "unanswered")

    def assigned_to(self, member_ids: set[str]) -> bool:
        """Return whether the task is assigned to one of the members."""
        assigned = self.accepted_ids + self.declined_ids + self.unanswered_ids
        return not member_ids.isdisjoint(assigned)


@dataclass(frozen=True, slots=True)
class Spond(ApiModel):
    """An event ("spond"): a training, match or other activity."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "heading": None,
        "description": None,
        "startTimestamp": None,
        "endTimestamp": None,
        "openEnded": None,
        "location": None,
        "cancelled": None,
        "cancelledReason": None,
        "expired": None,
        "matchEvent": None,
        "matchInfo": {"type": None, "teamName": None, "opponentName": None},
        "seriesId": None,
        "behalfOfIds": None,
        "recipients": {"group": {"id": None, "name": None, "members": SpondMember}},
        "tasks": {"assignedTasks": SpondTask},
    }

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Self:
        """Return the event, with the responses of the user's members only."""
        trimmed = trim(data, cls.FIELDS)
        own = set(_strs(data, "behalfOfIds"))
        trimmed["responses"] = _own_responses(data.get("responses"), own)
        group = _object(_object(trimmed, "recipients"), "group")
        if "members" in group:
            group["members"] = [
                member
                for member in _objects(group, "members")
                if member.get("id") in own
            ]
        for task in _objects(_object(trimmed, "tasks"), "assignedTasks"):
            for key in ("accepted", "declined", "unanswered"):
                if key in task:
                    task[key] = [
                        item
                        for item in task[key]
                        if (item.get("id") if isinstance(item, dict) else item) in own
                    ]
        return cls(trimmed)

    @property
    def id(self) -> str | None:
        """Return the ID of the event."""
        return _str(self.raw_data, "id")

    @property
    def type(self) -> str | None:
        """Return the type: `EVENT`, or `RECURRING` for one of a series."""
        return _str(self.raw_data, "type")

    @property
    def heading(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "heading")

    @property
    def description(self) -> str | None:
        """Return the description."""
        return _str(self.raw_data, "description")

    @property
    def start_timestamp(self) -> datetime | None:
        """Return the start."""
        return parse_datetime(self.raw_data.get("startTimestamp"))

    @property
    def end_timestamp(self) -> datetime | None:
        """Return the end."""
        return parse_datetime(self.raw_data.get("endTimestamp"))

    @property
    def open_ended(self) -> bool | None:
        """Return whether the event has no end."""
        return _bool(self.raw_data, "openEnded")

    @property
    def location(self) -> dict[str, str | float]:
        """Return the fields of the location, like its address."""
        return {
            key: value
            for key, value in _object(self.raw_data, "location").items()
            if isinstance(value, str | int | float) and not isinstance(value, bool)
        }

    @property
    def location_text(self) -> str | None:
        """Return the place and address on one line, for a calendar.

        Like `Sporthal, Straat 1, 1234 AB Plaats`, from the `feature`,
        `address`, `postalCode` and `locality` of the location.
        """
        location = _object(self.raw_data, "location")
        town = " ".join(
            part
            for part in (_str(location, "postalCode"), _str(location, "locality"))
            if part
        )
        parts = [_str(location, "feature"), _str(location, "address"), town]
        unique = [
            part for i, part in enumerate(parts) if part and part not in parts[:i]
        ]
        return ", ".join(unique) or None

    @property
    def coordinates(self) -> tuple[float, float] | None:
        """Return the latitude and longitude of the location, if known."""
        location = self.location
        latitude, longitude = location.get("latitude"), location.get("longitude")
        if isinstance(latitude, int | float) and isinstance(longitude, int | float):
            return float(latitude), float(longitude)
        return None

    @property
    def cancelled(self) -> bool | None:
        """Return whether the event is cancelled."""
        return _bool(self.raw_data, "cancelled")

    @property
    def cancelled_reason(self) -> str | None:
        """Return why the event is cancelled, if Spond says so."""
        return _str(self.raw_data, "cancelledReason")

    @property
    def expired(self) -> bool | None:
        """Return whether responding has closed."""
        return _bool(self.raw_data, "expired")

    @property
    def is_match(self) -> bool | None:
        """Return whether the event is a match."""
        return _bool(self.raw_data, "matchEvent")

    @property
    def match_type(self) -> str | None:
        """Return `HOME` or `AWAY` for a match."""
        return _str(_object(self.raw_data, "matchInfo"), "type")

    @property
    def team_name(self) -> str | None:
        """Return the name of the own team of a match."""
        return _str(_object(self.raw_data, "matchInfo"), "teamName")

    @property
    def opponent_name(self) -> str | None:
        """Return the name of the opponent of a match."""
        return _str(_object(self.raw_data, "matchInfo"), "opponentName")

    @property
    def series_id(self) -> str | None:
        """Return the ID of the series of a recurring event."""
        return _str(self.raw_data, "seriesId")

    @property
    def group_id(self) -> str | None:
        """Return the ID of the group the event is for."""
        group = _object(_object(self.raw_data, "recipients"), "group")
        return _str(group, "id")

    @property
    def group_name(self) -> str | None:
        """Return the name of the group the event is for."""
        group = _object(_object(self.raw_data, "recipients"), "group")
        return _str(group, "name")

    @property
    def members(self) -> list[SpondMember]:
        """Return the members of the group the user answers for."""
        group = _object(_object(self.raw_data, "recipients"), "group")
        return [SpondMember(item) for item in _objects(group, "members")]

    @property
    def behalf_of_ids(self) -> list[str]:
        """Return the IDs of the members the user answers for, like a child."""
        return _strs(self.raw_data, "behalfOfIds")

    def response_of(self, member_id: str) -> ResponseStatus | None:
        """Return the response of one of `behalf_of_ids`."""
        return status_of(_object(self.raw_data, "responses"), member_id)

    @property
    def tasks(self) -> list[SpondTask]:
        """Return the tasks of the event."""
        tasks = _objects(_object(self.raw_data, "tasks"), "assignedTasks")
        return [SpondTask(item) for item in tasks]


@dataclass(frozen=True, slots=True)
class SpondGroup(ApiModel):
    """A group the user is a member of, like a team of a club.

    Only its name and club are kept, not its members.
    """

    FIELDS: ClassVar[Fields] = {"id": None, "name": None, "clubName": None}

    @property
    def id(self) -> str | None:
        """Return the group ID."""
        return _str(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the group."""
        return _str(self.raw_data, "name")

    @property
    def club_name(self) -> str | None:
        """Return the name of the club the group belongs to, if any."""
        return _str(self.raw_data, "clubName")


@dataclass(frozen=True, slots=True)
class SpondPostMedia(ApiModel):
    """A photo or video of a post."""

    FIELDS: ClassVar[Fields] = {"type": None, "url": None, "thumbnailUrl": None}

    @property
    def type(self) -> str | None:
        """Return the kind of file, as Spond names it."""
        return _str(self.raw_data, "type")

    @property
    def url(self) -> str | None:
        """Return where to download the file."""
        return _str(self.raw_data, "url")

    @property
    def thumbnail_url(self) -> str | None:
        """Return where to download a small version, if any."""
        return _str(self.raw_data, "thumbnailUrl")


@dataclass(frozen=True, slots=True)
class SpondPost(ApiModel):
    """A post in a group, like an announcement of a trainer.

    The fields follow `ApiPost` of the Android app. Its comments, reactions,
    poll, payment and who wrote it are not kept.
    """

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "timestamp": None,
        "groupId": None,
        "spondId": None,
        "title": None,
        "body": None,
        "media": SpondPostMedia,
        "unread": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the post."""
        return _str(self.raw_data, "id")

    @property
    def type(self) -> str | None:
        """Return the kind of post, as Spond names it."""
        return _str(self.raw_data, "type")

    @property
    def timestamp(self) -> datetime | None:
        """Return when it was posted."""
        return parse_datetime(self.raw_data.get("timestamp"))

    @property
    def group_id(self) -> str | None:
        """Return the ID of the group."""
        return _str(self.raw_data, "groupId")

    @property
    def spond_id(self) -> str | None:
        """Return the ID of the event it is about, if any."""
        return _str(self.raw_data, "spondId")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def body(self) -> str | None:
        """Return the text."""
        return _str(self.raw_data, "body")

    @property
    def media(self) -> list[SpondPostMedia]:
        """Return the photos and videos."""
        return [SpondPostMedia(item) for item in _objects(self.raw_data, "media")]

    @property
    def unread(self) -> bool | None:
        """Return whether the user has not read it yet."""
        return _bool(self.raw_data, "unread")


@dataclass(frozen=True, slots=True)
class SpondUpdate(ApiModel):
    """A notification about an event, like a cancellation or a change."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "spondId": None,
        "groupId": None,
        "text": None,
        "timestamp": None,
        "read": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the notification."""
        return _str(self.raw_data, "id")

    @property
    def type(self) -> str | None:
        """Return the type, like `cancelled_spond` or `update_spond`."""
        return _str(self.raw_data, "type")

    @property
    def spond_id(self) -> str | None:
        """Return the ID of the event."""
        return _str(self.raw_data, "spondId")

    @property
    def group_id(self) -> str | None:
        """Return the ID of the group."""
        return _str(self.raw_data, "groupId")

    @property
    def text(self) -> str | None:
        """Return the text of the notification."""
        return _str(self.raw_data, "text")

    @property
    def timestamp(self) -> datetime | None:
        """Return when it happened."""
        return parse_datetime(self.raw_data.get("timestamp"))

    @property
    def read(self) -> bool | None:
        """Return whether the user has seen it."""
        return _bool(self.raw_data, "read")
