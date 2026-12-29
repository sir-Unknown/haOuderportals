"""The provider of childcare in a Konnect ouderportaal."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from aiohttp import ClientSession

from ..clients.media import MediaStream
from ..clients.ouderportaal import (
    AbsenceReason,
    BookingResult,
    CalendarDay,
    ExtraDay,
    ExtraDaySlot,
    Journal,
    LogbookConversation,
    LogbookDetails,
    Newsletter,
    OuderportaalAuth,
    OuderportaalClient,
    TimelineCard,
)
from ..clients.times import TIME_ZONE
from .model import (
    AGENDA_AHEAD,
    AGENDA_PAST,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    MESSAGE_DAYS,
    Account,
    AgendaItem,
    Attachment,
    BookingKind,
    BookingOption,
    Child,
    ItemKind,
    Message,
    MessageKind,
    NotSupportedError,
    Photo,
    Provider,
    Service,
    Snapshot,
    newest_first,
    sort_agenda,
)
from .text import conversation, html_to_text

# The modules of the portal that reads and requests need, as the OuderApp
# checks them.
_ABSENCE = "WEB_PARENT_BOOKING_ABSENCE"
_EXTRA_DAYS = "WEB_PARENT_BOOKING_EXTRA"
_LOGBOOK = "WEB_PARENT_LOGBOOK"
_NEWSLETTERS = "WEB_ONLY_HTML_NEWSLETTER_ARCHIVE"
_TIMELINE = frozenset({"WEB_PHOTOS_RECENT", "WEB_JOURNAL_PARENT_VIEW"})

# The subdomain of the portal: `<tenant>.ouderportaal.nl`.
CONF_TENANT = "tenant"

# Extra days are read per day: the portal takes about 0.6 s for each. Days
# up to a week ahead are read when asked; later days, up to the end of the
# agenda, once a day after an update, and kept.
_LIVE_DAYS = timedelta(days=7)
# The days the portal is asked for at once.
_PARALLEL = 7

# Reasons as people write them, to the reasons of the portal.
_REASONS = {
    "ziek": AbsenceReason.ILLNESS,
    "ziekte": AbsenceReason.ILLNESS,
    "illness": AbsenceReason.ILLNESS,
    "vakantie": AbsenceReason.VACATION,
    "vacation": AbsenceReason.VACATION,
}


class OuderportaalProvider(Provider):
    """A parent account of a childcare organization's ouderportaal."""

    service = Service.OUDERPORTAAL

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the tenant, the credentials and the token."""
        super().__init__(session, config)
        self._auth = OuderportaalAuth(
            session,
            config[CONF_TENANT],
            username=config.get(CONF_USERNAME),
            password=config.get(CONF_PASSWORD),
            token=config.get(CONF_TOKEN),
        )
        self._client = OuderportaalClient(self._auth)
        # The modules the organization turned on, read at the first update.
        self._functions: frozenset[str] | None = None
        # The extra days read ahead, by child ID and day: the day they were
        # read on, and what the portal answered for the day.
        self._extra_days: dict[tuple[str, date], tuple[date, list[ExtraDay]]] = {}
        self._parallel = asyncio.Semaphore(_PARALLEL)
        # The children of the last update, to read extra days ahead for.
        self._child_ids: list[str] = []

    @property
    def stored_state(self) -> dict[str, Any]:
        """Return the extra days read ahead."""
        return {
            "extra_days": [
                {
                    "child_id": child_id,
                    "day": day.isoformat(),
                    "read_on": read_on.isoformat(),
                    "days": [extra_day.raw_data for extra_day in found],
                }
                for (child_id, day), (read_on, found) in self._extra_days.items()
            ]
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        """Take back the extra days read ahead."""
        self._extra_days = {
            (item["child_id"], date.fromisoformat(item["day"])): (
                date.fromisoformat(item["read_on"]),
                [ExtraDay(raw) for raw in item["days"]],
            )
            for item in state.get("extra_days", [])
        }

    @property
    def diagnostics(self) -> dict[str, Any]:
        """Return how many extra days are kept, by the day they were read on."""
        read_on = Counter(kept[0].isoformat() for kept in self._extra_days.values())
        return {"extra_days_read_on": dict(sorted(read_on.items()))}

    @property
    def token(self) -> str | None:
        """Return the refresh cookie."""
        return self._auth.token

    async def async_login(self, code: str | None = None) -> Account:
        """Sign in and return the parent."""
        if self._auth.token is None:
            await self._auth.async_login()
        parent = await self._client.async_get_parent()
        return Account(id=str(parent.id), title=self._auth.tenant.capitalize())

    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the children, the calendar, the timeline, logbook and newsletters.

        Like the OuderApp, a module the organization turned off is not read.
        The modules are read first, which also renews the token; the rest
        at the same time.
        """
        functions = await self._async_functions()
        today = now.astimezone(TIME_ZONE).date()
        since = today - MESSAGE_DAYS
        client = self._client
        async with _together() as group:
            read_children = group.create_task(client.async_get_children())
            read_calendar = group.create_task(
                client.async_get_calendar(today - AGENDA_PAST, today + AGENDA_AHEAD)
            )
            read_newsletters = (
                group.create_task(client.async_get_newsletters(since, today))
                if _NEWSLETTERS in functions
                else None
            )
            read_logbook = (
                group.create_task(client.async_get_logbook(since, today))
                if _LOGBOOK in functions
                else None
            )
            read_timeline = (
                group.create_task(client.async_get_timeline())
                if _TIMELINE & functions
                else None
            )
            read_notifications = group.create_task(client.async_get_notifications())
        children = [c for c in read_children.result() if c.id]
        self._child_ids = [c.id for c in children if c.id]
        days = read_calendar.result()
        newsletters = read_newsletters.result().items if read_newsletters else []
        logbook = read_logbook.result() if read_logbook else []
        cards = read_timeline.result() if read_timeline else []
        notifications = read_notifications.result()
        messages = [
            *(_newsletter(n) for n in newsletters),
            *(_conversation(c) for c in logbook),
            *(_journal(card.journal) for card in cards if card.journal),
        ]
        return Snapshot(
            children=tuple(Child(id=c.id, name=c.first_name) for c in children if c.id),
            agenda=tuple(sort_agenda(item for day in days for item in _day_items(day))),
            messages=tuple(newest_first(m for m in messages if m is not None)),
            photos=tuple(photo for card in cards for photo in self._photos(card)),
            counters={
                key: value
                for key, value in (
                    ("unread_messages", notifications.nr_of_new_messages),
                    ("unread_news", notifications.nr_of_new_news_items),
                    ("unread_newsletters", notifications.nr_of_new_newsletters),
                )
                if value is not None
            },
        )

    async def async_get_message(self, uid: str) -> Message:
        """Return a message; newsletters and logbook conversations in full.

        Opening them may mark them as read.
        """
        message = await super().async_get_message(uid)
        key = uid.split("-", 1)[1]
        if message.kind is MessageKind.NEWSLETTER:
            newsletter = await self._client.async_get_newsletter(key)
            text = html_to_text(newsletter.full_source)
            return replace(message, text=text or message.text)
        if message.kind is MessageKind.LOGBOOK:
            details = await self._client.async_get_logbook_details(key)
            files = self._logbook_files(uid, details)
            return replace(
                message,
                text=_logbook_text(details) or message.text,
                attachments=files or message.attachments,
            )
        return message

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Report a child absent for its planned slots from `start` to `end`.

        Not supported when the organization did not turn absence reports on.
        """
        await self._async_require(_ABSENCE)
        days = await self._client.async_get_absence_planning([child_id], start, end)
        slots = [
            slot
            for day in days
            for slot in day.slots
            if slot.child_id == child_id and slot.can_report
        ]
        if not slots:
            msg = "No planned care of the child in that period to report"
            raise ValueError(msg)
        code = _REASONS.get((reason or "").strip().lower(), AbsenceReason.UNKNOWN)
        remarks = reason if code is AbsenceReason.UNKNOWN else None
        await self._client.async_report_absence(slots, code, remarks=remarks)
        return [
            f"care-{child_id}-{slot.start_time.isoformat()}"
            for slot in slots
            if slot.start_time is not None
        ]

    async def _async_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[tuple[BookingOption, Any]]:
        """Return the slots a child can get an extra day in.

        Without their cost: the portal calculates it per selection. Not
        supported when the organization did not turn extra days on. Weekends
        are left out: there is no after-school care then.
        """
        await self._async_require(_EXTRA_DAYS)
        days = _weekdays(start, end)
        found = await self._async_extra_days(
            child_id, days, datetime.now(TIME_ZONE).date()
        )
        options: list[tuple[BookingOption, Any]] = []
        for day in (extra_day for each in days for extra_day in found[each]):
            for slot in day.slots:
                slot_day = slot.day or day.date
                if slot.child_id != child_id or slot_day is None:
                    continue
                option = BookingOption(
                    id=f"extra-{child_id}-{slot_day:%Y%m%d}-{len(options)}",
                    kind=BookingKind.EXTRA_DAY,
                    child_id=child_id,
                    summary=slot.label or "Extra dag",
                    start=slot.start_time or slot_day,
                    end=slot.end_time or slot_day + timedelta(days=1),
                    extra={
                        "group": slot.child_group_name,
                        "location": slot.location_name,
                        "description": slot.description,
                        "day_type": slot.day_type,
                    },
                )
                options.append((option, slot))
        return options

    async def _async_book(
        self, option: BookingOption, payload: Any, remarks: str | None
    ) -> list[str]:
        """Check the request, then make it; the organization may approve it later.

        It is billed on the invoice.
        """
        slots: list[ExtraDaySlot] = [payload]
        _raise_problems(
            await self._client.async_validate_extra_days(slots, remarks=remarks)
        )
        _raise_problems(
            await self._client.async_request_extra_days(slots, remarks=remarks)
        )
        return []

    def _open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        return self._client.async_open_media(url)

    async def _async_functions(self) -> frozenset[str]:
        """Return the modules the organization turned on, read once."""
        if self._functions is None:
            self._functions = await self._client.async_get_system_functions()
        return self._functions

    async def _async_require(self, function: str) -> None:
        """Raise `NotSupportedError` when a module is not turned on."""
        if function not in await self._async_functions():
            raise NotSupportedError

    async def _async_extra_days(
        self, child_id: str, days: list[date], today: date
    ) -> dict[date, list[ExtraDay]]:
        """Return the extra days of a child by day.

        Days read ahead today are taken as read; the others are read now,
        at the same time, and kept when they are more than a week ahead.
        """
        found: dict[date, list[ExtraDay]] = {}
        missing: list[date] = []
        for day in days:
            kept = self._extra_days.get((child_id, day))
            if kept is not None and kept[0] == today:
                found[day] = kept[1]
            else:
                missing.append(day)

        async def read(day: date) -> None:
            async with self._parallel:
                found[day] = await self._client.async_get_extra_day_slots(
                    [child_id], day
                )
            if day > today + _LIVE_DAYS:
                self._extra_days[child_id, day] = (today, found[day])

        async with _together() as group:
            for day in missing:
                group.create_task(read(day))
        return found

    async def async_read_ahead(self, now: datetime) -> None:
        """Read the extra days after the first week once a day, and keep them.

        For the children of the last update. Only days not read today are
        read, so after an error the next call reads the rest.
        """
        if _EXTRA_DAYS not in await self._async_functions():
            return
        today = now.astimezone(TIME_ZONE).date()
        days = _weekdays(today + _LIVE_DAYS + timedelta(days=1), today + AGENDA_AHEAD)
        wanted = set(days)
        self._extra_days = {
            key: kept
            for key, kept in self._extra_days.items()
            if key[0] in self._child_ids and key[1] in wanted
        }
        for child_id in self._child_ids:
            await self._async_extra_days(child_id, days, today)

    def _photos(self, card: TimelineCard) -> list[Photo]:
        child_ids = tuple(c.id for c in card.children if c.id)
        photos = []
        for photo in card.photos:
            if photo.id is None:
                continue
            file_id = f"photo-{photo.id}"
            extension = "mp4" if photo.is_video else "jpg"
            if self._attachment(
                file_id, photo.full_size_url, f"{file_id}.{extension}", None
            ):
                photos.append(
                    Photo(
                        id=file_id,
                        title=photo.description,
                        taken_at=photo.date,
                        is_video=photo.is_video,
                        child_ids=child_ids,
                    )
                )
        return photos

    def _logbook_files(
        self, uid: str, details: LogbookDetails
    ) -> tuple[Attachment, ...]:
        files = [
            self._attachment(
                f"{uid}/{item.resource_item_id or index}",
                item.url,
                item.file_name,
                item.content_type,
            )
            for index, item in enumerate(
                a for message in details.messages for a in message.attachments
            )
        ]
        files += [
            self._attachment(
                f"{uid}/photo-{photo.id}", photo.full_size_url, f"{photo.id}.jpg", None
            )
            for message in details.messages
            for photo in message.photos
        ]
        return tuple(file for file in files if file is not None)


@asynccontextmanager
async def _together() -> AsyncIterator[asyncio.TaskGroup]:
    """Run tasks at the same time; the first error stops the others.

    The error is raised as is, not in a group. Stopping the others keeps a
    failing sign-in from being tried again by each waiting request.
    """
    try:
        async with asyncio.TaskGroup() as group:
            yield group
    except ExceptionGroup as err:
        raise err.exceptions[0] from None


def _weekdays(start: date, end: date) -> list[date]:
    """Return the days from `start` to `end`, without Saturdays and Sundays."""
    days = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [day for day in days if day.weekday() < 5]


def _day_items(day: CalendarDay) -> list[AgendaItem]:
    """Return the planned care of a day, and its title as an all-day item."""
    if day.date is None:
        return []
    items = []
    if day.title:
        items.append(
            AgendaItem(
                uid=f"day-{day.date}",
                kind=ItemKind.CLOSED if day.day_type == "CLOSED" else ItemKind.EVENT,
                summary=day.title,
                start=day.date,
                end=day.date + timedelta(days=1),
                extra={"day_type": day.day_type},
            )
        )
    for planning in day.children:
        child_id = planning.child.id
        if child_id is None:
            continue
        for part in planning.planning_parts:
            if part.start_time is None:
                continue
            absent = part.absent_type is not None or part.attend is False
            items.append(
                AgendaItem(
                    uid=f"care-{child_id}-{part.start_time.isoformat()}",
                    kind=ItemKind.CARE,
                    summary="Afwezig" if absent else "Opvang",
                    start=part.start_time,
                    end=part.end_time or part.start_time,
                    child_ids=(child_id,),
                    description=part.extra_info,
                    cancelled=absent,
                    extra={
                        "booking_type": part.booking_type,
                        "booking_status": part.booking_status,
                        "absent_type": part.absent_type,
                    },
                )
            )
    return items


def _newsletter(newsletter: Newsletter) -> Message | None:
    if newsletter.id is None:
        return None
    return Message(
        uid=f"newsletter-{newsletter.id}",
        kind=MessageKind.NEWSLETTER,
        title=newsletter.mail_subject,
        text=newsletter.content_snippet,
        sent_at=newsletter.send_date,
        unread=newsletter.unread,
        extra={"type": newsletter.news_letter_type},
    )


def _conversation(conversation: LogbookConversation) -> Message | None:
    if conversation.hash is None:
        return None
    return Message(
        uid=f"logbook-{conversation.hash}",
        kind=MessageKind.LOGBOOK,
        title=conversation.subject,
        text=html_to_text(conversation.message),
        sender=conversation.last_written,
        sent_at=conversation.date,
        child_ids=tuple(c.id for c in conversation.children if c.id),
        unread=conversation.unread,
        extra={"type": conversation.type},
    )


def _journal(journal: Journal) -> Message | None:
    if journal.journal_id is None:
        return None
    return Message(
        uid=f"journal-{journal.journal_id}",
        kind=MessageKind.JOURNAL,
        title="Dagverslag",
        text=html_to_text(journal.content),
        sender=journal.written_by_name,
        sent_at=journal.date,
        child_ids=(journal.child_id,) if journal.child_id else (),
        unread=journal.is_new,
    )


def _logbook_text(details: LogbookDetails) -> str | None:
    return conversation(
        (message.date, message.written_by, html_to_text(message.message))
        for message in details.messages
    )


def _raise_problems(result: BookingResult) -> None:
    """Refuse a request the portal finds problems with, naming them."""
    if not result.has_validation_messages:
        return
    problems = [
        str(problem)
        for child in result.child_validation_messages
        for problem in child.get("validationMessages") or []
    ]
    msg = "The portal refused the request: " + ("; ".join(problems) or "no reason")
    raise ValueError(msg)
