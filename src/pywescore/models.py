"""Data models of the WeScore API.

Each model wraps the JSON object of the API in `raw_data` and exposes its
fields as typed properties, with the API's field names in snake case. A field
that is missing or has an unexpected type reads as `None` (or an empty list).
IDs are strings, as GraphQL sends them. Dates and timestamps are returned as
sent by the API.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .enums import PlannedLessonState

# The permission the web app requires for the notifications and unread counts.
_CUSTOMER_PERMISSION = "access-customer"


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _strs(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _id(data: dict[str, Any], key: str) -> str | None:
    """Return an ID; GraphQL sends them as strings, but accept numbers."""
    value = data.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value)
    return value if isinstance(value, str) and value else None


def _int(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _path(data: dict[str, Any], *keys: str) -> dict[str, Any] | None:
    """Return the object at a path of keys, if every step is an object."""
    current: dict[str, Any] | None = data
    for key in keys:
        if current is None:
            return None
        current = _object(current, key)
    return current


@dataclass(frozen=True, slots=True)
class _Paginator:
    """A page of a paginated list (`{data, paginatorInfo}`)."""

    raw_data: dict[str, Any]

    @property
    def current_page(self) -> int | None:
        """Return the number of this page, starting at 1."""
        info = _object(self.raw_data, "paginatorInfo")
        return _int(info, "currentPage") if info is not None else None

    @property
    def last_page(self) -> int | None:
        """Return the number of the last page."""
        info = _object(self.raw_data, "paginatorInfo")
        return _int(info, "lastPage") if info is not None else None

    @property
    def total(self) -> int | None:
        """Return the total number of items, across all pages."""
        info = _object(self.raw_data, "paginatorInfo")
        return _int(info, "total") if info is not None else None


@dataclass(frozen=True, slots=True)
class Reference:
    """A named item, like a course, lesson type or location."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _id(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name."""
        return _str(self.raw_data, "name")


def _reference(data: dict[str, Any], key: str) -> Reference | None:
    value = _object(data, key)
    return Reference(value) if value is not None else None


@dataclass(frozen=True, slots=True)
class User:
    """The signed-in user (`me`)."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the user."""
        return _id(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the user."""
        return _str(self.raw_data, "name")

    @property
    def email(self) -> str | None:
        """Return the email address."""
        return _str(self.raw_data, "email")

    @property
    def language(self) -> str | None:
        """Return the language of the user, like `nl`."""
        return _str(self.raw_data, "language")

    @property
    def permissions(self) -> list[str]:
        """Return the permissions, like `access-guardian`."""
        return _strs(self.raw_data, "permissions")

    @property
    def has_customer_access(self) -> bool:
        """Return whether the user may see the data of the paying customer.

        The web app requires the `access-customer` permission for the
        notifications and unread counts; a guardian added by the customer
        may lack it.
        """
        return _CUSTOMER_PERMISSION in self.permissions


@dataclass(frozen=True, slots=True)
class PupilCourse:
    """A course (swimming level, like a diploma) of a child."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the course of the child."""
        return _id(self.raw_data, "id")

    @property
    def state(self) -> int | None:
        """Return the state code of the course; the meanings are not known."""
        return _int(self.raw_data, "state")

    @property
    def progress(self) -> int | None:
        """Return the progress in the course, in percent."""
        return _int(self.raw_data, "progress")

    @property
    def completed_at(self) -> str | None:
        """Return when the child completed the course, if it did."""
        return _str(self.raw_data, "completed_at")

    @property
    def course(self) -> Reference | None:
        """Return the course."""
        return _reference(self.raw_data, "course")


@dataclass(frozen=True, slots=True)
class PlanningStatus:
    """The lesson statistics of a child in the current course."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the planning status."""
        return _id(self.raw_data, "id")

    @property
    def course_id(self) -> str | None:
        """Return the ID of the current course."""
        return _id(self.raw_data, "course_id")

    @property
    def progress(self) -> int | None:
        """Return the progress in the current course, in percent."""
        return _int(self.raw_data, "progress")

    @property
    def nr_lessons_attended(self) -> int | None:
        """Return the number of lessons attended."""
        return _int(self.raw_data, "nr_lessons_attended")

    @property
    def nr_lessons_cancelled(self) -> int | None:
        """Return the number of lessons cancelled."""
        return _int(self.raw_data, "nr_lessons_cancelled")

    @property
    def nr_lessons_rescheduled(self) -> int | None:
        """Return the number of lessons rescheduled."""
        return _int(self.raw_data, "nr_lessons_rescheduled")

    @property
    def nr_lessons_no_show(self) -> int | None:
        """Return the number of lessons missed without notice."""
        return _int(self.raw_data, "nr_lessons_no_show")


@dataclass(frozen=True, slots=True)
class Pupil:
    """A child of the user (`mePupils`)."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the child, for `pupil_ids` and course scores."""
        return _id(self.raw_data, "id")

    @property
    def uuid(self) -> str | None:
        """Return the UUID of the child, for the pupil notes."""
        return _str(self.raw_data, "uuid")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "first_name")

    @property
    def last_name(self) -> str | None:
        """Return the last name."""
        return _str(self.raw_data, "last_name")

    @property
    def full_name(self) -> str | None:
        """Return the full name."""
        return _str(self.raw_data, "full_name")

    @property
    def status(self) -> str | None:
        """Return the status of the child, like `active`."""
        return _str(self.raw_data, "status")

    @property
    def pupil_courses(self) -> list[PupilCourse]:
        """Return the courses of the child, completed ones included."""
        return [PupilCourse(item) for item in _objects(self.raw_data, "pupilCourses")]

    @property
    def planning_status(self) -> PlanningStatus | None:
        """Return the lesson statistics in the current course."""
        status = _object(self.raw_data, "planningStatus")
        return PlanningStatus(status) if status is not None else None

    @property
    def active_course(self) -> PupilCourse | None:
        """Return the current course: the one of the planning status."""
        status = self.planning_status
        if status is None or status.course_id is None:
            return None
        return next(
            (
                course
                for course in self.pupil_courses
                if course.course is not None and course.course.id == status.course_id
            ),
            None,
        )


@dataclass(frozen=True, slots=True)
class PupilReference:
    """A child, as part of a lesson, payment or guardian."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the child."""
        return _id(self.raw_data, "id")

    @property
    def uuid(self) -> str | None:
        """Return the UUID of the child, if sent."""
        return _str(self.raw_data, "uuid")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "first_name")


@dataclass(frozen=True, slots=True)
class Section:
    """The place of a lesson: a section of a (sub)location."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the section."""
        return _id(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the section."""
        return _str(self.raw_data, "name")

    @property
    def location(self) -> Reference | None:
        """Return the location, like a swimming pool."""
        return _reference(self.raw_data, "location")


@dataclass(frozen=True, slots=True)
class LessonRegistration:
    """The registration of a child for a planned lesson."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the registration."""
        return _id(self.raw_data, "id")

    @property
    def state(self) -> int | None:
        """Return the state code; negative codes are cancellations."""
        return _int(self.raw_data, "state")

    @property
    def is_cancelled(self) -> bool:
        """Return whether the child is signed off for the lesson."""
        state = self.state
        return state is not None and state < 0

    @property
    def is_rescheduled(self) -> bool | None:
        """Return whether the lesson is a rescheduled (catch-up) lesson."""
        return _bool(self.raw_data, "is_rescheduled")

    @property
    def cancellation_date(self) -> str | None:
        """Return when the child was signed off, if it was."""
        cancellation = _object(self.raw_data, "cancellation")
        return _str(cancellation, "date") if cancellation is not None else None

    @property
    def cancellation_reason(self) -> str | None:
        """Return why the child was signed off, if given."""
        cancellation = _object(self.raw_data, "cancellation")
        return _str(cancellation, "reason") if cancellation is not None else None

    @property
    def pupil(self) -> PupilReference | None:
        """Return the child."""
        pupil = _object(self.raw_data, "pupil")
        return PupilReference(pupil) if pupil is not None else None


@dataclass(frozen=True, slots=True)
class StaffMember:
    """An instructor of a lesson."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the instructor."""
        return _id(self.raw_data, "id")

    @property
    def public_display_name(self) -> str | None:
        """Return the name the swim school shows to parents."""
        return _str(self.raw_data, "public_display_name")


@dataclass(frozen=True, slots=True)
class PlannedLesson:
    """A planned swimming lesson with registered children."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the lesson."""
        return _id(self.raw_data, "id")

    @property
    def state(self) -> int | None:
        """Return the state, a `PlannedLessonState`."""
        return _int(self.raw_data, "state")

    @property
    def is_cancelled(self) -> bool:
        """Return whether the swim school cancelled the lesson."""
        return self.state == PlannedLessonState.CANCELLED

    @property
    def starts_at(self) -> str | None:
        """Return the start, like `2026-12-19 09:00:00` in local time."""
        return _str(self.raw_data, "starts_at")

    @property
    def ends_at(self) -> str | None:
        """Return the end, like `2026-12-19 09:45:00` in local time."""
        return _str(self.raw_data, "ends_at")

    @property
    def cancellation_reason(self) -> str | None:
        """Return why the swim school cancelled the lesson, if given."""
        return _str(self.raw_data, "cancellation_reason")

    @property
    def lesson_type(self) -> Reference | None:
        """Return the type of the lesson, like a diploma lesson."""
        return _reference(self.raw_data, "lesson_type")

    @property
    def section(self) -> Section | None:
        """Return the place of the lesson."""
        section = _object(self.raw_data, "section")
        return Section(section) if section is not None else None

    @property
    def registered_pupils(self) -> list[LessonRegistration]:
        """Return the registrations of the children of the user."""
        return [
            LessonRegistration(item)
            for item in _objects(self.raw_data, "registered_pupils")
        ]

    @property
    def staff_members(self) -> list[StaffMember]:
        """Return the instructors, if requested with `include_staff`."""
        return [
            StaffMember(staff)
            for item in _objects(self.raw_data, "staffMembers")
            if (staff := _object(item, "staffMember")) is not None
        ]


@dataclass(frozen=True, slots=True)
class PlannedLessons(_Paginator):
    """A page of planned lessons (`plannedLessons`)."""

    @property
    def data(self) -> list[PlannedLesson]:
        """Return the lessons."""
        return [PlannedLesson(item) for item in _objects(self.raw_data, "data")]


@dataclass(frozen=True, slots=True)
class UnreadCounts:
    """The numbers of unread notifications and pupil notes."""

    raw_data: dict[str, Any]

    @property
    def unread_database_notifications_count(self) -> int | None:
        """Return the number of unread notifications."""
        return _int(self.raw_data, "unreadDatabaseNotificationsCount")

    @property
    def unread_pupil_notes_count(self) -> int | None:
        """Return the number of unread notes about the children."""
        return _int(self.raw_data, "unreadPupilNotesCount")


@dataclass(frozen=True, slots=True)
class Notification:
    """A message of the swim school to the user (`databaseNotifications`)."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the notification."""
        return _id(self.raw_data, "id")

    @property
    def read_at(self) -> str | None:
        """Return when the notification was read, if it was."""
        return _str(self.raw_data, "read_at")

    @property
    def created_at(self) -> str | None:
        """Return when the notification was sent."""
        return _str(self.raw_data, "created_at")

    @property
    def subject(self) -> str | None:
        """Return the subject."""
        data = _object(self.raw_data, "data")
        return _str(data, "subject") if data is not None else None

    @property
    def message(self) -> str | None:
        """Return the message, as HTML."""
        data = _object(self.raw_data, "data")
        return _str(data, "message") if data is not None else None

    @property
    def sender_name(self) -> str | None:
        """Return the name of the sender."""
        sender = _path(self.raw_data, "data", "sender")
        return _str(sender, "name") if sender is not None else None

    @property
    def pupil_full_name(self) -> str | None:
        """Return the name of the child the notification is about, if any."""
        pupil = _path(self.raw_data, "data", "params", "pupil")
        return _str(pupil, "full_name") if pupil is not None else None


@dataclass(frozen=True, slots=True)
class Notifications(_Paginator):
    """A page of notifications (`databaseNotifications`)."""

    @property
    def data(self) -> list[Notification]:
        """Return the notifications, newest first."""
        return [Notification(item) for item in _objects(self.raw_data, "data")]


@dataclass(frozen=True, slots=True)
class Competency:
    """A skill of a course that the instructors score."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the competency."""
        return _id(self.raw_data, "id")

    @property
    def uuid(self) -> str | None:
        """Return the UUID of the competency, used by the scores."""
        return _str(self.raw_data, "uuid")

    @property
    def name(self) -> str | None:
        """Return the name of the competency."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class CompetencyScore:
    """The latest score of a child for a competency."""

    raw_data: dict[str, Any]

    @property
    def competency_uuid(self) -> str | None:
        """Return the UUID of the competency."""
        return _str(self.raw_data, "competency_uuid")

    @property
    def score(self) -> int | None:
        """Return the score, 0 to 3; see `ScoreIconConfig.icons`."""
        return _int(self.raw_data, "score")

    @property
    def previous(self) -> int | None:
        """Return the score before, if any."""
        return _int(self.raw_data, "previous")


@dataclass(frozen=True, slots=True)
class PupilCourseScores:
    """The scores of a child in a course (`pupilCourseScores`)."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> str | None:
        """Return the ID of the scores."""
        return _id(self.raw_data, "id")

    @property
    def pupil_id(self) -> str | None:
        """Return the ID of the child."""
        return _id(self.raw_data, "pupil_id")

    @property
    def competencies(self) -> list[Competency]:
        """Return the competencies of the course."""
        return [Competency(item) for item in _objects(self.raw_data, "competencies")]

    @property
    def current(self) -> list[CompetencyScore]:
        """Return the latest score per competency."""
        return [CompetencyScore(item) for item in _objects(self.raw_data, "current")]

    @property
    def progress(self) -> int | None:
        """Return the progress in the course, in percent."""
        stats = _object(self.raw_data, "stats")
        return _int(stats, "progress") if stats is not None else None

    @property
    def lesson_dates(self) -> list[str]:
        """Return the dates of the scored lessons."""
        stats = _object(self.raw_data, "stats")
        return _strs(stats, "lesson_dates") if stats is not None else []
