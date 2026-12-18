"""Read the times of the portals as `datetime`, `date` and `time`.

Every client returns moments as time-zone aware `datetime`s and days as
`date`s; the text or number the portal sent stays in `raw_data`. Times
without a time zone are the local time of the portals, all Dutch:
`TIME_ZONE`. A value that does not parse reads as `None`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

TIME_ZONE = ZoneInfo("Europe/Amsterdam")


def parse_datetime(value: Any) -> datetime | None:
    """Return an ISO 8601 text as an aware datetime.

    Accepts `2026-12-19T09:00:00Z`, `2026-12-16T12:00:00.000+01:00` and
    `2026-12-19 09:00:00`; a time without a time zone is local time.
    """
    if not isinstance(value, str) or not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=TIME_ZONE)


def parse_date(value: Any) -> date | None:
    """Return a day like `2026-12-19`; of a moment, its local day."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        moment = parse_datetime(value)
    return moment.astimezone(TIME_ZONE).date() if moment is not None else None


def parse_time(value: Any) -> time | None:
    """Return a time of day like `08:30`; `24:00`, the end of a day, is `time.max`."""
    if not isinstance(value, str) or not value:
        return None
    if value.startswith("24:00"):
        return time.max
    try:
        return time.fromisoformat(value)
    except ValueError:
        return None


def from_millis(value: Any) -> datetime | None:
    """Return epoch milliseconds as an aware datetime."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except OverflowError, OSError, ValueError:
        return None


def date_from_millis(value: Any) -> date | None:
    """Return the local day of epoch milliseconds, like a midnight a portal sends."""
    moment = from_millis(value)
    return moment.astimezone(TIME_ZONE).date() if moment is not None else None
