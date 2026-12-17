"""Client for the WeScore parent app API."""

from __future__ import annotations

from typing import Any

from .auth import WeScoreAuth, _as_object
from .const import (
    DATABASE_NOTIFICATIONS,
    ME,
    ME_PUPILS,
    PLANNED_LESSONS,
    PUPIL_COURSE_SCORES,
    UNREAD_COUNTS,
)
from .models import (
    Notifications,
    PlannedLesson,
    PlannedLessons,
    Pupil,
    PupilCourseScores,
    UnreadCounts,
    User,
)


def _field(data: dict[str, Any], key: str) -> dict[str, Any]:
    """Return an object field of the query data, or raise if it is missing."""
    return _as_object(data.get(key), key)


def _page(page: int, per_page: int) -> dict[str, Any]:
    """Return the variables that select a page."""
    return {"page": page, "first": per_page}


class WeScoreClient:
    """Talk to the WeScore parent app API of a swim school.

    Child IDs for `pupil_ids` and course scores are `Pupil.id`.
    """

    def __init__(self, auth: WeScoreAuth) -> None:
        """Initialize the client."""
        self.auth = auth

    async def async_get_me(self) -> User:
        """Return the signed-in user."""
        data = await self.auth.request(ME)
        return User(_field(data, "me"))

    async def async_get_pupils(self) -> list[Pupil]:
        """Return the children of the user, with their courses and progress."""
        data = await self.auth.request(ME_PUPILS)
        pupils = data.get("pupils")
        if not isinstance(pupils, list):
            return []
        return [Pupil(item) for item in pupils if isinstance(item, dict)]

    async def async_get_planned_lessons(
        self,
        *,
        page: int = 1,
        per_page: int = 10,
        pupil_ids: list[str] | None = None,
        weeks: int | None = None,
        confirmed: bool | None = None,
        include_staff: bool = False,
    ) -> PlannedLessons:
        """Return a page of the upcoming lessons of the children.

        `pupil_ids` limits the lessons to some children, `weeks` to a number
        of weeks ahead and `confirmed=True` to confirmed registrations.
        `include_staff` adds the instructors.
        """
        variables: dict[str, Any] = {
            **_page(page, per_page),
            "showStaff": include_staff,
        }
        if pupil_ids is not None:
            variables["pupils"] = pupil_ids
        if weeks is not None:
            variables["weeks"] = weeks
        if confirmed is not None:
            variables["confirmed"] = confirmed
        data = await self.auth.request(PLANNED_LESSONS, variables)
        return PlannedLessons(_field(data, "plannedLessons"))

    async def async_get_next_lesson(
        self, *, weeks: int | None = None
    ) -> PlannedLesson | None:
        """Return the next lesson with a confirmed registration, if any.

        This is the lesson the web app announces at the top of the page.
        """
        lessons = await self.async_get_planned_lessons(
            per_page=1, weeks=weeks, confirmed=True
        )
        return next(iter(lessons.data), None)

    async def async_get_pupil_course_scores(
        self, pupil_id: str, course_id: str
    ) -> PupilCourseScores:
        """Return the scores of a child in a course.

        Take the course of `Pupil.active_course` for the current course.
        """
        data = await self.auth.request(
            PUPIL_COURSE_SCORES, {"pupil_id": pupil_id, "course_id": course_id}
        )
        return PupilCourseScores(_field(data, "scores"))

    async def async_get_unread_counts(self) -> UnreadCounts:
        """Return the numbers of unread notifications and pupil notes."""
        return UnreadCounts(await self.auth.request(UNREAD_COUNTS))

    async def async_get_notifications(
        self,
        *,
        page: int = 1,
        per_page: int = 10,
        pupil_ids: list[str] | None = None,
    ) -> Notifications:
        """Return a page of the messages of the swim school, newest first."""
        variables = _page(page, per_page)
        if pupil_ids is not None:
            variables["pupil_ids"] = pupil_ids
        data = await self.auth.request(DATABASE_NOTIFICATIONS, variables)
        return Notifications(_field(data, "databaseNotifications"))
