"""Data models of the WeScore API.

Each model wraps the JSON object of the API in `raw_data` and exposes its
fields as typed properties, with the API's field names in snake case. `raw_data`
keeps only the fields a model reads (see `ApiModel.from_api`). A field that is
missing or has an unexpected type reads as `None` (or an empty list).
IDs are strings, as GraphQL sends them. Times are aware `datetime`s and days
`date`s; WeScore sends local times, like `2026-12-19 09:00:00`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, ClassVar

from ..model import ApiModel, Fields
from ..times import TIME_ZONE, parse_date, parse_datetime
from .enums import PlannedLessonState

# The permission the web app requires to reschedule lessons.
_CUSTOMER_PERMISSION = "access-customer"

# A provider of credits needs at least this many to reschedule a lesson.
_MIN_RESCHEDULE_CREDITS = 1

# The defaults of the web app for rules missing from the parent app config.
_DEFAULT_MINUTES_BEFORE_CANCEL = 30
_DEFAULT_CANCEL_DAYS_AHEAD = 30
_DEFAULT_MINUTES_BEFORE_REASSIGN = 0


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


def _float(data: dict[str, Any], key: str) -> float | None:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _aware(moment: datetime) -> datetime:
    """Return a moment with a time zone; a naive one is local time."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=TIME_ZONE)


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
class _Paginator(ApiModel):
    """A page of a paginated list (`{data, paginatorInfo}`)."""

    FIELDS: ClassVar[Fields] = {
        "paginatorInfo": {"currentPage": None, "lastPage": None, "total": None}
    }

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
class Reference(ApiModel):
    """A named item, like a course, lesson type or location."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None}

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
class User(ApiModel):
    """The signed-in user (`me`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "name": None,
        "email": None,
        "language": None,
        "permissions": None,
    }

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

        The web app requires the `access-customer` permission to reschedule
        lessons; a guardian added by the customer may lack it.
        """
        return _CUSTOMER_PERMISSION in self.permissions


@dataclass(frozen=True, slots=True)
class PupilCourse(ApiModel):
    """A course (swimming level, like a diploma) of a child."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "state": None,
        "progress": None,
        "completed_at": None,
        "course": Reference,
    }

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
    def completed_at(self) -> datetime | None:
        """Return when the child completed the course, if it did."""
        return parse_datetime(self.raw_data.get("completed_at"))

    @property
    def course(self) -> Reference | None:
        """Return the course."""
        return _reference(self.raw_data, "course")


@dataclass(frozen=True, slots=True)
class PlanningStatus(ApiModel):
    """The lesson statistics of a child in the current course."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "course_id": None,
        "progress": None,
        "nr_lessons_attended": None,
        "nr_lessons_cancelled": None,
        "nr_lessons_rescheduled": None,
        "nr_lessons_no_show": None,
    }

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
class Subscription(ApiModel):
    """A kind of subscription of the swim school."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None, "allows_rescheduling": None}

    @property
    def id(self) -> str | None:
        """Return the ID of the subscription."""
        return _id(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the subscription."""
        return _str(self.raw_data, "name")

    @property
    def allows_rescheduling(self) -> bool | None:
        """Return whether missed lessons can be rescheduled."""
        return _bool(self.raw_data, "allows_rescheduling")


@dataclass(frozen=True, slots=True)
class PupilSubscription(ApiModel):
    """A subscription of a child, with its reschedule credit."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "valid_from": None,
        "valid_till": None,
        "reschedule_credit": None,
        "subscription": Subscription,
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the subscription of the child."""
        return _id(self.raw_data, "id")

    @property
    def valid_from(self) -> date | None:
        """Return the first day of the subscription."""
        return parse_date(self.raw_data.get("valid_from"))

    @property
    def valid_till(self) -> date | None:
        """Return the last day of the subscription, if it ends."""
        return parse_date(self.raw_data.get("valid_till"))

    @property
    def reschedule_credit(self) -> float | None:
        """Return the credit for rescheduled lessons; it can be a fraction."""
        return _float(self.raw_data, "reschedule_credit")

    @property
    def subscription(self) -> Subscription | None:
        """Return the subscription."""
        subscription = _object(self.raw_data, "subscription")
        return Subscription(subscription) if subscription is not None else None

    @property
    def provider_selector(self) -> str | None:
        """Return the `provider_selector` for the available lesson slots."""
        return f"pupil_subscription:{self.id}" if self.id is not None else None

    @property
    def can_reschedule(self) -> bool:
        """Return whether the credit is enough to reschedule a lesson."""
        credit = self.reschedule_credit
        return credit is not None and credit >= _MIN_RESCHEDULE_CREDITS


def _offers_rescheduling(pupil_subscription: PupilSubscription) -> bool:
    """Return whether the web app offers a subscription to reschedule with."""
    subscription = pupil_subscription.subscription
    return pupil_subscription.can_reschedule or (
        subscription is not None and subscription.allows_rescheduling is True
    )


@dataclass(frozen=True, slots=True)
class LessonCreditType(ApiModel):
    """A kind of lesson credits, like a swim card."""

    FIELDS: ClassVar[Fields] = {"id": None, "credits_name": None, "description": None}

    @property
    def id(self) -> str | None:
        """Return the ID of the kind of credits."""
        return _id(self.raw_data, "id")

    @property
    def credits_name(self) -> str | None:
        """Return the name of the credits, as the web app shows it."""
        return _str(self.raw_data, "credits_name")

    @property
    def description(self) -> str | None:
        """Return the description, if any."""
        return _str(self.raw_data, "description")


@dataclass(frozen=True, slots=True)
class ExpiringCredits(ApiModel):
    """A number of lesson credits that expire on a date."""

    FIELDS: ClassVar[Fields] = {"date": None, "nr_expiring": None}

    @property
    def date(self) -> date | None:
        """Return the date the credits expire, like `2027-03-01`."""
        return parse_date(self.raw_data.get("date"))

    @property
    def nr_expiring(self) -> int | None:
        """Return the number of credits that expire on the date."""
        return _int(self.raw_data, "nr_expiring")


@dataclass(frozen=True, slots=True)
class LessonCredits(ApiModel):
    """The lesson credits of a child of one kind, like a swim card."""

    FIELDS: ClassVar[Fields] = {
        "lessonCreditType": LessonCreditType,
        "available_credits": None,
        "firstExpireDate": None,
        "expiring_per_date": ExpiringCredits,
    }

    @property
    def lesson_credit_type(self) -> LessonCreditType | None:
        """Return the kind of credits."""
        credit_type = _object(self.raw_data, "lessonCreditType")
        return LessonCreditType(credit_type) if credit_type is not None else None

    @property
    def available_credits(self) -> int | None:
        """Return the number of credits the child can use."""
        return _int(self.raw_data, "available_credits")

    @property
    def first_expire_date(self) -> date | None:
        """Return when the first of the credits expires, if they expire."""
        return parse_date(self.raw_data.get("firstExpireDate"))

    @property
    def expiring_per_date(self) -> list[ExpiringCredits]:
        """Return the numbers of credits that expire, per date."""
        return [
            ExpiringCredits(item)
            for item in _objects(self.raw_data, "expiring_per_date")
        ]

    @property
    def provider_selector(self) -> str | None:
        """Return the `provider_selector` for the available lesson slots."""
        credit_type = self.lesson_credit_type
        if credit_type is None or credit_type.id is None:
            return None
        return f"lesson_credit_type:{credit_type.id}"

    @property
    def can_reschedule(self) -> bool:
        """Return whether a credit is left to reschedule a lesson."""
        available = self.available_credits
        return available is not None and available >= _MIN_RESCHEDULE_CREDITS


type RescheduleProvider = PupilSubscription | LessonCredits


@dataclass(frozen=True, slots=True)
class Pupil(ApiModel):
    """A child of the user (`mePupils`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "uuid": None,
        "first_name": None,
        "last_name": None,
        "full_name": None,
        "status": None,
        "pupilCourses": PupilCourse,
        "planningStatus": PlanningStatus,
        "validSubscriptions": PupilSubscription,
        "lessonCreditsInfo": {
            "lessonCreditsForType": {
                **LessonCredits.FIELDS,
                "lessonCreditType": {**LessonCreditType.FIELDS, "deleted_at": None},
            }
        },
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the child, for `pupil_ids` and course scores."""
        return _id(self.raw_data, "id")

    @property
    def uuid(self) -> str | None:
        """Return the UUID of the child, for the available lesson slots."""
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

    @property
    def subscriptions(self) -> list[PupilSubscription]:
        """Return the current and future subscriptions of the child."""
        return [
            PupilSubscription(item)
            for item in _objects(self.raw_data, "validSubscriptions")
        ]

    @property
    def lesson_credits(self) -> list[LessonCredits]:
        """Return the lesson credits per kind; deleted kinds are left out."""
        info = _object(self.raw_data, "lessonCreditsInfo")
        if info is None:
            return []
        return [
            LessonCredits(item)
            for item in _objects(info, "lessonCreditsForType")
            if (credit_type := _object(item, "lessonCreditType")) is None
            or credit_type.get("deleted_at") is None
        ]

    @property
    def reschedule_providers(self) -> list[RescheduleProvider]:
        """Return what the web app offers to reschedule lessons with.

        These are the subscriptions that allow rescheduling or have credit,
        then the lesson credits. Providers whose `can_reschedule` is false
        are shown, but disabled. Pass the `provider_selector` of one to the
        available lesson slots.
        """
        return [
            *filter(_offers_rescheduling, self.subscriptions),
            *self.lesson_credits,
        ]


@dataclass(frozen=True, slots=True)
class PupilReference(ApiModel):
    """A child, as part of a lesson, payment or guardian."""

    FIELDS: ClassVar[Fields] = {"id": None, "uuid": None, "first_name": None}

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
class Section(ApiModel):
    """The place of a lesson: a section of a (sub)location."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None, "location": Reference}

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
class LessonRegistration(ApiModel):
    """The registration of a child for a planned lesson."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "state": None,
        "is_rescheduled": None,
        "pupil": PupilReference,
        "cancellation": {"date": None, "reason": None},
    }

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
    def cancellation_date(self) -> datetime | None:
        """Return when the child was signed off, if it was."""
        cancellation = _object(self.raw_data, "cancellation")
        return parse_datetime(
            _str(cancellation, "date") if cancellation is not None else None
        )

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
class StaffMember(ApiModel):
    """An instructor of a lesson."""

    FIELDS: ClassVar[Fields] = {"id": None, "public_display_name": None}

    @property
    def id(self) -> str | None:
        """Return the ID of the instructor."""
        return _id(self.raw_data, "id")

    @property
    def public_display_name(self) -> str | None:
        """Return the name the swim school shows to parents."""
        return _str(self.raw_data, "public_display_name")


@dataclass(frozen=True, slots=True)
class PlannedLesson(ApiModel):
    """A planned swimming lesson with registered children."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "state": None,
        "starts_at": None,
        "ends_at": None,
        "cancellation_reason": None,
        "lesson_type": {**Reference.FIELDS, "block_parent_cancellation": None},
        "section": Section,
        "registered_pupils": LessonRegistration,
        "staffMembers": {"staffMember": StaffMember},
    }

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
    def starts_at(self) -> datetime | None:
        """Return the start."""
        return parse_datetime(self.raw_data.get("starts_at"))

    @property
    def ends_at(self) -> datetime | None:
        """Return the end."""
        return parse_datetime(self.raw_data.get("ends_at"))

    @property
    def cancellation_reason(self) -> str | None:
        """Return why the swim school cancelled the lesson, if given."""
        return _str(self.raw_data, "cancellation_reason")

    @property
    def lesson_type(self) -> Reference | None:
        """Return the type of the lesson, like a diploma lesson."""
        return _reference(self.raw_data, "lesson_type")

    @property
    def blocks_parent_cancellation(self) -> bool | None:
        """Return whether the type of lesson forbids parents to sign off."""
        lesson_type = _object(self.raw_data, "lesson_type")
        if lesson_type is None:
            return None
        return _bool(lesson_type, "block_parent_cancellation")

    def can_report_absence(self, config: ParentAppConfig, now: datetime) -> bool:
        """Return whether the web app offers to sign children off for it.

        Like the web app: the lesson is planned, its type allows parents to
        sign off, and `now` is within `cancel_days_ahead` days and more than
        `allowed_minutes_before_cancel` minutes before the start; a naive
        `now` is local time. It applies to the registrations that are not
        `is_cancelled`; the user needs `User.has_customer_access`.
        """
        if not self._allows_parent_changes():
            return False
        starts, now = self.starts_at, _aware(now)
        return (
            starts is not None
            and starts - timedelta(days=config.cancel_days_ahead) < now
            and starts - timedelta(minutes=config.allowed_minutes_before_cancel) > now
        )

    def can_reassign(self, config: ParentAppConfig, now: datetime) -> bool:
        """Return whether the web app offers to sign children up again.

        Like the web app: the lesson is planned, its type allows parents to
        sign off, and `now` is more than `allowed_minutes_before_reassign`
        minutes before the start; a naive `now` is local time. It applies to
        the registrations that are `is_cancelled`; the user needs
        `User.has_customer_access`.
        """
        if not self._allows_parent_changes():
            return False
        starts, now = self.starts_at, _aware(now)
        return starts is not None and (
            starts - timedelta(minutes=config.allowed_minutes_before_reassign) > now
        )

    def _allows_parent_changes(self) -> bool:
        return (
            self.state == PlannedLessonState.PLANNED
            and self.blocks_parent_cancellation is False
        )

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

    FIELDS: ClassVar[Fields] = {**_Paginator.FIELDS, "data": PlannedLesson}

    @property
    def data(self) -> list[PlannedLesson]:
        """Return the lessons."""
        return [PlannedLesson(item) for item in _objects(self.raw_data, "data")]


@dataclass(frozen=True, slots=True)
class LessonSlot(ApiModel):
    """A lesson a child can be rescheduled to (`availableLessonSlots`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "starts_at": None,
        "ends_at": None,
        "availablePlaces": None,
        "lessonTemplate": {
            "id": None,
            "section": Section,
            "staffMembers": {"staffMember": StaffMember},
        },
        "plannedLesson": {
            "id": None,
            "staffMembers": {"staffMember": StaffMember},
        },
        "tagsForParents": {"tagDefinition": {"name": None}},
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the slot: the lesson template and ISO week."""
        return _id(self.raw_data, "id")

    @property
    def starts_at(self) -> datetime | None:
        """Return the start."""
        return parse_datetime(self.raw_data.get("starts_at"))

    @property
    def ends_at(self) -> datetime | None:
        """Return the end."""
        return parse_datetime(self.raw_data.get("ends_at"))

    @property
    def available_places(self) -> int | None:
        """Return the number of free places, if the swim school shows it."""
        return _int(self.raw_data, "availablePlaces")

    @property
    def lesson_template_id(self) -> str | None:
        """Return the ID of the weekly lesson the slot belongs to."""
        template = _object(self.raw_data, "lessonTemplate")
        return _id(template, "id") if template is not None else None

    @property
    def planned_lesson_id(self) -> str | None:
        """Return the ID of the planned lesson, if it is planned already."""
        lesson = _object(self.raw_data, "plannedLesson")
        return _id(lesson, "id") if lesson is not None else None

    @property
    def section(self) -> Section | None:
        """Return the place of the lesson."""
        section = _path(self.raw_data, "lessonTemplate", "section")
        return Section(section) if section is not None else None

    @property
    def staff_members(self) -> list[StaffMember]:
        """Return the instructors, if requested with `include_staff`.

        Those of the planned lesson, or else those of the weekly lesson.
        """
        source = _object(self.raw_data, "plannedLesson")
        if source is None:
            source = _object(self.raw_data, "lessonTemplate")
        if source is None:
            return []
        return [
            StaffMember(staff)
            for item in _objects(source, "staffMembers")
            if (staff := _object(item, "staffMember")) is not None
        ]

    @property
    def tag_names(self) -> list[str]:
        """Return the names of the tags the swim school shows to parents."""
        return [
            name
            for item in _objects(self.raw_data, "tagsForParents")
            if (definition := _object(item, "tagDefinition")) is not None
            and (name := _str(definition, "name")) is not None
        ]


@dataclass(frozen=True, slots=True)
class ParentAppConfig(ApiModel):
    """The rules of the swim school for the parent app (`parentAppConfig`).

    A missing rule reads as the default of the web app.
    """

    FIELDS: ClassVar[Fields] = {
        "block_parent_app": None,
        "allowed_minutes_before_cancel": None,
        "cancel_days_ahead": None,
        "allowed_minutes_before_reassign": None,
        "use_cancellation_reasons": None,
        "cancellation_reasons": {"reason": None},
    }

    @property
    def block_parent_app(self) -> bool | None:
        """Return whether the swim school closed the parent app."""
        return _bool(self.raw_data, "block_parent_app")

    @property
    def allowed_minutes_before_cancel(self) -> int:
        """Return until how many minutes before a lesson parents can sign off."""
        value = _int(self.raw_data, "allowed_minutes_before_cancel")
        return _DEFAULT_MINUTES_BEFORE_CANCEL if value is None else value

    @property
    def cancel_days_ahead(self) -> int:
        """Return from how many days before a lesson parents can sign off."""
        value = _int(self.raw_data, "cancel_days_ahead")
        return _DEFAULT_CANCEL_DAYS_AHEAD if value is None else value

    @property
    def allowed_minutes_before_reassign(self) -> int:
        """Return until how many minutes before a lesson to sign up again."""
        value = _int(self.raw_data, "allowed_minutes_before_reassign")
        return _DEFAULT_MINUTES_BEFORE_REASSIGN if value is None else value

    @property
    def use_cancellation_reasons(self) -> bool:
        """Return whether the web app offers the `cancellation_reasons`."""
        return _bool(self.raw_data, "use_cancellation_reasons") is True

    @property
    def cancellation_reasons(self) -> list[str]:
        """Return the reasons the web app offers to sign off, if any.

        The web app offers them only with `use_cancellation_reasons`, and
        then also accepts a reason of its own.
        """
        return [
            reason
            for item in _objects(self.raw_data, "cancellation_reasons")
            if (reason := _str(item, "reason"))
        ]


@dataclass(frozen=True, slots=True)
class LessonReassignInfo(ApiModel):
    """Whether a child can be signed up again (`canReassignPlannedLesson`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "starts_at": None,
        "ends_at": None,
        "can_reassign": None,
        "provider_selector": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID of the lesson."""
        return _id(self.raw_data, "id")

    @property
    def starts_at(self) -> datetime | None:
        """Return the start."""
        return parse_datetime(self.raw_data.get("starts_at"))

    @property
    def ends_at(self) -> datetime | None:
        """Return the end."""
        return parse_datetime(self.raw_data.get("ends_at"))

    @property
    def can_reassign(self) -> bool:
        """Return whether the API lets the child be signed up again."""
        return _bool(self.raw_data, "can_reassign") is True

    @property
    def provider_selector(self) -> str | None:
        """Return the credit to sign up with, like `pupil_subscription:151`."""
        return _str(self.raw_data, "provider_selector")


@dataclass(frozen=True, slots=True)
class Competency(ApiModel):
    """A skill of a course that the instructors score."""

    FIELDS: ClassVar[Fields] = {"id": None, "uuid": None, "name": None}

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
class CompetencyScore(ApiModel):
    """The latest score of a child for a competency."""

    FIELDS: ClassVar[Fields] = {
        "competency_uuid": None,
        "score": None,
        "previous": None,
    }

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
class PupilCourseScores(ApiModel):
    """The scores of a child in a course (`pupilCourseScores`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "pupil_id": None,
        "competencies": Competency,
        "current": CompetencyScore,
        "stats": {"progress": None, "lesson_dates": None},
    }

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
    def lesson_dates(self) -> list[datetime]:
        """Return the starts of the scored lessons."""
        stats = _object(self.raw_data, "stats")
        dates = _strs(stats, "lesson_dates") if stats is not None else []
        return [moment for value in dates if (moment := parse_datetime(value))]
