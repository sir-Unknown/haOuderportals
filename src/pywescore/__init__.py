"""Async client for the unofficial WeScore parent app API."""

from __future__ import annotations

from .auth import WeScoreAuth
from .client import WeScoreClient
from .enums import PlannedLessonState
from .exceptions import (
    WeScoreApiError,
    WeScoreAuthError,
    WeScoreConnectionError,
    WeScoreError,
)
from .models import (
    Competency,
    CompetencyScore,
    LessonRegistration,
    Notification,
    Notifications,
    PlannedLesson,
    PlannedLessons,
    PlanningStatus,
    Pupil,
    PupilCourse,
    PupilCourseScores,
    PupilReference,
    Reference,
    Section,
    StaffMember,
    UnreadCounts,
    User,
)

__all__ = [
    "Competency",
    "CompetencyScore",
    "LessonRegistration",
    "Notification",
    "Notifications",
    "PlannedLesson",
    "PlannedLessonState",
    "PlannedLessons",
    "PlanningStatus",
    "Pupil",
    "PupilCourse",
    "PupilCourseScores",
    "PupilReference",
    "Reference",
    "Section",
    "StaffMember",
    "UnreadCounts",
    "User",
    "WeScoreApiError",
    "WeScoreAuth",
    "WeScoreAuthError",
    "WeScoreClient",
    "WeScoreConnectionError",
    "WeScoreError",
]
