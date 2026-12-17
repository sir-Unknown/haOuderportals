"""Client for the WeScore parent app API."""

from __future__ import annotations

from typing import Any

from .auth import WeScoreAuth, _as_object
from .const import (
    AVAILABLE_LESSON_SLOTS,
    CAN_REASSIGN_PLANNED_LESSON,
    LESSON_TIME_FORMAT,
    ME,
    ME_PUPILS,
    MESSAGE_MAX_LENGTH,
    MESSAGE_SUBJECTS,
    PARENT_APP_CONFIG,
    PLANNED_LESSON_CANCEL,
    PLANNED_LESSON_REASSIGN,
    PLANNED_LESSON_RESCHEDULE,
    PLANNED_LESSONS,
    PUPIL_COURSE_SCORES,
    SUBMIT_MESSAGE,
)
from .models import (
    LessonReassignInfo,
    LessonSlot,
    MessageSubject,
    ParentAppConfig,
    PlannedLesson,
    PlannedLessons,
    Pupil,
    PupilCourseScores,
    User,
    parse_lesson_time,
)


def _field(data: dict[str, Any], key: str) -> dict[str, Any]:
    """Return an object field of the query data, or raise if it is missing."""
    return _as_object(data.get(key), key)


def _page(page: int, per_page: int) -> dict[str, Any]:
    """Return the variables that select a page."""
    return {"page": page, "first": per_page}


def _required(value: str, name: str) -> None:
    """Raise if a required text argument is blank."""
    if not value.strip():
        msg = f"{name} must not be empty"
        raise ValueError(msg)


class WeScoreClient:
    """Talk to the WeScore parent app API of a swim school.

    Child IDs for `pupil_ids` and course scores are `Pupil.id`; the
    available lesson slots take `Pupil.uuid`.
    """

    def __init__(self, auth: WeScoreAuth) -> None:
        """Initialize the client."""
        self.auth = auth

    async def async_get_me(self) -> User:
        """Return the signed-in user."""
        data = await self.auth.request(ME)
        return User(_field(data, "me"))

    async def async_get_pupils(self) -> list[Pupil]:
        """Return the children of the user.

        With their courses, progress, subscriptions and lesson credits.
        """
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

    async def async_get_available_lesson_slots(
        self,
        pupil_uuid: str,
        provider_selector: str,
        *,
        include_staff: bool = False,
    ) -> list[LessonSlot]:
        """Return the lessons a child can be rescheduled to.

        `pupil_uuid` is `Pupil.uuid`; `provider_selector` is the one of an
        item of `Pupil.reschedule_providers`, the credit to reschedule with.
        `include_staff` adds the instructors.
        """
        data = await self.auth.request(
            AVAILABLE_LESSON_SLOTS,
            {
                "pupil_uuid": pupil_uuid,
                "provider_selector": provider_selector,
                "showStaff": include_staff,
            },
        )
        slots = data.get("availableLessonSlots")
        if not isinstance(slots, list):
            return []
        return [LessonSlot(item) for item in slots if isinstance(item, dict)]

    async def async_get_parent_app_config(self) -> ParentAppConfig:
        """Return the rules of the swim school for signing off for lessons.

        With the reasons to sign off with. A swim school without a config
        reads as the defaults of the web app.
        """
        data = await self.auth.request(PARENT_APP_CONFIG)
        config = data.get("parentAppConfig")
        values = config.get("values") if isinstance(config, dict) else None
        return ParentAppConfig(values if isinstance(values, dict) else {})

    async def async_get_message_subjects(self) -> list[MessageSubject]:
        """Return the subjects to choose from for a message to the swim school."""
        data = await self.auth.request(MESSAGE_SUBJECTS)
        subjects = data.get("messageSubjects")
        if not isinstance(subjects, list):
            return []
        return [MessageSubject(item) for item in subjects if isinstance(item, dict)]

    async def async_send_message(
        self, message: str, *, subject_id: str | None = None
    ) -> None:
        """Send a message to the swim school.

        `subject_id` is the `id` of one of `async_get_message_subjects()`;
        the web app asks for one when the swim school has subjects. The web
        app has no replies: every message starts a new one. The user needs
        `User.has_customer_access`.

        Not yet verified against a live account. Taken from the web app
        (`NotificationsCreate-*.js`, `submit`): the `SubmitMessage` mutation
        with `input: {message_subject_id, message}`. Inferred: the API
        returns a Boolean that the web app ignores, so this returns nothing
        and an error of the API is the only sign of failure.

        A `WeScoreConnectionError`, like a timeout, does not tell whether the
        message was sent; it is not retried. Raises `ValueError` for an
        empty message or one over 4000 characters, like the web app.
        """
        _required(message, "message")
        if len(message) > MESSAGE_MAX_LENGTH:
            msg = f"message is longer than {MESSAGE_MAX_LENGTH} characters"
            raise ValueError(msg)
        if subject_id is not None:
            _required(subject_id, "subject_id")
        await self.auth.request(
            SUBMIT_MESSAGE,
            {"input": {"message_subject_id": subject_id, "message": message}},
        )

    async def async_report_absence(
        self, lesson_id: str, pupil_uuid: str, reason: str
    ) -> PlannedLesson:
        """Sign a child off for a planned lesson ("afmelden").

        `lesson_id` is `PlannedLesson.id`; `pupil_uuid` is the `uuid` of
        the child in its `registered_pupils`. `reason` is required: one of
        `ParentAppConfig.cancellation_reasons`, or a text of its own.
        `PlannedLesson.can_report_absence()` tells whether the web app
        offers it; the user needs `User.has_customer_access`. Returns the
        lesson; read the planned lessons again for the new registration.

        Not yet verified against a live account. Taken from the web app
        (`LessonsCancel-*.js`, `cancelLesson`): the `plannedLessonCancel`
        mutation with `input: {id, pupil_uuid, reason}`. Inferred: the
        returned lesson has the plain fields `state`, `starts_at` and
        `ends_at` besides the `id` the web app selects. Whether it uses a
        credit or earns one is up to the swim school.

        A `WeScoreConnectionError`, like a timeout, does not tell whether the
        child was signed off; it is not retried. A refused sign-off, like
        one too close to the lesson, raises `WeScoreApiError`.
        """
        _required(lesson_id, "lesson_id")
        _required(pupil_uuid, "pupil_uuid")
        _required(reason, "reason")
        data = await self.auth.request(
            PLANNED_LESSON_CANCEL,
            {"input": {"id": lesson_id, "pupil_uuid": pupil_uuid, "reason": reason}},
        )
        return PlannedLesson(_field(data, "plannedLessonCancel"))

    async def async_get_reassign_info(
        self, lesson_id: str, pupil_uuid: str
    ) -> LessonReassignInfo:
        """Return whether a signed-off child can be signed up again.

        With the credit to sign up with (`provider_selector`), for
        `async_reassign_lesson()`. Taken from the web app
        (`LessonsReassign-*.js`).
        """
        data = await self.auth.request(
            CAN_REASSIGN_PLANNED_LESSON, {"id": lesson_id, "pupil_uuid": pupil_uuid}
        )
        return LessonReassignInfo(_field(data, "canReassignPlannedLesson"))

    async def async_reassign_lesson(
        self, lesson_id: str, pupil_uuid: str, provider_selector: str
    ) -> PlannedLesson:
        """Sign a signed-off child up again for a lesson ("aanmelden").

        This undoes `async_report_absence()`. Take `provider_selector` from
        `async_get_reassign_info()` when its `can_reassign` is true;
        `PlannedLesson.can_reassign()` tells whether the web app offers it.
        The user needs `User.has_customer_access`. Returns the lesson.

        Not yet verified against a live account. Taken from the web app
        (`LessonsReassign-*.js`, `reassignLesson`): the
        `plannedLessonReassign` mutation with
        `input: {id, pupil_uuid, provider_selector}`. Inferred: the returned
        lesson has the plain fields `state`, `starts_at` and `ends_at`
        besides the `id` the web app selects, and signing up again may take
        the credit of the `provider_selector`.

        A `WeScoreConnectionError`, like a timeout, does not tell whether the
        child was signed up; it is not retried.
        """
        _required(lesson_id, "lesson_id")
        _required(pupil_uuid, "pupil_uuid")
        _required(provider_selector, "provider_selector")
        data = await self.auth.request(
            PLANNED_LESSON_REASSIGN,
            {
                "input": {
                    "id": lesson_id,
                    "pupil_uuid": pupil_uuid,
                    "provider_selector": provider_selector,
                }
            },
        )
        return PlannedLesson(_field(data, "plannedLessonReassign"))

    async def async_reschedule_lesson(
        self, pupil_uuid: str, provider_selector: str, slot: LessonSlot
    ) -> PlannedLesson:
        """Book a child into an available lesson with a credit ("inhalen").

        `slot` is one of `async_get_available_lesson_slots()` for the same
        `pupil_uuid` and `provider_selector`; booking takes one credit of
        that provider. The user needs `User.has_customer_access`. Returns
        the booked lesson.

        Not yet verified against a live account. Taken from the web app
        (`LessonsReschedule-*.js`, `rescheduleLesson`): the
        `plannedLessonReschedule` mutation with `input: {pupil_uuid,
        provider_selector, starts_at, lesson_template_id,
        planned_lesson_id}`, where `starts_at` is the start of the slot as
        `YYYY-MM-DD HH:MM:SS` and `planned_lesson_id` is left out for a slot
        without a planned lesson. Inferred: the returned lesson has the plain
        fields `state`, `starts_at` and `ends_at` besides the `id` the web
        app selects.

        A `WeScoreConnectionError`, like a timeout, does not tell whether the
        lesson was booked; it is not retried. Raises `ValueError` for a slot
        without a weekly lesson or a valid start.
        """
        _required(pupil_uuid, "pupil_uuid")
        _required(provider_selector, "provider_selector")
        starts = parse_lesson_time(slot.starts_at)
        if slot.lesson_template_id is None or starts is None:
            msg = "slot has no weekly lesson or no valid start"
            raise ValueError(msg)
        lesson_input: dict[str, Any] = {
            "pupil_uuid": pupil_uuid,
            "provider_selector": provider_selector,
            "starts_at": starts.strftime(LESSON_TIME_FORMAT),
            "lesson_template_id": slot.lesson_template_id,
        }
        if slot.planned_lesson_id is not None:
            lesson_input["planned_lesson_id"] = slot.planned_lesson_id
        data = await self.auth.request(
            PLANNED_LESSON_RESCHEDULE, {"input": lesson_input}
        )
        return PlannedLesson(_field(data, "plannedLessonReschedule"))
