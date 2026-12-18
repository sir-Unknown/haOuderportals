"""Meaning of the codes in the WeScore API.

The values come from the WeScore parent web app. Models return the plain
values, so a code that is not listed here still reads; compare them with
these enums, like `lesson.state == PlannedLessonState.CANCELLED`.
"""

from __future__ import annotations

from enum import IntEnum


class PlannedLessonState(IntEnum):
    """The state of a planned lesson (`PlannedLesson.state`)."""

    CANCELLED = 0
    PLANNED = 1
