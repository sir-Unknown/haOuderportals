"""The shared shape of the data of all portals, and the base of a provider.

A provider wraps the client of one portal account and turns its data into
the same shape for every portal: children, agenda items, messages, photos and,
for the swim school, progress. Home Assistant only uses this shape; what is
particular to one portal goes along in `extra`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from typing import Any, ClassVar

from aiohttp import ClientSession

from ..clients.media import MediaStream
from ..clients.times import TIME_ZONE

# The days before and after today that the agenda covers.
AGENDA_PAST = timedelta(days=7)
AGENDA_AHEAD = timedelta(days=60)
# The days of messages a snapshot covers, where the portal asks for a period.
MESSAGE_DAYS = timedelta(days=30)

# The keys of the stored config; the same as Home Assistant's.
CONF_USERNAME = "username"
CONF_PASSWORD = "password"  # noqa: S105
CONF_TOKEN = "token"  # noqa: S105


class Service(StrEnum):
    """A portal."""

    WESCORE = "wescore"
    KOVNET = "kovnet"
    OUDERPORTAAL = "ouderportaal"
    SOCIALSCHOOLS = "socialschools"
    SPOND = "spond"


class ItemKind(StrEnum):
    """The kind of an agenda item."""

    LESSON = "lesson"  # A swimming lesson.
    CARE = "care"  # A planned part of a day at childcare.
    CLOSED = "closed"  # Childcare or school is closed.
    EVENT = "event"  # An event in the agenda of the school.
    ACTIVITY = "activity"  # A training, match or other activity.
    ABSENCE = "absence"  # A reported absence.
    MEETING = "meeting"  # A booked parent-teacher meeting.


class MessageKind(StrEnum):
    """The kind of a message."""

    MESSAGE = "message"  # A message of the portal, like a booking change.
    CHAT = "chat"  # A chat with the group of a child.
    NEWSLETTER = "newsletter"
    POST = "post"  # A post in a group (community) of the school.
    CONVERSATION = "conversation"  # A conversation in an inbox.
    LOGBOOK = "logbook"  # A conversation in the logbook of childcare.
    JOURNAL = "journal"  # A day report of childcare.
    UPDATE = "update"  # A change or cancellation of an activity.


class BookingKind(StrEnum):
    """What a booking option books."""

    MAKEUP_LESSON = "makeup_lesson"  # A lesson to make up a missed one with.
    EXTRA_DAY = "extra_day"  # An extra day (or part) of childcare.
    MEETING = "meeting"  # A time slot of a parent-teacher meeting.


@dataclass(frozen=True, slots=True, kw_only=True)
class Child:
    """A child as the portal knows it; `id` is the portal's ID."""

    id: str
    name: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class AgendaItem:
    """An item for the calendar.

    `start` and `end` are aware `datetime`s, or `date`s for an all-day item,
    with an exclusive `end`.
    """

    uid: str
    kind: ItemKind
    summary: str
    start: datetime | date
    end: datetime | date
    child_ids: tuple[str, ...] = ()
    description: str | None = None
    location: str | None = None
    cancelled: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class Attachment:
    """A file of a message; download it with `Provider.async_download(id)`."""

    id: str
    name: str | None
    content_type: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Message:
    """A message, post, newsletter, conversation or update.

    `text` is plain text. In a snapshot it can be a preview;
    `Provider.async_get_message` returns the whole text.
    """

    uid: str
    kind: MessageKind
    title: str | None
    text: str | None
    sender: str | None = None
    sent_at: datetime | None = None
    child_ids: tuple[str, ...] = ()
    unread: bool | None = None
    attachments: tuple[Attachment, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class Photo:
    """A photo or video; download it with `Provider.async_download(id)`."""

    id: str
    title: str | None
    taken_at: datetime | None
    is_video: bool
    child_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class SwimProgress:
    """The swimming level of a child."""

    child_id: str
    course: str | None
    progress: int | None  # Percent.
    lessons_attended: int | None
    lessons_cancelled: int | None
    diplomas: tuple[str, ...] = ()
    credits: int | None = None  # Lessons that can still be rescheduled.
    scores: Mapping[str, int] = field(default_factory=dict)  # Per skill.


@dataclass(frozen=True, slots=True, kw_only=True)
class BookingOption:
    """Something a child can be booked into.

    Book it with `Provider.async_book(id)`, until options are asked again.
    `start` and `end` are like those of an `AgendaItem`.
    """

    id: str
    kind: BookingKind
    child_id: str
    summary: str
    start: datetime | date
    end: datetime | date
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class Snapshot:
    """What a provider read in one update.

    Agenda items and messages are sorted by start or by time, newest message
    first. `counters` holds the unread counts the portal keeps.
    """

    children: tuple[Child, ...]
    agenda: tuple[AgendaItem, ...] = ()
    messages: tuple[Message, ...] = ()
    photos: tuple[Photo, ...] = ()
    progress: tuple[SwimProgress, ...] = ()
    counters: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class Account:
    """The signed-in account: a stable ID and a title for the config entry.

    The title names the organization, like the swim school; never a person,
    as it becomes the device name and part of the entity IDs.
    """

    id: str
    title: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Download:
    """A downloaded file."""

    content: bytes
    content_type: str
    name: str | None


def sort_agenda(items: Iterable[AgendaItem]) -> list[AgendaItem]:
    """Sort agenda items by start; an all-day item starts at local midnight."""
    return sorted(items, key=lambda item: local_moment(item.start))


def newest_first(messages: Iterable[Message]) -> list[Message]:
    """Sort messages newest first; those without a time last."""
    oldest = datetime.min.replace(tzinfo=TIME_ZONE)
    return sorted(messages, key=lambda m: m.sent_at or oldest, reverse=True)


def local_moment(value: datetime | date) -> datetime:
    """Return a moment, or the local midnight a day starts with."""
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time.min, TIME_ZONE)


class NotSupportedError(Exception):
    """The portal does not offer the action."""


class UnknownItemError(Exception):
    """The ID does not refer to anything the provider knows."""


class Provider(ABC):
    """The account of one portal.

    The errors of the clients (`clients.errors`) pass through.
    """

    service: ClassVar[Service]

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the stored config: credentials, token and portal."""
        self._session = session
        self._config = config
        # The URL and name of the files of the last update, by file ID.
        self._downloads: dict[str, tuple[str, str | None]] = {}
        # The messages of the last update, by UID.
        self._messages: dict[str, Message] = {}
        # The options of the last options call and what booking needs, by ID.
        self._options: dict[str, tuple[BookingOption, Any]] = {}

    @property
    @abstractmethod
    def token(self) -> str | None:
        """Return the token to store, to resume without signing in."""

    @property
    def entry_data(self) -> dict[str, Any]:
        """Return what to store besides the credentials, to resume a session."""
        return {CONF_TOKEN: self.token}

    @property
    def stored_state(self) -> dict[str, Any]:
        """Return the data read ahead to keep over a restart, as JSON."""
        return {}

    def restore_state(self, state: Mapping[str, Any]) -> None:
        """Take back what `stored_state` returned before a restart."""
        return

    async def async_read_ahead(self, now: datetime) -> None:
        """Read ahead, after an update, what later requests need."""
        return

    @property
    def diagnostics(self) -> dict[str, Any]:
        """Return what the provider read ahead, without personal data."""
        return {}

    @abstractmethod
    async def async_login(self, code: str | None = None) -> Account:
        """Sign in and return the account.

        Raises `PortalVerificationRequiredError` when the portal asks for a
        code: call again with `code=`, on the same instance.
        """

    @property
    def account_choices(self) -> tuple[Account, ...]:
        """Return the accounts to choose from after signing in, if several."""
        return ()

    async def async_select_account(self, account_id: str) -> Account:
        """Switch to one of `account_choices` and return it."""
        raise NotSupportedError

    async def async_update(self, now: datetime) -> Snapshot:
        """Read the data around `now`.

        The files of the previous update can no longer be downloaded: their
        URLs expire.
        """
        self._downloads.clear()
        snapshot = await self._async_update(now)
        self._messages = {message.uid: message for message in snapshot.messages}
        return snapshot

    @abstractmethod
    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the data around `now`."""

    async def async_get_message(self, uid: str) -> Message:
        """Return a message of the last update, with its whole text."""
        if (message := self._messages.get(uid)) is None:
            raise UnknownItemError(uid)
        return message

    async def async_download(self, file_id: str) -> Download:
        """Download an attachment or photo of the last update."""
        if (known := self._downloads.get(file_id)) is None:
            raise UnknownItemError(file_id)
        url, name = known
        async with self._open_media(url) as stream:
            content = await stream.read()
            return Download(
                content=content, content_type=stream.content_type, name=name
            )

    def _open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        """Start downloading a file of the portal."""
        raise NotSupportedError

    async def async_report_absence(
        self,
        child_id: str,
        start: date,
        end: date,
        reason: str | None,
    ) -> list[str]:
        """Report a child absent from `start` to `end` (inclusive).

        Return the UIDs of the agenda items it applies to.
        """
        raise NotSupportedError

    async def async_respond(self, uid: str, child_id: str, *, accepted: bool) -> None:
        """Accept or decline an agenda item for a child."""
        raise NotSupportedError

    async def async_get_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[BookingOption]:
        """Return what a child can be booked into from `start` to `end`.

        The options of an earlier call can no longer be booked.
        """
        self._options.clear()
        found = await self._async_booking_options(child_id, start, end)
        self._options = {option.id: (option, payload) for option, payload in found}
        return [option for option, _payload in found]

    async def async_book(self, option_id: str, remarks: str | None = None) -> list[str]:
        """Book an option of the last options call.

        Return the UIDs of the agenda items it booked, as far as known.
        """
        if (known := self._options.pop(option_id, None)) is None:
            raise UnknownItemError(option_id)
        option, payload = known
        return await self._async_book(option, payload, remarks)

    async def _async_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[tuple[BookingOption, Any]]:
        """Return the options, each with what booking it needs."""
        raise NotSupportedError

    async def _async_book(
        self, option: BookingOption, payload: Any, remarks: str | None
    ) -> list[str]:
        """Book an option."""
        raise NotSupportedError

    def _attachment(
        self, file_id: str, url: str | None, name: str | None, content_type: str | None
    ) -> Attachment | None:
        """Remember where to download a file, and return it as an attachment."""
        if not url:
            return None
        self._downloads[file_id] = (url, name)
        return Attachment(id=file_id, name=name, content_type=content_type)
