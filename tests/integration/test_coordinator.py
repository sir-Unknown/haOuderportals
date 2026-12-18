"""Tests of when the coordinator reads a portal."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.ouderportals.coordinator import poll_interval

ZONE = ZoneInfo("Europe/Amsterdam")


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        # Day: every 15 minutes, up to the evening.
        (time(10, 0), timedelta(minutes=15)),
        (time(17, 50), timedelta(minutes=10)),
        # Evening: every hour, up to the night.
        (time(18, 0), timedelta(hours=1)),
        (time(21, 30), timedelta(minutes=30)),
        # Night: every 2 hours, over midnight, up to the day.
        (time(22, 0), timedelta(hours=2)),
        (time(23, 30), timedelta(hours=2)),
        (time(5, 0), timedelta(hours=1)),
        # Just before a start hour counts as after it: no second update.
        (time(5, 59, 59), timedelta(minutes=15)),
        (time(17, 59, 30), timedelta(hours=1)),
    ],
)
def test_poll_interval(moment: time, expected: timedelta) -> None:
    """The interval follows the part of the day, up to the next part."""
    now = datetime.combine(date(2026, 12, 21), moment, ZONE)
    assert poll_interval(now) == expected
