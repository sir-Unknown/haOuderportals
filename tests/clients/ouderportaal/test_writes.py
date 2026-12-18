"""Tests of the write actions and the data they need, with synthetic data."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.errors import (
    PortalApiError,
    PortalConnectionError,
)
from custom_components.ouderportalen.clients.ouderportaal import (
    AbsenceDay,
    AbsenceReason,
    AbsenceSlot,
    BookingResult,
    DayTypeCost,
    ExtraDaySlot,
    OuderportaalClient,
)
from custom_components.ouderportalen.clients.times import from_millis

from .conftest import (
    add_api,
    add_auth,
    envelope,
    error_body,
    json_handler,
    token_handler,
)

BOOKING = "/booking/parent"
# Midnight of 2026-12-21 in a UTC+1 time zone, as epoch milliseconds.
DAY = int(datetime(2026, 12, 20, 23, tzinfo=UTC).timestamp() * 1000)
DAY_ISO = "2026-12-20T23:00:00.000Z"
START = DAY + 8 * 3_600_000
END = DAY + 17 * 3_600_000


@pytest.fixture(autouse=True)
def _login(aresponses: ResponsesMockServer) -> None:
    add_auth(aresponses, "login", token_handler())


def _absence_item(group: str = "g1", **extra: Any) -> dict[str, Any]:
    return {
        "plannedDate": DAY,
        "startTime": START,
        "endTime": END,
        "metadata": None,
        "externalId": "ext-1",
        "attendanceCode": "A",
        "attendanceSubCode": "sub",
        "toConfirmDay": None,
        "childGroup": {
            "childGroupId": group,
            "name": "Group A",
            "location": {"locationId": "l1", "name": "Location A"},
        },
        "bookingDetail": {"booking": {"status": "booking.status.approved"}},
        **extra,
    }


def _absence_day(items_by_child: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {
        "date": DAY,
        "localDateString": "2026-12-21",
        "childPlanning": [
            {
                "child": {"childId": child_id},
                "childGroupPlanning": [{"childPlanning": items}],
            }
            for child_id, items in items_by_child.items()
        ],
    }


def _extra_slot(**extra: Any) -> dict[str, Any]:
    return {
        "childGroup": {
            "childGroupId": "g1",
            "name": "Group A",
            "location": {"locationId": "l1", "name": "Location A"},
        },
        "startTime": START,
        "endTime": END,
        "metadata": "meta-1",
        "label": "Hele dag",
        "description": "Een dag",
        **extra,
    }


def _extra_day(slots: list[dict[str, Any]], child_id: str = "c1") -> dict[str, Any]:
    return {
        "date": DAY,
        "localDateString": "2026-12-21",
        "childPlanningAndAvailableSlots": [
            {
                "child": {"childId": child_id},
                "childGroupPlanningAndAvailableSlots": [
                    {
                        "dayType": "calendar.period.type.holiday_nso",
                        "availableSlotsInfo": {"bookableSlots": slots},
                    }
                ],
            }
        ],
    }


def _slot(**override: Any) -> ExtraDaySlot:
    raw = _extra_slot()
    values: dict[str, Any] = {
        "child_id": "c1",
        "day": DAY,
        "day_type": "calendar.period.type.holiday_nso",
    }
    values.update(override)
    return ExtraDaySlot(raw, values["child_id"], values["day"], values["day_type"])


def _result(**payload: Any) -> dict[str, Any]:
    return envelope({"hasValidationMessages": False, **payload})


# Absence.


async def test_absence_planning(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """The planning is requested for children and flattened to slots."""
    pending = _absence_item(toConfirmDay={"expired": False})
    expired = _absence_item(toConfirmDay={"expired": True})
    calls = add_api(
        aresponses,
        f"{BOOKING}/absent/children/c1,c2/planning/20261221/20261222",
        json_handler(
            envelope(
                [
                    _absence_day({"c1": [_absence_item(), pending], "c2": [expired]}),
                    "junk",
                ]
            )
        ),
    )

    (day,) = await client.async_get_absence_planning(
        ["c1", "c2"], date(2026, 12, 21), date(2026, 12, 22)
    )

    assert len(calls) == 1
    assert day.date == date(2026, 12, 21)
    first, second, third = day.slots
    assert [s.child_id for s in day.slots] == ["c1", "c1", "c2"]
    assert (first.planned_date, first.start_time, first.end_time) == (
        date(2026, 12, 21),
        from_millis(START),
        from_millis(END),
    )
    assert first.child_group_id == "g1"
    assert first.child_group_name == "Group A"
    assert first.location_name == "Location A"
    assert first.external_id == "ext-1"
    assert first.attendance_code == "A"
    assert first.attendance_sub_code == "sub"
    assert first.metadata is None
    assert first.booking_status == "booking.status.approved"
    assert (first.can_report, second.can_report, third.can_report) == (
        True,
        False,
        True,
    )


async def test_report_absence(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Slots are grouped per child in one request."""
    calls = add_api(
        aresponses,
        f"{BOOKING}/absent/multiple",
        json_handler(_result(partiallyProcessed=False, directlyApproved=True)),
        method="POST",
    )
    day = AbsenceDay(
        _absence_day(
            {
                "c1": [_absence_item(), _absence_item(group="g2")],
                "c2": [_absence_item()],
            }
        )
    )

    result = await client.async_report_absence(day.slots, "illness", remarks="Koorts")

    assert isinstance(result, BookingResult)
    assert result.directly_approved is True
    assert result.partially_processed is False
    assert not result.has_validation_messages
    (call,) = calls
    assert call["headers"]["Authorization"] == "Bearer jwt-1"
    slot = {
        "selectedDate": DAY,
        "startTime": START,
        "endTime": END,
        "metadata": None,
        "externalId": "ext-1",
        "attendanceSubCode": "sub",
    }
    assert call["body"] == {
        "remarks": "Koorts",
        "reasonCode": "illness",
        "childBookings": [
            {
                "childId": "c1",
                "selectedSlots": [
                    {"childGroupId": "g1", **slot},
                    {"childGroupId": "g2", **slot},
                ],
                "selectedActivities": [],
            },
            {
                "childId": "c2",
                "selectedSlots": [{"childGroupId": "g1", **slot}],
                "selectedActivities": [],
            },
        ],
    }


async def test_report_absence_without_remarks(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Without remarks, none are sent."""
    calls = add_api(
        aresponses, f"{BOOKING}/absent/multiple", json_handler(_result()), method="POST"
    )
    day = AbsenceDay(_absence_day({"c1": [_absence_item()]}))

    await client.async_report_absence(day.slots, AbsenceReason.VACATION)

    assert "remarks" not in calls[0]["body"]
    assert calls[0]["body"]["reasonCode"] == "vacation"


@pytest.mark.parametrize(
    ("slots", "reason", "match"),
    [
        ([], "illness", "no slots"),
        ([AbsenceSlot(_absence_item(), "c1")], "flu", "not a valid AbsenceReason"),
        (
            [AbsenceSlot(_absence_item(toConfirmDay={"expired": False}), "c1")],
            "illness",
            "waiting for confirmation",
        ),
        ([AbsenceSlot(_absence_item(), None)], "illness", "no child or group"),
        (
            [AbsenceSlot({**_absence_item(), "childGroup": {}}, "c1")],
            "illness",
            "no child",
        ),
    ],
)
async def test_report_absence_invalid(
    client: OuderportaalClient,
    slots: list[AbsenceSlot],
    reason: str,
    match: str,
) -> None:
    """Invalid input is refused before anything is sent."""
    with pytest.raises(ValueError, match=match):
        await client.async_report_absence(slots, reason)


async def test_report_absence_validation_refused(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Problems per child and day raise an error that carries them."""
    messages = [{"childId": "c1", "date": DAY, "validationMessages": ["too_late"]}]
    add_api(
        aresponses,
        f"{BOOKING}/absent/multiple",
        json_handler(
            _result(hasValidationMessages=True, childValidationMessages=messages)
        ),
        method="POST",
    )
    day = AbsenceDay(_absence_day({"c1": [_absence_item()]}))

    with pytest.raises(PortalApiError) as err:
        await client.async_report_absence(day.slots, "illness")

    assert err.value.details == {"validation": messages}


async def test_report_absence_result_false(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A refused envelope raises an API error with the message codes."""
    add_api(
        aresponses,
        f"{BOOKING}/absent/multiple",
        json_handler(error_body("booking.absent.not_allowed")),
        method="POST",
    )
    day = AbsenceDay(_absence_day({"c1": [_absence_item()]}))

    with pytest.raises(PortalApiError) as err:
        await client.async_report_absence(day.slots, "illness")

    assert err.value.codes == ["booking.absent.not_allowed"]


async def test_report_absence_not_retried(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A server error is not retried: the absence may have been reported."""
    calls = add_api(
        aresponses,
        f"{BOOKING}/absent/multiple",
        json_handler({}, status=500),
        repeat=2,
        method="POST",
    )
    day = AbsenceDay(_absence_day({"c1": [_absence_item()]}))

    with pytest.raises(PortalConnectionError):
        await client.async_report_absence(day.slots, "illness")

    assert len(calls) == 1


# Extra days.


async def test_extra_day_slots(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """The available slots are requested and flattened."""
    calls = add_api(
        aresponses,
        f"{BOOKING}/extra/children/c1/planning/availableslots/20261221/20261221",
        json_handler(envelope([_extra_day([_extra_slot()])])),
    )

    (day,) = await client.async_get_extra_day_slots(
        ["c1"], date(2026, 12, 21), date(2026, 12, 21)
    )

    assert len(calls) == 1
    assert day.date == date(2026, 12, 21)
    (slot,) = day.slots
    assert (slot.child_id, slot.day, slot.day_millis) == ("c1", date(2026, 12, 21), DAY)
    assert slot.day_type == "calendar.period.type.holiday_nso"
    assert (slot.start_time, slot.end_time) == (from_millis(START), from_millis(END))
    assert (slot.label, slot.description, slot.metadata) == (
        "Hele dag",
        "Een dag",
        "meta-1",
    )
    assert slot.child_group_id == "g1"
    assert slot.child_group_name == "Group A"
    assert slot.location_name == "Location A"


async def test_request_extra_days(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Slots are grouped per child and day, and sent as the web app does."""
    calls = add_api(
        aresponses,
        f"{BOOKING}/extra/process",
        json_handler(_result(directlyApproved=False)),
        method="POST",
    )
    other_day = DAY + 86_400_000
    slots = [
        _slot(),
        _slot(day_type="calendar.period.type.holiday"),
        _slot(day=other_day),
        _slot(child_id="c2"),
    ]

    result = await client.async_request_extra_days(slots, remarks="Graag")

    assert result.directly_approved is False
    slot = {
        "childGroupId": "g1",
        "selectedDate": DAY_ISO,
        "startTime": START,
        "endTime": END,
        "metadata": "meta-1",
        "customTimes": False,
    }
    booking = {
        "dayType": "calendar.period.type.holiday_nso",
        "selectedSlots": [slot],
        "productCredits": [],
        "selectedActivities": [],
        "paidRemainingOnInvoice": False,
    }
    body = calls[0]["body"]
    assert body["atomicTransaction"] is False
    assert body["onHoldUntil"] is None
    assert body["remarks"] == "Graag"
    assert [(b["childId"], b["date"]) for b in body["childBookings"]] == [
        ("c1", DAY_ISO),
        ("c1", "2026-12-21T23:00:00.000Z"),
        ("c2", DAY_ISO),
    ]
    first = body["childBookings"][0]["bookings"]
    assert first[0] == booking
    assert first[1]["dayType"] == "calendar.period.type.holiday"
    assert (
        body["childBookings"][1]["bookings"][0]["selectedSlots"][0]["selectedDate"]
        == "2026-12-21T23:00:00.000Z"
    )


async def test_request_extra_days_atomic(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """An atomic request for a day carries its hold date."""
    calls = add_api(
        aresponses, f"{BOOKING}/extra/process", json_handler(_result()), method="POST"
    )

    await client.async_request_extra_days(
        [_slot()], atomic=True, on_hold_until=from_millis(START)
    )

    assert calls[0]["body"]["atomicTransaction"] is True
    assert calls[0]["body"]["onHoldUntil"] == START
    assert "remarks" not in calls[0]["body"]


@pytest.mark.parametrize(
    ("slots", "kwargs", "match"),
    [
        ([], {}, "no slots"),
        ([_slot()], {"atomic": True}, "atomic request"),
        (
            [_slot(), _slot(day=DAY + 1)],
            {"atomic": True, "on_hold_until": from_millis(1)},
            "atomic request",
        ),
        ([_slot(child_id=None)], {}, "no child or day"),
        ([_slot(day=None)], {}, "no child or day"),
        (
            [ExtraDaySlot({"startTime": 1}, "c1", DAY, "t")],
            {},
            "no group, day or times",
        ),
    ],
)
async def test_request_extra_days_invalid(
    client: OuderportaalClient,
    slots: list[ExtraDaySlot],
    kwargs: dict[str, Any],
    match: str,
) -> None:
    """Invalid input is refused before anything is sent."""
    with pytest.raises(ValueError, match=match):
        await client.async_request_extra_days(slots, **kwargs)


async def test_request_extra_days_refused(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Validation problems raise an API error."""
    add_api(
        aresponses,
        f"{BOOKING}/extra/process",
        json_handler(_result(hasValidationMessages=True)),
        method="POST",
    )

    with pytest.raises(PortalApiError):
        await client.async_request_extra_days([_slot()])


async def test_request_extra_days_unexpected(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A response without a result object is unexpected."""
    add_api(
        aresponses,
        f"{BOOKING}/extra/process",
        json_handler(envelope([])),
        method="POST",
    )

    with pytest.raises(PortalConnectionError):
        await client.async_request_extra_days([_slot()])


async def test_validate_extra_days(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Validation returns the problems instead of raising."""
    messages = [{"childId": "c1", "date": DAY, "validationMessages": ["full"]}]
    calls = add_api(
        aresponses,
        f"{BOOKING}/extra/validate",
        json_handler(
            _result(hasValidationMessages=True, childValidationMessages=messages)
        ),
        method="POST",
    )

    result = await client.async_validate_extra_days([_slot()])

    assert result.has_validation_messages
    assert result.child_validation_messages == messages
    assert calls[0]["body"]["childBookings"][0]["childId"] == "c1"


async def test_validate_extra_days_unexpected(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A response without a result object is unexpected."""
    add_api(
        aresponses,
        f"{BOOKING}/extra/validate",
        json_handler(envelope(None)),
        method="POST",
    )

    with pytest.raises(PortalConnectionError):
        await client.async_validate_extra_days([_slot()])


async def test_extra_day_costs(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Costs are calculated per child and day."""
    cost = {
        "dayType": "calendar.period.type.holiday_nso",
        "cost": 42.5,
        "creditUnit": "hours",
        "canPayWithCredit": False,
        "canPayRemainingOnInvoice": True,
    }
    calls = add_api(
        aresponses,
        f"{BOOKING}/calculate/costs",
        json_handler(
            envelope([{"child": {"childId": "c1"}, "costsPerDayType": [cost]}, 1])
        ),
        repeat=2,
        method="POST",
    )

    costs = await client.async_get_extra_day_costs(
        [_slot(), _slot(day=DAY + 86_400_000)]
    )

    assert [call["body"][0]["childId"] for call in calls] == ["c1", "c1"]
    assert calls[0]["body"][0]["selectedSlots"][0]["selectedDate"] == DAY_ISO
    assert [c.day_millis for c in costs] == [DAY, DAY + 86_400_000]
    assert [c.day for c in costs] == [date(2026, 12, 21), date(2026, 12, 22)]
    assert costs[0].child_id == "c1"
    (day_cost,) = costs[0].costs
    assert day_cost.day_type == "calendar.period.type.holiday_nso"
    assert day_cost.cost == 42.5
    assert day_cost.credit_unit == "hours"
    assert day_cost.can_pay_with_credit is False
    assert day_cost.can_pay_remaining_on_invoice is True


def test_day_type_cost_without_number() -> None:
    """A cost that is no number reads as None."""
    assert DayTypeCost({"cost": True}).cost is None
    assert DayTypeCost({}).cost is None
    assert DayTypeCost({"cost": 3}).cost == 3.0


async def test_extra_day_expiry_options(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """The hold dates are returned as epoch milliseconds."""
    add_api(
        aresponses,
        f"{BOOKING}/extra/expiryoptions/20261221",
        json_handler(envelope([START, END, "junk", True])),
    )

    options = await client.async_get_extra_day_expiry_options(date(2026, 12, 21))

    assert options == [from_millis(START), from_millis(END)]


async def test_extra_day_expiry_options_unexpected(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A response that is no list is unexpected."""
    add_api(
        aresponses,
        f"{BOOKING}/extra/expiryoptions/20261221",
        json_handler(envelope({})),
    )

    with pytest.raises(PortalConnectionError):
        await client.async_get_extra_day_expiry_options(date(2026, 12, 21))
