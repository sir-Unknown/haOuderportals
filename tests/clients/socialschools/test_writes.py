"""Tests for the write actions and the data they need."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any

from aiohttp import ClientSession
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.socialschools import (
    AbsenceReport,
    AbsenceReportType,
    Meeting,
    MeetingLocationType,
    MeetingSet,
    SocialSchoolsApiError,
    SocialSchoolsAuth,
    SocialSchoolsClient,
    SocialSchoolsConnectionError,
    Timeslot,
)

from .conftest import (
    REFRESH_TOKEN,
    add_api,
    add_token,
    json_handler,
    status_handler,
    token_payload,
)

ROLE = {"roletypeid": "3", "schoolid": "7"}
SICK = AbsenceReportType({"id": 1, "description": "Ziek", "requireEndDate": False})
LEAVE = AbsenceReportType({"id": 2, "description": "Verlof", "requireEndDate": True})
# 08:30 in a UTC+1 time zone, and the same moment as the web app sends it.
MORNING = datetime(2026, 12, 21, 8, 30, tzinfo=timezone(timedelta(hours=1)))
MORNING_API = "2026-12-21T07:30:00Z"
SLOT: dict[str, Any] = {
    "id": 51,
    "start": "2027-01-12T18:00:00Z",
    "end": "2027-01-12T18:10:00Z",
    "status": 0,
    "blockId": 41,
    "meetingId": None,
    "timestamp": "AAAAAAAB",
    "notes": None,
    "available": True,
    "hasReservation": False,
    "locked": False,
}
MEETING_SET = MeetingSet(
    {
        "id": 31,
        "meetingLocationType": 1,
        "blocks": [{"id": 41, "timeslots": [SLOT]}],
        "meetings": [{"id": 61, "studentId": 11, "parentIds": [42]}],
    }
)
MEETING = Meeting({"id": 61, "studentId": 11, "meetingLocationType": 1})


@pytest.fixture
def client(
    session: ClientSession, aresponses: ResponsesMockServer
) -> SocialSchoolsClient:
    """Return a signed-in client."""
    add_token(aresponses, json_handler(token_payload()))
    return SocialSchoolsClient(SocialSchoolsAuth(session, refresh_token=REFRESH_TOKEN))


def _role(call: dict[str, Any]) -> dict[str, str]:
    return {key: call["headers"][key] for key in ROLE}


# Absence.


async def test_get_absence_report_types(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """The reasons are returned for a role."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereporttype",
        json_handler([SICK.raw_data, LEAVE.raw_data, "junk"]),
    )

    sick, leave = await client.async_get_absence_report_types(3, 7)

    assert _role(calls[0]) == ROLE
    assert (sick.id, sick.description, sick.require_end_date) == (1, "Ziek", False)
    assert leave.require_end_date is True


async def test_report_absence_whole_days(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Whole days run from midnight UTC of the first to after the last day."""
    report = {"id": 81, "allDay": True, "studentIds": [11, 12]}
    calls = add_api(
        aresponses,
        "/api/v1/absencereport",
        json_handler(report),
        method="POST",
    )

    created = await client.async_report_absence(
        3, 7, [11, 12], LEAVE, date(2026, 12, 21), end=date(2026, 12, 23)
    )

    assert created is not None
    assert created.id == 81
    (call,) = calls
    assert _role(call) == ROLE
    assert call["json"] == {
        "studentIds": [11, 12],
        "type": 2,
        "allDay": True,
        "start": "2026-12-21T00:00:00.000Z",
        "end": "2026-12-24T00:00:00.000Z",
    }


async def test_report_absence_open_ended(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Part of a day without an end sends no end; no content returns None."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport",
        status_handler(204),
        method="POST",
    )

    created = await client.async_report_absence(3, 7, [11], SICK, MORNING)

    assert created is None
    assert calls[0]["json"] == {
        "studentIds": [11],
        "type": 1,
        "allDay": False,
        "start": MORNING_API,
        "end": None,
    }


async def test_report_absence_part_of_day(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Times are sent in UTC, without fractions."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport",
        json_handler({"id": 82}),
        method="POST",
    )

    await client.async_report_absence(
        3, 7, [11], SICK, MORNING, end=MORNING + timedelta(hours=2, microseconds=5)
    )

    assert calls[0]["json"]["end"] == "2026-12-21T09:30:00Z"


@pytest.mark.parametrize(
    ("students", "kind", "times", "match"),
    [
        ([], SICK, (date(2026, 12, 21), None), "no students"),
        ([11], AbsenceReportType({}), (date(2026, 12, 21), None), "no ID"),
        ([11], LEAVE, (date(2026, 12, 21), None), "needs an end"),
        ([11], SICK, (date(2026, 12, 21), MORNING), "both be dates"),
        ([11], SICK, (MORNING, date(2026, 12, 22)), "both be dates"),
        ([11], SICK, (date(2026, 12, 21), date(2026, 12, 20)), "before start"),
    ],
)
async def test_report_absence_invalid(
    client: SocialSchoolsClient,
    students: list[int],
    kind: AbsenceReportType,
    times: tuple[datetime | date, datetime | date | None],
    match: str,
) -> None:
    """Invalid input is refused before anything is sent."""
    start, end = times
    with pytest.raises(ValueError, match=match):
        await client.async_report_absence(3, 7, students, kind, start, end=end)


async def test_report_absence_refused(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A student still absent without an end is refused with 409."""
    add_api(aresponses, "/api/v1/absencereport", status_handler(409), method="POST")

    with pytest.raises(SocialSchoolsApiError) as err:
        await client.async_report_absence(3, 7, [11], SICK, MORNING)

    assert err.value.status == 409


async def test_report_absence_not_retried(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A server error is not retried: the absence may have been reported."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport",
        status_handler(502),
        repeat=2,
        method="POST",
    )

    with pytest.raises(SocialSchoolsConnectionError):
        await client.async_report_absence(3, 7, [11], SICK, MORNING)

    assert len(calls) == 1


async def test_end_absence_whole_days(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """An all-day report ends at local midnight after the last day."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport/81/close",
        status_handler(200),
        method="POST",
    )
    report = AbsenceReport({"id": 81, "allDay": True})

    await client.async_end_absence(3, 7, report, MORNING)

    expected = datetime(2026, 12, 22).astimezone().astimezone(UTC)
    assert calls[0]["json"] == {"end": expected.strftime("%Y-%m-%dT%H:%M:%SZ")}
    assert _role(calls[0]) == ROLE


async def test_end_absence_part_of_day(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A report of part of a day ends at the given time."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport/82/close",
        status_handler(200),
        method="POST",
    )

    await client.async_end_absence(
        3, 7, AbsenceReport({"id": 82, "allDay": False}), MORNING
    )

    assert calls[0]["json"] == {"end": MORNING_API}


@pytest.mark.parametrize(
    ("report", "end", "match"),
    [
        (AbsenceReport({"allDay": True}), date(2026, 12, 21), "no ID"),
        (AbsenceReport({"id": 82, "allDay": False}), date(2026, 12, 21), "datetime"),
    ],
)
async def test_end_absence_invalid(
    client: SocialSchoolsClient, report: AbsenceReport, end: date, match: str
) -> None:
    """Invalid input is refused before anything is sent."""
    with pytest.raises(ValueError, match=match):
        await client.async_end_absence(3, 7, report, end)


async def test_delete_absence(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A report that has not started is deleted."""
    calls = add_api(
        aresponses,
        "/api/v1/absencereport/81",
        status_handler(204),
        method="DELETE",
    )

    await client.async_delete_absence(3, 7, 81)

    assert _role(calls[0]) == ROLE


# Messages.


async def test_send_message(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A reply is posted in the topic and returned."""
    calls = add_api(
        aresponses,
        "/api/v1/inboxes/5/topics/t-1/messages",
        json_handler({"id": "m-9", "body": "Dank"}),
        method="POST",
    )

    message = await client.async_send_message(3, 7, 5, "t-1", "Dank")

    assert message is not None
    assert message.raw_data["id"] == "m-9"
    assert calls[0]["json"] == {"postMedia": [], "media": [], "body": "Dank"}
    assert _role(calls[0]) == ROLE


async def test_send_message_without_content(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A response without content returns None."""
    add_api(
        aresponses,
        "/api/v1/inboxes/5/topics/t-1/messages",
        status_handler(201),
        method="POST",
    )

    assert await client.async_send_message(3, 7, 5, "t-1", "Dank") is None


@pytest.mark.parametrize("body", ["", "  ", "x" * 5001])
async def test_send_message_invalid(client: SocialSchoolsClient, body: str) -> None:
    """Empty and too long messages are refused before anything is sent."""
    with pytest.raises(ValueError, match=r"empty|longer than"):
        await client.async_send_message(3, 7, 5, "t-1", body)


# Parent meetings.


async def test_book_parent_meeting(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """The slot is sent back as read, with the meeting and status assigned."""
    calls = add_api(
        aresponses,
        "/api/v1/meetings/sets/31/timeslots/51",
        json_handler({}),
        method="PUT",
    )
    (slot,) = MEETING_SET.blocks[0].timeslots

    await client.async_book_parent_meeting(3, 7, MEETING_SET, slot, MEETING)

    assert _role(calls[0]) == ROLE
    assert calls[0]["json"] == {
        "id": 51,
        "start": "2027-01-12T18:00:00Z",
        "end": "2027-01-12T18:10:00Z",
        "status": 3,
        "blockId": 41,
        "meetingId": 61,
        "timestamp": "AAAAAAAB",
        "notes": None,
    }


async def test_book_parent_meeting_parents_choose(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A chosen location that differs from the meeting's is saved first."""
    location_calls = add_api(
        aresponses,
        "/api/v1/meetings/sets/31/meetings/61/meetingLocationType",
        json_handler({}),
        method="PUT",
    )
    slot_calls = add_api(
        aresponses,
        "/api/v1/meetings/sets/31/timeslots/51",
        json_handler({}),
        method="PUT",
    )
    round_ = MeetingSet({**MEETING_SET.raw_data, "meetingLocationType": 3})

    await client.async_book_parent_meeting(
        3,
        7,
        round_,
        Timeslot(SLOT),
        MEETING,
        location_type=MeetingLocationType.VIDEO,
    )

    assert location_calls[0]["json"] == {"meetingLocationType": 2}
    assert _role(location_calls[0]) == ROLE
    assert slot_calls[0]["json"]["meetingId"] == 61


async def test_book_parent_meeting_round_location(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A fixed location of the round wins over the given one."""
    location_calls = add_api(
        aresponses,
        "/api/v1/meetings/sets/31/meetings/61/meetingLocationType",
        json_handler({}),
        method="PUT",
    )
    add_api(
        aresponses,
        "/api/v1/meetings/sets/31/timeslots/51",
        json_handler({}),
        method="PUT",
    )
    round_ = MeetingSet({**MEETING_SET.raw_data, "meetingLocationType": 2})

    await client.async_book_parent_meeting(
        3,
        7,
        round_,
        Timeslot(SLOT),
        MEETING,
        location_type=MeetingLocationType.ON_PREMISES,
    )

    assert location_calls[0]["json"] == {"meetingLocationType": 2}


@pytest.mark.parametrize("location_type", [None, MeetingLocationType.PARENTS_CHOOSE])
async def test_book_parent_meeting_needs_choice(
    client: SocialSchoolsClient, location_type: MeetingLocationType | None
) -> None:
    """A round where parents choose needs a location before anything is sent."""
    round_ = MeetingSet({**MEETING_SET.raw_data, "meetingLocationType": 3})

    with pytest.raises(ValueError, match="lets parents choose"):
        await client.async_book_parent_meeting(
            3, 7, round_, Timeslot(SLOT), MEETING, location_type=location_type
        )


@pytest.mark.parametrize("status", [409, 410])
async def test_book_parent_meeting_taken(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer, status: int
) -> None:
    """A slot that another family took raises with its status."""
    add_api(
        aresponses,
        "/api/v1/meetings/sets/31/timeslots/51",
        status_handler(status),
        method="PUT",
    )

    with pytest.raises(SocialSchoolsApiError) as err:
        await client.async_book_parent_meeting(
            3, 7, MEETING_SET, Timeslot(SLOT), MEETING
        )

    assert err.value.status == status


@pytest.mark.parametrize(
    ("meeting_set", "slot", "meeting", "match"),
    [
        (MEETING_SET, Timeslot({**SLOT, "available": False}), MEETING, "not available"),
        (MEETING_SET, Timeslot(SLOT), Meeting({}), "meeting has no ID"),
        (MeetingSet({}), Timeslot(SLOT), MEETING, "has no ID"),
    ],
)
async def test_book_parent_meeting_invalid(
    client: SocialSchoolsClient,
    meeting_set: MeetingSet,
    slot: Timeslot,
    meeting: Meeting,
    match: str,
) -> None:
    """Invalid input is refused before anything is sent."""
    with pytest.raises(ValueError, match=match):
        await client.async_book_parent_meeting(3, 7, meeting_set, slot, meeting)


async def test_cancel_parent_meeting(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Freeing a slot sends it without meeting and with status open."""
    calls = add_api(
        aresponses,
        "/api/v1/meetings/sets/31/timeslots/51",
        status_handler(204),
        method="PUT",
    )
    booked = Timeslot({**SLOT, "status": 3, "meetingId": 61, "available": False})

    await client.async_cancel_parent_meeting(3, 7, MEETING_SET, booked)

    assert calls[0]["json"]["meetingId"] is None
    assert calls[0]["json"]["status"] == 0


@pytest.mark.parametrize(
    ("slot", "match"),
    [
        (Timeslot(SLOT), "not booked"),
        (Timeslot({**SLOT, "meetingId": 61, "locked": True}), "locked"),
    ],
)
async def test_cancel_parent_meeting_invalid(
    client: SocialSchoolsClient, slot: Timeslot, match: str
) -> None:
    """Slots the user cannot free are refused before anything is sent."""
    with pytest.raises(ValueError, match=match):
        await client.async_cancel_parent_meeting(3, 7, MEETING_SET, slot)


async def test_read_errors_stay_connection_errors(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A 4xx response to a read is not an API error."""
    add_api(aresponses, "/api/v1/absencereporttype", status_handler(404))

    with pytest.raises(SocialSchoolsConnectionError):
        await client.async_get_absence_report_types(3, 7)
