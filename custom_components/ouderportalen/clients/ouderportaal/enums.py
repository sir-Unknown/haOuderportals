"""Values the ouderportaal API accepts or sends as codes."""

from __future__ import annotations

from enum import StrEnum


class AbsenceReason(StrEnum):
    """The reason to report a child absent with (`reasonCode`)."""

    ILLNESS = "illness"
    VACATION = "vacation"
    UNKNOWN = "unknown"
