"""Tests of the Konnect ouderportaal provider."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.ouderportals.clients.errors import PortalConnectionError
from custom_components.ouderportals.clients.ouderportaal import (
    AbsenceDay,
    AbsenceReason,
    BookingResult,
    CalendarDay,
    Child,
    ExtraDay,
    LogbookConversation,
    LogbookDetails,
    Newsletter,
    Newsletters,
    Notifications,
    OuderportaalClient,
    Parent,
    TimelineCard,
)
from custom_components.ouderportals.clients.times import TIME_ZONE
from custom_components.ouderportals.providers.model import (
    BookingKind,
    ItemKind,
    MessageKind,
    NotSupportedError,
)
from custom_components.ouderportals.providers.ouderportaal import (
    OuderportaalProvider,
)

from .conftest import NOW, session, stub_client


def ms(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> int:
    """Return a local time as the epoch milliseconds the portal sends."""
    moment = datetime(year, month, day, hour, minute, tzinfo=TIME_ZONE)
    return round(moment.timestamp() * 1000)


CALENDAR = [
    {
        "date": ms(2026, 12, 21),
        "dayType": "NORMAL",
        "children": [
            {
                "child": {"id": "c1", "firstName": "Sam"},
                "combinedPlanningParts": [
                    {
                        "planningParts": [
                            {
                                "startTime": ms(2026, 12, 21, 8),
                                "endTime": ms(2026, 12, 21, 13),
                                "attend": True,
                                "bookingType": "PLANNED",
                            },
                            {
                                "startTime": ms(2026, 12, 21, 13),
                                "endTime": ms(2026, 12, 21, 18),
                                "attend": False,
                                "absentType": "ILLNESS",
                            },
                        ]
                    }
                ],
            }
        ],
    },
    {"date": ms(2026, 12, 25), "dayType": "CLOSED", "title": "Kerst", "children": []},
]
TIMELINE: list[dict[str, Any]] = [
    {
        "type": "photo",
        "date": ms(2026, 12, 17, 10),
        "children": [{"id": "c1"}],
        "photos": [
            {
                "id": "ph1",
                "description": "Spelen",
                "date": ms(2026, 12, 17, 10),
                "mediaType": "video",
                "fullSizeUrl": "https://media.example.com/v.mp4",
            },
            {"id": "ph2", "description": "Zonder bestand"},
        ],
    },
    {
        "type": "journal",
        "journal": {
            "journalId": "j1",
            "date": ms(2026, 12, 17, 18),
            "childId": "c1",
            "writtenByName": "Juf Anna",
            "content": "<p>Goed geslapen</p>",
            "isNew": True,
        },
    },
]
CONVERSATION = {
    "logMessageMessageId": "h1",
    "subject": "Vraagje",
    "message": "<p>Hoe ging het?</p>",
    "date": ms(2026, 12, 16, 9),
    "lastWritten": "Ouder",
    "unread": False,
    "children": [{"id": "c1"}],
}


def _provider(**results: Any) -> tuple[OuderportaalProvider, Any]:
    provider = OuderportaalProvider(session(), {"tenant": "test", "token": "r"})
    defaults: dict[str, Any] = {
        "async_get_children": [Child.from_api({"id": "c1", "firstName": "Sam"})],
        "async_get_calendar": [CalendarDay.from_api(day) for day in CALENDAR],
        "async_get_newsletters": Newsletters.from_api(
            {
                "newsletterItems": [
                    {
                        "generatedHtmlNewsLetterId": "n1",
                        "sendDate": ms(2026, 12, 15, 12),
                        "mailSubject": "December",
                        "contentSnippet": "Beste ouders...",
                        "unread": True,
                    }
                ]
            }
        ),
        "async_get_logbook": [LogbookConversation.from_api(CONVERSATION)],
        "async_get_timeline": [TimelineCard.from_api(card) for card in TIMELINE],
        "async_get_notifications": Notifications.from_api(
            {"nrOfNewMessages": None, "nrOfNewNewsletters": 1}
        ),
        "async_get_parent": Parent.from_api({"id": "p1", "fullname": "Ouder Een"}),
        "async_get_system_functions": frozenset(
            {
                "WEB_PARENT_LOGBOOK",
                "WEB_ONLY_HTML_NEWSLETTER_ARCHIVE",
                "WEB_PHOTOS_RECENT",
                "WEB_PARENT_BOOKING_ABSENCE",
                "WEB_PARENT_BOOKING_EXTRA",
            }
        ),
    }
    return provider, stub_client(provider, OuderportaalClient, **(defaults | results))


async def test_login() -> None:
    """With a refresh cookie, signing in reads the parent."""
    provider, _ = _provider()

    account = await provider.async_login()

    assert (account.id, account.title) == ("p1", "Test")


async def test_agenda() -> None:
    """Planned care per part of the day; an absent part reads as absent."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    assert client.async_get_calendar.await_args.args == (
        date(2026, 12, 11),
        date(2027, 2, 16),
    )
    morning, afternoon, christmas = snapshot.agenda
    assert (morning.uid, morning.kind, morning.summary, morning.cancelled) == (
        "care-c1-2026-12-21T07:00:00+00:00",
        ItemKind.CARE,
        "Opvang",
        False,
    )
    assert morning.start == datetime(2026, 12, 21, 8, tzinfo=TIME_ZONE)
    assert (afternoon.summary, afternoon.cancelled) == ("Afwezig", True)
    assert afternoon.extra["absent_type"] == "ILLNESS"
    assert (christmas.kind, christmas.summary, christmas.start, christmas.end) == (
        ItemKind.CLOSED,
        "Kerst",
        date(2026, 12, 25),
        date(2026, 12, 26),
    )


async def test_messages_and_photos() -> None:
    """Newsletters, logbook and day reports; photos of the timeline."""
    provider, _ = _provider()

    snapshot = await provider.async_update(NOW)

    journal, conversation, newsletter = snapshot.messages
    assert (journal.uid, journal.kind, journal.text, journal.sender) == (
        "journal-j1",
        MessageKind.JOURNAL,
        "Goed geslapen",
        "Juf Anna",
    )
    assert (journal.child_ids, journal.unread) == (("c1",), True)
    assert (conversation.uid, conversation.text) == ("logbook-h1", "Hoe ging het?")
    assert (newsletter.uid, newsletter.text, newsletter.unread) == (
        "newsletter-n1",
        "Beste ouders...",
        True,
    )
    [video] = snapshot.photos
    assert (video.id, video.title, video.is_video, video.child_ids) == (
        "photo-ph1",
        "Spelen",
        True,
        ("c1",),
    )
    assert snapshot.counters == {"unread_newsletters": 1}


async def test_modules_turned_off() -> None:
    """Modules the organization turned off are not read; the list is read once."""
    provider, client = _provider(async_get_system_functions=frozenset())

    snapshot = await provider.async_update(NOW)
    await provider.async_update(NOW)

    assert (snapshot.messages, snapshot.photos) == ((), ())
    assert snapshot.agenda
    client.async_get_newsletters.assert_not_awaited()
    client.async_get_logbook.assert_not_awaited()
    client.async_get_timeline.assert_not_awaited()
    assert client.async_get_system_functions.await_count == 1


async def test_extra_days_disabled_but_absence_enabled() -> None:
    """An account can report absence without being able to book extra care."""
    provider, client = _provider(
        async_get_system_functions=frozenset({"WEB_PARENT_BOOKING_ABSENCE"}),
        async_get_absence_planning=[],
    )
    day = date(2027, 1, 4)

    with pytest.raises(NotSupportedError):
        await provider.async_get_booking_options("c1", day, day)
    client.async_get_extra_day_slots.assert_not_awaited()

    with pytest.raises(ValueError, match="No planned care"):
        await provider.async_report_absence("c1", day, day, None)


async def test_absence_disabled() -> None:
    """Without the absence module, do not request planning or report absence."""
    provider, client = _provider(async_get_system_functions=frozenset())
    day = date(2027, 1, 4)

    with pytest.raises(NotSupportedError):
        await provider.async_report_absence("c1", day, day, None)

    client.async_get_absence_planning.assert_not_awaited()
    client.async_report_absence.assert_not_awaited()


async def test_whole_messages() -> None:
    """A newsletter reads in full; a logbook conversation with its files."""
    details = LogbookDetails.from_api(
        {
            "summary": CONVERSATION,
            "messages": [
                {
                    "logMessageId": "m1",
                    "message": "<p>Hoe ging het?</p>",
                    "writtenBy": "Ouder",
                    "date": ms(2026, 12, 16, 9),
                    "attachmentContentItems": [
                        {
                            "resourceItemId": "r1",
                            "fileName": "brief.pdf",
                            "contentType": "application/pdf",
                            "awsUrl": "https://media.example.com/brief.pdf",
                        }
                    ],
                    "photos": [{"id": "ph9", "fullSizeUrl": "https://m.example.com/9"}],
                },
                {
                    "logMessageId": "m2",
                    "message": "Goed!",
                    "writtenBy": "Juf Anna",
                    "date": ms(2026, 12, 16, 11),
                },
            ],
        }
    )
    newsletter = Newsletter.from_api({"fullSource": "<h1>December</h1><p>Feest</p>"})
    provider, client = _provider(
        async_get_logbook_details=details, async_get_newsletter=newsletter
    )
    await provider.async_update(NOW)

    conversation = await provider.async_get_message("logbook-h1")
    full = await provider.async_get_message("newsletter-n1")

    client.async_get_logbook_details.assert_awaited_once_with("h1")
    assert conversation.text == (
        "16-12-2026 09:00 Ouder:\nHoe ging het?\n\n16-12-2026 11:00 Juf Anna:\nGoed!"
    )
    assert [(a.id, a.name, a.content_type) for a in conversation.attachments] == [
        ("logbook-h1/r1", "brief.pdf", "application/pdf"),
        ("logbook-h1/photo-ph9", "ph9.jpg", None),
    ]
    client.async_get_newsletter.assert_awaited_once_with("n1")
    assert full.text == "December\nFeest"


def _absence_day(*slots: dict[str, Any]) -> AbsenceDay:
    return AbsenceDay.from_api(
        {
            "localDateString": "2026-12-21",
            "childPlanning": [
                {
                    "child": {"childId": "c1"},
                    "childGroupPlanning": [{"childPlanning": list(slots)}],
                }
            ],
        }
    )


@pytest.mark.parametrize(
    ("reason", "code", "remarks"),
    [
        ("Ziek", AbsenceReason.ILLNESS, None),
        ("vakantie", AbsenceReason.VACATION, None),
        ("Naar opa en oma", AbsenceReason.UNKNOWN, "Naar opa en oma"),
        (None, AbsenceReason.UNKNOWN, None),
    ],
)
async def test_report_absence(
    reason: str | None, code: AbsenceReason, remarks: str | None
) -> None:
    """The planned slots are reported; a reason of its own goes as remark."""
    day = _absence_day(
        {"startTime": ms(2026, 12, 21, 8), "plannedDate": ms(2026, 12, 21)},
        {"startTime": ms(2026, 12, 21, 13), "toConfirmDay": {"expired": False}},
    )
    provider, client = _provider(
        async_get_absence_planning=[day],
        async_report_absence=BookingResult.from_api({"hasValidationMessages": False}),
    )

    done = await provider.async_report_absence(
        "c1", date(2026, 12, 21), date(2026, 12, 21), reason
    )

    assert done == ["care-c1-2026-12-21T07:00:00+00:00"]
    [slots, sent] = client.async_report_absence.await_args.args
    assert [slot.start_time for slot in slots] == [
        datetime(2026, 12, 21, 8, tzinfo=TIME_ZONE)
    ]
    assert sent is code
    assert client.async_report_absence.await_args.kwargs == {"remarks": remarks}


async def test_report_absence_without_planning() -> None:
    """Nothing planned in the period is refused."""
    provider, client = _provider(async_get_absence_planning=[_absence_day()])

    with pytest.raises(ValueError, match="No planned care"):
        await provider.async_report_absence(
            "c1", date(2026, 12, 21), date(2026, 12, 21), None
        )
    client.async_report_absence.assert_not_awaited()


EXTRA_DAY = {
    "date": ms(2026, 12, 21),
    "localDateString": "2026-12-21",
    "childPlanningAndAvailableSlots": [
        {
            "child": {"childId": child_id},
            "childGroupPlanningAndAvailableSlots": [
                {
                    "dayType": "holiday",
                    "availableSlotsInfo": {
                        "bookableSlots": [
                            {
                                "childGroup": {
                                    "name": "Groep A",
                                    "location": {"name": "Locatie A"},
                                },
                                "startTime": ms(2026, 12, 21, 8),
                                "endTime": ms(2026, 12, 21, 18),
                                "label": "Hele dag",
                                "description": "Een dag",
                            }
                        ]
                    },
                }
            ],
        }
        for child_id in ("c1", "c2")
    ],
}


def _result(**fields: Any) -> BookingResult:
    return BookingResult.from_api({"hasValidationMessages": False, **fields})


async def test_extra_day() -> None:
    """The slots of the child are offered; booking checks, then requests."""
    provider, client = _provider(
        async_get_extra_day_slots=[ExtraDay.from_api(EXTRA_DAY)],
        async_validate_extra_days=_result(),
        async_request_extra_days=_result(directlyApproved=True),
    )

    [option] = await provider.async_get_booking_options(
        "c1", date(2026, 12, 21), date(2026, 12, 21)
    )

    client.async_get_extra_day_slots.assert_awaited_once_with(
        ["c1"], date(2026, 12, 21)
    )
    assert (option.kind, option.summary, option.child_id) == (
        BookingKind.EXTRA_DAY,
        "Hele dag",
        "c1",
    )
    assert option.start == datetime(2026, 12, 21, 8, tzinfo=TIME_ZONE)
    assert option.extra == {
        "group": "Groep A",
        "location": "Locatie A",
        "description": "Een dag",
        "day_type": "holiday",
    }

    assert await provider.async_book(option.id, "Opa ziek") == []
    for method in (client.async_validate_extra_days, client.async_request_extra_days):
        [slot] = method.await_args.args[0]
        assert slot.child_id == "c1"
        assert method.await_args.kwargs == {"remarks": "Opa ziek"}


async def test_extra_day_refused() -> None:
    """Problems the portal finds refuse the request before it is made."""
    problems = [{"childId": "c1", "validationMessages": ["Groep vol"]}]
    provider, client = _provider(
        async_get_extra_day_slots=[ExtraDay.from_api(EXTRA_DAY)],
        async_validate_extra_days=_result(
            hasValidationMessages=True, childValidationMessages=problems
        ),
    )
    [option] = await provider.async_get_booking_options(
        "c1", date(2026, 12, 21), date(2026, 12, 21)
    )

    with pytest.raises(ValueError, match="Groep vol"):
        await provider.async_book(option.id)
    client.async_request_extra_days.assert_not_awaited()


def _slots_on(day: date) -> list[ExtraDay]:
    """Return what the portal answers for a day: one afternoon slot of c1."""
    start = ms(day.year, day.month, day.day, 13)
    return [
        ExtraDay.from_api(
            {
                "date": ms(day.year, day.month, day.day),
                "localDateString": day.isoformat(),
                "childPlanningAndAvailableSlots": [
                    {
                        "child": {"childId": "c1"},
                        "childGroupPlanningAndAvailableSlots": [
                            {
                                "dayType": "normal",
                                "availableSlotsInfo": {
                                    "bookableSlots": [
                                        {
                                            "startTime": start,
                                            "endTime": start + 5 * 3600 * 1000,
                                            "label": "Middag",
                                        }
                                    ]
                                },
                            }
                        ],
                    }
                ],
            }
        )
    ]


def _read_days(client: Any) -> list[date]:
    """Return the days the portal was asked for, in order."""
    return sorted(call.args[1] for call in client.async_get_extra_day_slots.mock_calls)


def _per_day_provider(**results: Any) -> tuple[OuderportaalProvider, Any]:
    provider, client = _provider(**results)
    client.async_get_extra_day_slots.side_effect = lambda _ids, day: _slots_on(day)
    return provider, client


async def test_extra_days_per_weekday(freezer: FrozenDateTimeFactory) -> None:
    """Each weekday is asked for on its own; weekends are never asked for."""
    freezer.move_to(NOW)
    provider, client = _per_day_provider()

    options = await provider.async_get_booking_options(
        "c1", date(2026, 12, 18), date(2026, 12, 22)
    )

    days = [date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22)]
    assert _read_days(client) == days
    assert [option.start for option in options] == [
        datetime(day.year, day.month, day.day, 13, tzinfo=TIME_ZONE) for day in days
    ]
    assert [option.id for option in options] == [
        "extra-c1-20261218-0",
        "extra-c1-20261221-1",
        "extra-c1-20261222-2",
    ]


async def test_days_after_a_week_are_read_ahead(
    freezer: FrozenDateTimeFactory,
) -> None:
    """Reading ahead reads the weekdays after the first week once a day.

    Options for those days come from what was read that day; days within a
    week are always asked for. The update itself reads no extra days.
    """
    freezer.move_to(NOW)
    provider, client = _per_day_provider()

    await provider.async_update(NOW)
    assert _read_days(client) == []
    await provider.async_read_ahead(NOW)

    ahead = _read_days(client)
    assert (ahead[0], ahead[-1]) == (date(2026, 12, 28), date(2027, 2, 16))
    assert all(day.weekday() < 5 for day in ahead)
    assert len(ahead) == len(set(ahead))
    assert provider.diagnostics == {"extra_days_read_on": {"2026-12-18": len(ahead)}}

    client.async_get_extra_day_slots.reset_mock()
    later = await provider.async_get_booking_options(
        "c1", date(2027, 1, 4), date(2027, 1, 8)
    )
    await provider.async_read_ahead(NOW + timedelta(hours=1))
    assert len(later) == 5
    assert _read_days(client) == []

    soon = await provider.async_get_booking_options(
        "c1", date(2026, 12, 21), date(2026, 12, 21)
    )
    assert len(soon) == 1
    assert _read_days(client) == [date(2026, 12, 21)]

    client.async_get_extra_day_slots.reset_mock()
    freezer.tick(timedelta(days=1))
    await provider.async_read_ahead(NOW + timedelta(days=1))
    assert _read_days(client)[0] == date(2026, 12, 28)


async def test_read_ahead_failure_reads_the_rest_later(
    freezer: FrozenDateTimeFactory,
) -> None:
    """A day the portal fails stops reading ahead; the next time reads the rest."""
    freezer.move_to(NOW)
    failing = date(2027, 1, 4)

    def answer(_ids: list[str], day: date) -> list[ExtraDay]:
        if day == failing:
            raise PortalConnectionError("timeout")
        return _slots_on(day)

    provider, client = _provider()
    client.async_get_extra_day_slots.side_effect = answer
    await provider.async_update(NOW)

    with pytest.raises(PortalConnectionError):
        await provider.async_read_ahead(NOW)
    client.async_get_extra_day_slots.reset_mock()
    client.async_get_extra_day_slots.side_effect = lambda _ids, day: _slots_on(day)
    await provider.async_read_ahead(NOW + timedelta(hours=1))

    again = _read_days(client)
    assert failing in again
    assert date(2026, 12, 28) not in again


async def test_update_raises_the_error_of_a_read() -> None:
    """Reads at the same time: an error is raised as is, for the coordinator."""
    provider, _ = _provider(async_get_timeline=PortalConnectionError("down"))

    with pytest.raises(PortalConnectionError, match="down"):
        await provider.async_update(NOW)


async def test_read_ahead_is_kept_over_a_restart(
    freezer: FrozenDateTimeFactory,
) -> None:
    """The days read ahead come back from the stored state, as JSON."""
    freezer.move_to(NOW)
    first, _ = _per_day_provider()
    await first.async_update(NOW)
    await first.async_read_ahead(NOW)
    state = json.loads(json.dumps(first.stored_state))

    provider, client = _per_day_provider()
    provider.restore_state(state)
    options = await provider.async_get_booking_options(
        "c1", date(2027, 1, 4), date(2027, 1, 4)
    )

    assert [option.start for option in options] == [
        datetime(2027, 1, 4, 13, tzinfo=TIME_ZONE)
    ]
    assert _read_days(client) == []
