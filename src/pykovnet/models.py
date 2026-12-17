"""Data models of the KOVnet app API.

Each model wraps a JSON object of the API in `raw_data` and exposes its fields
as typed properties, with the API's field names in snake case. `from_api`
keeps only the fields a model exposes, so `raw_data` never holds the rest of
an answer (like the contracts of the profile or the tokens of a location). A
field that is missing or has an unexpected type reads as `None` (or an empty
list). Dates and timestamps are returned as the strings sent by the API.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from typing import Any, ClassVar, Self

# The fields to keep of a JSON object: `None` keeps a value as is, a model or
# a nested spec trims an object (or each object of a list).
type Fields = dict[str, type[_Base] | Fields | None]


def _trim(data: dict[str, Any], fields: Fields) -> dict[str, Any]:
    """Return `data` with only the given fields, trimmed recursively."""
    result: dict[str, Any] = {}
    for key, spec in fields.items():
        if key not in data:
            continue
        value = data[key]
        if spec is not None:
            nested = spec if isinstance(spec, dict) else spec.FIELDS
            if isinstance(value, dict):
                value = _trim(value, nested)
            elif isinstance(value, list):
                value = [
                    _trim(item, nested) for item in value if isinstance(item, dict)
                ]
        result[key] = value
    return result


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _to_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _int(data: dict[str, Any], key: str) -> int | None:
    return _to_int(data.get(key))


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


@dataclass(frozen=True, slots=True)
class _Base:
    """A JSON object of the API."""

    FIELDS: ClassVar[Fields] = {}

    raw_data: dict[str, Any]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Self:
        """Return the model of an API object, keeping only its own fields."""
        return cls(_trim(data, cls.FIELDS))


@dataclass(frozen=True, slots=True)
class _Model(_Base):
    """A JSON object with an ID."""

    @property
    def id(self) -> int | None:
        """Return the ID."""
        return _int(self.raw_data, "id")


@dataclass(frozen=True, slots=True)
class Organization(_Model):
    """The childcare organization a location belongs to."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None}

    @property
    def name(self) -> str | None:
        """Return the name of the organization."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class Group(_Model):
    """A group at a location."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None}

    @property
    def name(self) -> str | None:
        """Return the name of the group."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class Location(_Model):
    """A childcare location."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None, "groups": Group}

    @property
    def name(self) -> str | None:
        """Return the name of the location."""
        return _str(self.raw_data, "name")

    @property
    def groups(self) -> list[Group]:
        """Return the groups of the location."""
        return [Group(item) for item in _objects(self.raw_data, "groups")]


@dataclass(frozen=True, slots=True)
class Account(_Base):
    """An account of the e-mail address, at one organization."""

    FIELDS: ClassVar[Fields] = {
        "user_id": None,
        "parent_user": None,
        "organization": Organization,
        "locations": Location,
    }

    @property
    def user_id(self) -> int | None:
        """Return the user ID of the account."""
        return _int(self.raw_data, "user_id")

    @property
    def parent_user(self) -> bool | None:
        """Return whether this is a parent account."""
        return _bool(self.raw_data, "parent_user")

    @property
    def organization(self) -> Organization | None:
        """Return the organization of the account."""
        data = _object(self.raw_data, "organization")
        return Organization(data) if data is not None else None

    @property
    def locations(self) -> list[Location]:
        """Return the locations of the account."""
        return [Location(item) for item in _objects(self.raw_data, "locations")]


@dataclass(frozen=True, slots=True)
class User(_Model):
    """The signed-in user."""

    FIELDS: ClassVar[Fields] = {"id": None, "language": None, "use_2fa": None}

    @property
    def language(self) -> str | None:
        """Return the language of the user."""
        return _str(self.raw_data, "language")

    @property
    def use_2fa(self) -> bool | None:
        """Return whether the user signs in with a verification code."""
        return _bool(self.raw_data, "use_2fa")


@dataclass(frozen=True, slots=True)
class Child(_Model):
    """A child of the user."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "location_id": None,
        "firstname": None,
        "normal_name": None,
        "contract_ids": None,
    }

    @property
    def location_id(self) -> int | None:
        """Return the ID of the location of the child."""
        return _int(self.raw_data, "location_id")

    @property
    def firstname(self) -> str | None:
        """Return the first name of the child."""
        return _str(self.raw_data, "firstname")

    @property
    def normal_name(self) -> str | None:
        """Return the full name of the child."""
        return _str(self.raw_data, "normal_name")

    @property
    def contract_ids(self) -> list[int]:
        """Return the IDs of the active contracts, for `async_get_schedule`."""
        value = self.raw_data.get("contract_ids")
        if not isinstance(value, list):
            return []
        return [number for item in value if (number := _to_int(item)) is not None]


def _with_contract_ids(data: dict[str, Any]) -> dict[str, Any]:
    """Give each child the IDs of its active contracts; drop the contracts.

    The profile lists contracts next to the children. Only their IDs are
    needed, to read the schedule; the contracts themselves are not kept.
    """
    children = data.get("children")
    contracts = data.get("contracts")
    if not isinstance(children, list) or not isinstance(contracts, list):
        return data
    active = [
        (_to_int(contract.get("child_id")), contract_id)
        for contract in contracts
        if isinstance(contract, dict)
        and contract.get("archive") is not True
        and (contract_id := _to_int(contract.get("id"))) is not None
    ]
    return {
        **data,
        "children": [
            {
                **child,
                "contract_ids": [
                    contract_id
                    for child_id, contract_id in active
                    if child_id is not None and child_id == _to_int(child.get("id"))
                ],
            }
            if isinstance(child, dict)
            else child
            for child in children
        ],
    }


@dataclass(frozen=True, slots=True)
class Profile(_Base):
    """The user with their children and locations."""

    FIELDS: ClassVar[Fields] = {"user": User, "children": Child, "locations": Location}

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Self:
        """Return the profile; each child gets the IDs of its contracts."""
        return cls(_trim(_with_contract_ids(data), cls.FIELDS))

    @property
    def user(self) -> User | None:
        """Return the signed-in user."""
        data = _object(self.raw_data, "user")
        return User(data) if data is not None else None

    @property
    def children(self) -> list[Child]:
        """Return the children of the user."""
        return [Child(item) for item in _objects(self.raw_data, "children")]

    @property
    def locations(self) -> list[Location]:
        """Return the locations of the children."""
        return [Location(item) for item in _objects(self.raw_data, "locations")]


def _clock(hours: int | None, minutes: int | None) -> time | None:
    """Return a time of day; 24:00 (end of day) reads as `time.max`."""
    if hours is None:
        return None
    if hours == 24 and not minutes:
        return time.max
    try:
        return time(hours, minutes or 0)
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class Occupation(_Base):
    """A planned block of care on a day."""

    FIELDS: ClassVar[Fields] = {
        "location_id": None,
        "contract_id": None,
        "group_id": None,
        "starttime_hours": None,
        "starttime_minutes": None,
        "endtime_hours": None,
        "endtime_minutes": None,
        "remarks": None,
        "cancelled": None,
        "moved": None,
        "authorized": None,
        "on_waiting_list": None,
    }

    @property
    def location_id(self) -> int | None:
        """Return the ID of the location."""
        return _int(self.raw_data, "location_id")

    @property
    def contract_id(self) -> int | None:
        """Return the ID of the contract."""
        return _int(self.raw_data, "contract_id")

    @property
    def group_id(self) -> int | None:
        """Return the ID of the group."""
        return _int(self.raw_data, "group_id")

    @property
    def start_time(self) -> time | None:
        """Return the start time (`starttime_hours`, `starttime_minutes`)."""
        return _clock(
            _int(self.raw_data, "starttime_hours"),
            _int(self.raw_data, "starttime_minutes"),
        )

    @property
    def end_time(self) -> time | None:
        """Return the end time; 24:00 reads as `time.max`."""
        return _clock(
            _int(self.raw_data, "endtime_hours"),
            _int(self.raw_data, "endtime_minutes"),
        )

    @property
    def remarks(self) -> str | None:
        """Return the remarks."""
        return _str(self.raw_data, "remarks")

    @property
    def cancelled(self) -> bool | None:
        """Return whether the block is cancelled."""
        return _bool(self.raw_data, "cancelled")

    @property
    def moved(self) -> bool | None:
        """Return whether the block was moved."""
        return _bool(self.raw_data, "moved")

    @property
    def authorized(self) -> bool | None:
        """Return whether a requested block was approved.

        `False` means the request waits for approval; `None` is the normal
        state of a block from the contract.
        """
        return _bool(self.raw_data, "authorized")

    @property
    def on_waiting_list(self) -> bool | None:
        """Return whether the block is on the waiting list."""
        return _bool(self.raw_data, "on_waiting_list")


@dataclass(frozen=True, slots=True)
class Workday(_Base):
    """A day with planned care."""

    FIELDS: ClassVar[Fields] = {"date": None, "occupations": Occupation}

    @property
    def date(self) -> str | None:
        """Return the date."""
        return _str(self.raw_data, "date")

    @property
    def occupations(self) -> list[Occupation]:
        """Return the planned blocks of the day."""
        return [Occupation(item) for item in _objects(self.raw_data, "occupations")]


@dataclass(frozen=True, slots=True)
class ClosingDate(_Base):
    """A day (or part of it) a group is closed."""

    FIELDS: ClassVar[Fields] = {"date": None, "start_time": None, "end_time": None}

    @property
    def date(self) -> str | None:
        """Return the date."""
        return _str(self.raw_data, "date")

    @property
    def start_time(self) -> str | None:
        """Return the start time of the closing."""
        return _str(self.raw_data, "start_time")

    @property
    def end_time(self) -> str | None:
        """Return the end time of the closing."""
        return _str(self.raw_data, "end_time")


@dataclass(frozen=True, slots=True)
class Closing(_Base):
    """The closing days of a group, like holidays and study days."""

    FIELDS: ClassVar[Fields] = {"group_id": None, "dates": ClosingDate}

    @property
    def group_id(self) -> int | None:
        """Return the ID of the closed group."""
        return _int(self.raw_data, "group_id")

    @property
    def dates(self) -> list[ClosingDate]:
        """Return the closed days."""
        return [ClosingDate(item) for item in _objects(self.raw_data, "dates")]


@dataclass(frozen=True, slots=True)
class Period(_Base):
    """A period from a start date to an end date."""

    FIELDS: ClassVar[Fields] = {"start_date": None, "end_date": None}

    @property
    def start_date(self) -> str | None:
        """Return the start date."""
        return _str(self.raw_data, "start_date")

    @property
    def end_date(self) -> str | None:
        """Return the end date."""
        return _str(self.raw_data, "end_date")


@dataclass(frozen=True, slots=True)
class Schedule(_Base):
    """The schedule of a contract for one month."""

    FIELDS: ClassVar[Fields] = {
        "workdays": Workday,
        "meta": {"closings": Closing, "closed_weeks": Period},
    }

    @property
    def workdays(self) -> list[Workday]:
        """Return the days with planned care."""
        return [Workday(item) for item in _objects(self.raw_data, "workdays")]

    @property
    def _meta(self) -> dict[str, Any]:
        return _object(self.raw_data, "meta") or {}

    @property
    def closings(self) -> list[Closing]:
        """Return the closing days per group."""
        return [Closing(item) for item in _objects(self._meta, "closings")]

    @property
    def closed_weeks(self) -> list[Period]:
        """Return the weeks the location is closed."""
        return [Period(item) for item in _objects(self._meta, "closed_weeks")]


@dataclass(frozen=True, slots=True)
class Message(_Model):
    """A notification in the message list of the app."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "unique_id": None,
        "type": None,
        "title": None,
        "entity_id": None,
        "message": None,
        "location": Location,
        "sent_at": None,
    }

    @property
    def unique_id(self) -> str | None:
        """Return the unique ID."""
        return _str(self.raw_data, "unique_id")

    @property
    def type(self) -> str | None:
        """Return the type of the message."""
        return _str(self.raw_data, "type")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def entity_id(self) -> int | None:
        """Return the ID of the object the message is about."""
        return _int(self.raw_data, "entity_id")

    @property
    def message(self) -> str | None:
        """Return the text."""
        return _str(self.raw_data, "message")

    @property
    def location(self) -> Location | None:
        """Return the location that sent the message."""
        data = _object(self.raw_data, "location")
        return Location(data) if data is not None else None

    @property
    def sent_at(self) -> str | None:
        """Return when the message was sent."""
        return _str(self.raw_data, "sent_at")


@dataclass(frozen=True, slots=True)
class ChatMessage(_Model):
    """A message in a chat with a group."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "group_id": None,
        "contract_id": None,
        "to_parent": None,
        "readed": None,
        "text": None,
        "sender_name": None,
        "date": None,
        "photo": {"url": None},
    }

    @property
    def group_id(self) -> int | None:
        """Return the ID of the group."""
        return _int(self.raw_data, "group_id")

    @property
    def contract_id(self) -> int | None:
        """Return the ID of the contract."""
        return _int(self.raw_data, "contract_id")

    @property
    def to_parent(self) -> bool | None:
        """Return whether the group sent the message to the parent."""
        return _bool(self.raw_data, "to_parent")

    @property
    def read(self) -> bool | None:
        """Return whether the message was read (`readed`)."""
        return _bool(self.raw_data, "readed")

    @property
    def text(self) -> str | None:
        """Return the text."""
        return _str(self.raw_data, "text")

    @property
    def sender_name(self) -> str | None:
        """Return the name of the sender."""
        return _str(self.raw_data, "sender_name")

    @property
    def date(self) -> str | None:
        """Return when the message was sent."""
        return _str(self.raw_data, "date")

    @property
    def photo_url(self) -> str | None:
        """Return the URL of the photo of the message."""
        return _str(_object(self.raw_data, "photo") or {}, "url")


@dataclass(frozen=True, slots=True)
class Chat(_Base):
    """The chat with the group of a child."""

    FIELDS: ClassVar[Fields] = {
        "group_id": None,
        "group_name": None,
        "contract_id": None,
        "contract_child_name": None,
        "group_for_today": None,
        "can_chat_today": None,
        "location_id": None,
        "last_message": ChatMessage,
        "counters": {"total_messages": None, "new_messages": None},
    }

    @property
    def group_id(self) -> int | None:
        """Return the ID of the group."""
        return _int(self.raw_data, "group_id")

    @property
    def group_name(self) -> str | None:
        """Return the name of the group."""
        return _str(self.raw_data, "group_name")

    @property
    def contract_id(self) -> int | None:
        """Return the ID of the contract."""
        return _int(self.raw_data, "contract_id")

    @property
    def contract_child_name(self) -> str | None:
        """Return the name of the child of the contract."""
        return _str(self.raw_data, "contract_child_name")

    @property
    def group_for_today(self) -> bool | None:
        """Return whether the child is in this group today."""
        return _bool(self.raw_data, "group_for_today")

    @property
    def can_chat_today(self) -> bool | None:
        """Return whether the parent can chat with the group today."""
        return _bool(self.raw_data, "can_chat_today")

    @property
    def location_id(self) -> int | None:
        """Return the ID of the location."""
        return _int(self.raw_data, "location_id")

    @property
    def last_message(self) -> ChatMessage | None:
        """Return the last message of the chat."""
        data = _object(self.raw_data, "last_message")
        return ChatMessage(data) if data is not None else None

    @property
    def total_messages(self) -> int | None:
        """Return the number of messages."""
        return _int(_object(self.raw_data, "counters") or {}, "total_messages")

    @property
    def new_messages(self) -> int | None:
        """Return the number of unread messages."""
        return _int(_object(self.raw_data, "counters") or {}, "new_messages")


@dataclass(frozen=True, slots=True)
class Newsletter(_Model):
    """A newsletter of a location."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "location_id": None,
        "subject": None,
        "body": None,
        "sent_at": None,
        "attachment": {"file_name": None, "url": None},
    }

    @property
    def location_id(self) -> int | None:
        """Return the ID of the location."""
        return _int(self.raw_data, "location_id")

    @property
    def subject(self) -> str | None:
        """Return the subject."""
        return _str(self.raw_data, "subject")

    @property
    def body(self) -> str | None:
        """Return the content."""
        return _str(self.raw_data, "body")

    @property
    def sent_at(self) -> str | None:
        """Return when the newsletter was sent."""
        return _str(self.raw_data, "sent_at")

    @property
    def attachment_file_name(self) -> str | None:
        """Return the file name of the attachment."""
        return _str(_object(self.raw_data, "attachment") or {}, "file_name")

    @property
    def attachment_url(self) -> str | None:
        """Return the URL of the attachment."""
        return _str(_object(self.raw_data, "attachment") or {}, "url")
