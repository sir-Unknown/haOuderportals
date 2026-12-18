"""The provider of childcare in a Konnect ouderportaal."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from aiohttp import ClientSession

from ..clients.media import MediaStream
from ..clients.ouderportaal import (
    AbsenceReason,
    BookingResult,
    CalendarDay,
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
        """
        functions = await self._async_functions()
        today = now.astimezone(TIME_ZONE).date()
        children = [c for c in await self._client.async_get_children() if c.id]
        days = await self._client.async_get_calendar(
            today - AGENDA_PAST, today + AGENDA_AHEAD
        )
        since = today - MESSAGE_DAYS
        newsletters = (
            (await self._client.async_get_newsletters(since, today)).items
            if _NEWSLETTERS in functions
            else []
        )
        logbook = (
            await self._client.async_get_logbook(since, today)
            if _LOGBOOK in functions
            else []
        )
        cards = await self._client.async_get_timeline() if _TIMELINE & functions else []
        notifications = await self._client.async_get_notifications()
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
        supported when the organization did not turn extra days on.
        """
        await self._async_require(_EXTRA_DAYS)
        options: list[tuple[BookingOption, Any]] = []
        for day in await self._client.async_get_extra_day_slots([child_id], start, end):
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
