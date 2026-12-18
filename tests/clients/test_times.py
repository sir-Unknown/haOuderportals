"""Tests of reading the times of the portals."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Any

import pytest

from custom_components.ouderportalen.clients.times import (
    TIME_ZONE,
    date_from_millis,
    from_millis,
    parse_date,
    parse_datetime,
    parse_time,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-19T09:00:00Z", datetime(2026, 12, 19, 9, tzinfo=UTC)),
        (
            "2026-12-16T12:00:00.000+01:00",
            datetime(2026, 12, 16, 12, tzinfo=timezone(timedelta(hours=1))),
        ),
        # Without a time zone: the local time of the portals, also in summer.
        ("2026-07-01 09:00:00", datetime(2026, 7, 1, 9, tzinfo=TIME_ZONE)),
        ("tomorrow", None),
        ("", None),
        (None, None),
        (5, None),
    ],
)
def test_parse_datetime(value: Any, expected: datetime | None) -> None:
    """ISO 8601 texts parse; naive ones are local time."""
    assert parse_datetime(value) == expected


def test_naive_time_is_local() -> None:
    """A naive summer time is two hours ahead of UTC."""
    moment = parse_datetime("2026-07-01 09:00:00")

    assert moment is not None
    assert moment.astimezone(UTC) == datetime(2026, 7, 1, 7, tzinfo=UTC)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-19", date(2026, 12, 19)),
        # Of a moment, its local day: 23:30 UTC is the next day in winter.
        ("2026-12-19T23:30:00Z", date(2026, 12, 20)),
        ("someday", None),
        (None, None),
    ],
)
def test_parse_date(value: Any, expected: date | None) -> None:
    """Days parse, and moments give their local day."""
    assert parse_date(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("08:30", time(8, 30)),
        ("00:00", time(0, 0)),
        ("24:00", time.max),
        ("noon", None),
        (None, None),
    ],
)
def test_parse_time(value: Any, expected: time | None) -> None:
    """Times of day parse; 24:00, the end of a day, is the last moment of it."""
    assert parse_time(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1_765_000_000_000, datetime(2025, 12, 6, 5, 46, 40, tzinfo=UTC)),
        (0, datetime(1970, 1, 1, tzinfo=UTC)),
        (True, None),
        ("1765000000000", None),
        (10**20, None),
        (None, None),
    ],
)
def test_from_millis(value: Any, expected: datetime | None) -> None:
    """Epoch milliseconds parse; other values and overflows read as None."""
    assert from_millis(value) == expected


def test_date_from_millis() -> None:
    """A local midnight a portal sends reads as that day, not the day before."""
    midnight = datetime(2026, 12, 21, tzinfo=TIME_ZONE)

    assert date_from_millis(round(midnight.timestamp() * 1000)) == date(2026, 12, 21)
    assert date_from_millis(None) is None
