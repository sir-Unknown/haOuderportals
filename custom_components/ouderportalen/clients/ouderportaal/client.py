"""Client for the ouderportaal parent API."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime
from typing import Any

from .auth import MediaStream, OuderportaalAuth
from .enums import AbsenceReason
from .exceptions import OuderportaalApiError, OuderportaalConnectionError
from .models import (
    AbsenceDay,
    AbsenceSlot,
    Album,
    AlbumDetails,
    Booking,
    BookingResult,
    CalendarDay,
    Child,
    ExtraDay,
    ExtraDayCosts,
    ExtraDaySlot,
    Location,
    LogbookConversation,
    LogbookDetails,
    LogbookMessage,
    MeetingTimeSlot,
    Newsletter,
    Newsletters,
    Notifications,
    Parent,
    ParentMeeting,
    TimelineCard,
)


def _api_date(value: date) -> str:
    """Return a date as the API expects it."""
    return f"{value:%Y%m%d}"


def _api_instant(millis: int) -> str:
    """Return epoch milliseconds as the app's JSON does for a date."""
    moment = datetime.fromtimestamp(millis / 1000, UTC)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{moment.microsecond // 1000:03d}Z"


def _required(value: str, name: str) -> None:
    """Raise if a required text argument is blank."""
    if not value.strip():
        msg = f"{name} must not be empty"
        raise ValueError(msg)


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
    """Read data from the ouderportaal parent API, and make requests to it.

    The write methods are not yet verified against a live account: their
    paths and payloads are taken from the parent web app. A write is never
    retried after a network error or a timeout, because the portal may have
    carried it out (`OuderportaalConnectionError`); a request the portal
    refuses raises `OuderportaalApiError`.
    """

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

    async def async_get_absence_planning(
        self, child_ids: Sequence[str], start: date, end: date
    ) -> list[AbsenceDay]:
        """Return the planning of children from start to end, to report absent.

        `child_ids` are `Child.id`s. Pass `AbsenceDay.slots` to
        `async_report_absence()`.
        """
        path = (
            f"/booking/parent/absent/children/{','.join(child_ids)}"
            f"/planning/{_api_date(start)}/{_api_date(end)}"
        )
        return [
            AbsenceDay(item)
            for item in _as_list(await self._async_get(path), "absence")
        ]

    async def async_report_absence(
        self,
        slots: Iterable[AbsenceSlot],
        reason: AbsenceReason | str,
        *,
        remarks: str | None = None,
    ) -> BookingResult:
        """Report children absent for planned slots.

        `slots` are from `async_get_absence_planning()`, and must have
        `can_report`. `reason` is an `AbsenceReason`. Activities (extras that
        the organisation plans) are not supported: the captured planning has
        none.

        Not yet verified against a live account. Taken from the web app
        (`request-absence`): `POST /booking/parent/absent/multiple` with
        `{remarks, reasonCode, childBookings: [{childId, selectedSlots,
        selectedActivities}]}`. Inferred: the response is the same
        `{hasValidationMessages, ...}` payload that extra days return.

        Raises `ValueError` for no slots or one the parent cannot report,
        and `OuderportaalApiError` when the portal refuses it.
        """
        reason = AbsenceReason(reason)
        by_child: dict[str, list[dict[str, Any]]] = {}
        for slot in slots:
            if slot.child_id is None or slot.child_group_id is None:
                msg = "slot has no child or group"
                raise ValueError(msg)
            if not slot.can_report:
                msg = "slot is waiting for confirmation and cannot be reported"
                raise ValueError(msg)
            by_child.setdefault(slot.child_id, []).append(
                {
                    "childGroupId": slot.child_group_id,
                    "selectedDate": slot.planned_date,
                    "startTime": slot.start_time,
                    "endTime": slot.end_time,
                    "metadata": slot.raw_data.get("metadata"),
                    "externalId": slot.external_id,
                    "attendanceSubCode": slot.attendance_sub_code,
                }
            )
        if not by_child:
            msg = "no slots to report"
            raise ValueError(msg)
        body: dict[str, Any] = {
            "reasonCode": reason.value,
            "childBookings": [
                {
                    "childId": child_id,
                    "selectedSlots": selected,
                    "selectedActivities": [],
                }
                for child_id, selected in by_child.items()
            ],
        }
        if remarks is not None:
            body["remarks"] = remarks
        return await self._async_process("/booking/parent/absent/multiple", body)

    async def async_get_extra_day_slots(
        self, child_ids: Sequence[str], start: date, end: date
    ) -> list[ExtraDay]:
        """Return the slots children can get an extra day in, from start to end.

        `child_ids` are `Child.id`s. Pass `ExtraDay.slots` to
        `async_request_extra_days()`.
        """
        path = (
            f"/booking/parent/extra/children/{','.join(child_ids)}"
            f"/planning/availableslots/{_api_date(start)}/{_api_date(end)}"
        )
        return [
            ExtraDay(item)
            for item in _as_list(await self._async_get(path), "extra days")
        ]

    async def async_get_extra_day_costs(
        self, slots: Iterable[ExtraDaySlot]
    ) -> list[ExtraDayCosts]:
        """Return what the slots cost, one result per child and day.

        Only calculates; it books nothing. Taken from the capture of
        `POST /booking/parent/calculate/costs`.
        """
        costs: list[ExtraDayCosts] = []
        for (child_id, day), group in _group_slots(slots).items():
            selected = [_extra_slot(slot) for slot in group]
            data = await self.auth.request(
                "POST",
                "/booking/parent/calculate/costs",
                json=[{"childId": child_id, "selectedSlots": selected}],
            )
            costs.extend(ExtraDayCosts(item, day) for item in _as_list(data, "costs"))
        return costs

    async def async_get_extra_day_expiry_options(self, start: date) -> list[int]:
        """Return until when a request can stay on hold, as epoch milliseconds.

        For `on_hold_until` of an atomic request for the day `start`.
        """
        data = await self._async_get(
            f"/booking/parent/extra/expiryoptions/{_api_date(start)}"
        )
        if not isinstance(data, list):
            msg = "Unexpected expiry options response"
            raise OuderportaalConnectionError(msg)
        return [
            item
            for item in data
            if isinstance(item, int) and not isinstance(item, bool)
        ]

    async def async_validate_extra_days(
        self,
        slots: Iterable[ExtraDaySlot],
        *,
        remarks: str | None = None,
        atomic: bool = False,
        on_hold_until: int | None = None,
    ) -> BookingResult:
        """Check an extra day request without making it.

        Takes the arguments of `async_request_extra_days()` and returns the
        `BookingResult` with the problems the portal finds; check
        `has_validation_messages`. Taken from the web app:
        `POST /booking/parent/extra/validate`, which the app sends the same
        body as the request itself.
        """
        body = _extra_body(slots, remarks, atomic, on_hold_until)
        data = await self.auth.request(
            "POST", "/booking/parent/extra/validate", json=body, write=True
        )
        return BookingResult(_as_object(data, "extra day validation"))

    async def async_request_extra_days(
        self,
        slots: Iterable[ExtraDaySlot],
        *,
        remarks: str | None = None,
        atomic: bool = False,
        on_hold_until: int | None = None,
    ) -> BookingResult:
        """Request extra days for children.

        `slots` are from `async_get_extra_day_slots()`. `atomic` makes it
        all-or-nothing, for one day, and needs `on_hold_until`, one of
        `async_get_extra_day_expiry_options()`. Pay with credit is not
        supported: the request is billed on the invoice. The result tells
        whether it was `directly_approved`; otherwise the organisation
        approves it.

        Not yet verified against a live account. Taken from the web app
        (`request-day`): `POST /booking/parent/extra/process` with
        `{atomicTransaction, remarks, onHoldUntil, childBookings: [{childId,
        date, bookings: [{dayType, selectedSlots, productCredits,
        selectedActivities, paidRemainingOnInvoice}]}]}`. Inferred: dates are
        sent as ISO strings, like the web app's JSON does, and
        `paidRemainingOnInvoice` is false.

        Raises `ValueError` for no slots or an atomic request that is not for
        one day with `on_hold_until`, and `OuderportaalApiError` when the
        portal refuses it.
        """
        body = _extra_body(slots, remarks, atomic, on_hold_until)
        return await self._async_process("/booking/parent/extra/process", body)

    async def _async_process(self, path: str, body: dict[str, Any]) -> BookingResult:
        """POST a booking request and raise when the portal refuses it."""
        data = await self.auth.request("POST", path, json=body, write=True)
        result = BookingResult(_as_object(data, "booking"))
        if result.has_validation_messages:
            msg = f"{path} was refused: {result.child_validation_messages}"
            raise OuderportaalApiError(msg, validation=result.child_validation_messages)
        return result

    async def async_send_logbook_message(
        self, message: str, reply_to: LogbookConversation
    ) -> LogbookMessage:
        """Reply in a conversation of the mailbox.

        `reply_to` is the `LogbookDetails.summary` of the conversation (the
        overview lacks the groups of the children). The message goes to the
        groups of all its children.

        Not yet verified against a live account. Taken from the web app
        (mailbox): `POST /logbook/logmessage` with
        `{originalLogMessageIds, message, subject, childChildGroups}`.
        Inferred: the payload is the new message, like `LogbookMessage`.

        Raises `ValueError` for an empty message or a conversation without
        children in a group.
        """
        _required(message, "message")
        groups = [
            {"childId": child.id, "childGroupId": child.child_group_id}
            for child in reply_to.children
            if child.child_group_id is not None
        ]
        if not groups:
            msg = "conversation has no child in a group"
            raise ValueError(msg)
        body = {
            "originalLogMessageIds": reply_to.log_message_ids,
            "message": message,
            "subject": reply_to.subject,
            "childChildGroups": groups,
        }
        return await self._async_log_message(body)

    async def async_start_logbook_conversation(
        self,
        subject: str,
        message: str,
        children: Iterable[tuple[str, str]],
        *,
        included_parent_ids: Iterable[str] = (),
    ) -> LogbookMessage:
        """Start a conversation with the groups of children.

        `children` are `(child id, group id)` pairs, like `Child.id` and the id
        of one of its `Child.active_groups`. `included_parent_ids` adds other
        parents (`OtherParent.id`).

        Not yet verified against a live account; see
        `async_send_logbook_message()`. Inferred: the group of a child is one
        of its `active_groups`, and `includedParentIds` is a list of IDs.

        Raises `ValueError` for an empty subject or message, or no children.
        """
        _required(subject, "subject")
        _required(message, "message")
        groups = [
            {"childId": child_id, "childGroupId": group_id}
            for child_id, group_id in children
        ]
        if not groups:
            msg = "no children to write about"
            raise ValueError(msg)
        body = {
            "originalLogMessageIds": None,
            "message": message,
            "subject": subject,
            "childChildGroups": groups,
            "includedParentIds": list(included_parent_ids),
        }
        return await self._async_log_message(body)

    async def _async_log_message(self, body: dict[str, Any]) -> LogbookMessage:
        data = await self.auth.request(
            "POST", "/logbook/logmessage", json=body, write=True
        )
        return LogbookMessage(_as_object(data, "log message"))

    async def async_get_parent_meetings(self) -> list[ParentMeeting]:
        """Return the parent meetings of the children.

        Taken from the web app (`GET /parentmeetings/cards`); not in the
        captures, so not yet verified against a live account.
        """
        data = await self._async_get("/parentmeetings/cards")
        return [ParentMeeting(item) for item in _as_list(data, "parent meetings")]

    async def async_get_parent_meeting(self, meeting_id: str) -> ParentMeeting:
        """Return a parent meeting with its appointments.

        `meeting_id` is `ParentMeeting.id`. Not yet verified against a live
        account.
        """
        data = await self._async_get(f"/parentmeetings/{meeting_id}")
        return ParentMeeting(_as_object(data, "parent meeting"))

    async def async_get_parent_meeting_slots(
        self, meeting_id: str
    ) -> list[MeetingTimeSlot]:
        """Return the time slots of a parent meeting, free and planned.

        Pass `MeetingScheduleSlot.id` of a free one to
        `async_book_parent_meeting()`. Not yet verified against a live
        account.
        """
        data = await self._async_get(f"/parentmeetings/{meeting_id}/relevantslots")
        return [MeetingTimeSlot(item) for item in _as_list(data, "meeting slots")]

    async def async_book_parent_meeting(
        self, schedule_slot_id: str, child_id: str
    ) -> None:
        """Book an appointment of a parent meeting for a child.

        `schedule_slot_id` is `MeetingScheduleSlot.id`; `child_id` its child.
        Taken from the web app: `PUT /parentmeetingscheduleslots/{id}/
        appointment` with `{id: child id}`. Not yet verified against a live
        account. Raises `OuderportaalApiError` when the portal refuses it, like
        for a slot that was taken: `message_codes` tells why.
        """
        _required(schedule_slot_id, "schedule_slot_id")
        _required(child_id, "child_id")
        await self.auth.request(
            "PUT",
            f"/parentmeetingscheduleslots/{schedule_slot_id}/appointment",
            json={"id": child_id},
            write=True,
        )

    async def async_cancel_parent_meeting(
        self, schedule_slot_id: str, child_id: str
    ) -> None:
        """Cancel the appointment of a child in a parent meeting.

        `schedule_slot_id` is `MeetingAppointment.schedule_slot_id`. Taken
        from the web app: `DELETE /parentmeetingscheduleslots/{id}/
        appointment?childId=`. Not yet verified against a live account.
        """
        _required(schedule_slot_id, "schedule_slot_id")
        _required(child_id, "child_id")
        await self.auth.request(
            "DELETE",
            f"/parentmeetingscheduleslots/{schedule_slot_id}/appointment",
            params={"childId": child_id},
            write=True,
        )


def _extra_slot(slot: ExtraDaySlot) -> dict[str, Any]:
    """Return a slot as the web app sends it."""
    if (
        slot.child_group_id is None
        or slot.day is None
        or slot.start_time is None
        or slot.end_time is None
    ):
        msg = "slot has no group, day or times"
        raise ValueError(msg)
    return {
        "childGroupId": slot.child_group_id,
        "selectedDate": _api_instant(slot.day),
        "startTime": slot.start_time,
        "endTime": slot.end_time,
        "metadata": slot.raw_data.get("metadata"),
        "customTimes": False,
    }


def _group_slots(
    slots: Iterable[ExtraDaySlot],
) -> dict[tuple[str, int], list[ExtraDaySlot]]:
    """Group slots by child and day, in the order given."""
    grouped: dict[tuple[str, int], list[ExtraDaySlot]] = {}
    for slot in slots:
        if slot.child_id is None or slot.day is None:
            msg = "slot has no child or day"
            raise ValueError(msg)
        grouped.setdefault((slot.child_id, slot.day), []).append(slot)
    return grouped


def _extra_body(
    slots: Iterable[ExtraDaySlot],
    remarks: str | None,
    atomic: bool,
    on_hold_until: int | None,
) -> dict[str, Any]:
    """Return the body to request or validate extra days."""
    grouped = _group_slots(slots)
    if not grouped:
        msg = "no slots to request"
        raise ValueError(msg)
    if atomic and (len({day for _, day in grouped}) > 1 or on_hold_until is None):
        msg = "an atomic request is for one day and needs on_hold_until"
        raise ValueError(msg)
    child_bookings: list[dict[str, Any]] = []
    for (child_id, day), group in grouped.items():
        by_type: dict[str | None, list[dict[str, Any]]] = {}
        for slot in group:
            by_type.setdefault(slot.day_type, []).append(_extra_slot(slot))
        child_bookings.append(
            {
                "childId": child_id,
                "date": _api_instant(day),
                "bookings": [
                    {
                        "dayType": day_type,
                        "selectedSlots": selected,
                        "productCredits": [],
                        "selectedActivities": [],
                        "paidRemainingOnInvoice": False,
                    }
                    for day_type, selected in by_type.items()
                ],
            }
        )
    body: dict[str, Any] = {
        "atomicTransaction": atomic,
        "onHoldUntil": on_hold_until,
        "childBookings": child_bookings,
    }
    if remarks is not None:
        body["remarks"] = remarks
    return body
