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
    ExpiringCredits,
    LessonCredits,
    LessonCreditType,
    LessonReassignInfo,
    LessonRegistration,
    LessonSlot,
    MessageSubject,
    ParentAppConfig,
    PlannedLesson,
    PlannedLessons,
    PlanningStatus,
    Pupil,
    PupilCourse,
    PupilCourseScores,
    PupilReference,
    PupilSubscription,
    Reference,
    RescheduleProvider,
    Section,
    StaffMember,
    Subscription,
    User,
)

__all__ = [
    "Competency",
    "CompetencyScore",
    "ExpiringCredits",
    "LessonCreditType",
    "LessonCredits",
    "LessonReassignInfo",
    "LessonRegistration",
    "LessonSlot",
    "MessageSubject",
    "ParentAppConfig",
    "PlannedLesson",
    "PlannedLessonState",
    "PlannedLessons",
    "PlanningStatus",
    "Pupil",
    "PupilCourse",
    "PupilCourseScores",
    "PupilReference",
    "PupilSubscription",
    "Reference",
    "RescheduleProvider",
    "Section",
    "StaffMember",
    "Subscription",
    "User",
    "WeScoreApiError",
    "WeScoreAuth",
    "WeScoreAuthError",
    "WeScoreClient",
    "WeScoreConnectionError",
    "WeScoreError",
]
