"""The provider of the swim school (WeScore)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from aiohttp import ClientSession

from ..clients.wescore import (
    LessonSlot,
    PlannedLesson,
    Pupil,
    WeScoreAuth,
    WeScoreClient,
)
from .model import (
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    Account,
    AgendaItem,
    BookingKind,
    BookingOption,
    Child,
    ItemKind,
    Provider,
    Service,
    Snapshot,
    SwimProgress,
    UnknownItemError,
)

CONF_SCHOOL = "school"

# The weeks of lessons to read ahead, and the most pages of them.
LESSON_WEEKS = 8
_PER_PAGE = 50
_MAX_PAGES = 4

# The reason for signing off when none is given; the swim school also
# accepts its own text besides its list of reasons.
DEFAULT_REASON = "Afwezig"


class WeScoreProvider(Provider):
    """A parent account of a swim school."""

    service = Service.WESCORE

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the school, the credentials and the token."""
        super().__init__(session, config)
        self._auth = WeScoreAuth(
            session,
            config[CONF_SCHOOL],
            username=config.get(CONF_USERNAME),
            password=config.get(CONF_PASSWORD),
            token=config.get(CONF_TOKEN),
        )
        self._client = WeScoreClient(self._auth)
        # The children of the last update with their credits, by ID; None
        # after a change that can use or give a credit.
        self._pupils: dict[str, Pupil] | None = None

    @property
    def token(self) -> str | None:
        """Return the access token."""
        return self._auth.token

    async def async_login(self, code: str | None = None) -> Account:
        """Sign in and return the user."""
        if self._auth.token is None:
            await self._auth.async_login()
        user = await self._client.async_get_me()
        return Account(id=str(user.id), title=self._auth.school.capitalize())

    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the children, their lessons and their progress."""
        pupils = [p for p in await self._client.async_get_pupils() if p.id]
        self._pupils = {p.id: p for p in pupils if p.id}
        lessons = await self._async_lessons([p.id for p in pupils if p.id])
        return Snapshot(
            children=tuple(Child(id=p.id, name=p.first_name) for p in pupils if p.id),
            agenda=tuple(
                sorted(
                    (item for lesson in lessons if (item := _lesson(lesson))),
                    key=lambda item: item.start,
                )
            ),
            progress=tuple([await self._async_progress(pupil) for pupil in pupils]),
        )

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Sign a child off for its lessons from `start` to `end`."""
        self._pupils = None
        config = await self._client.async_get_parent_app_config()
        reason = reason or DEFAULT_REASON
        now = datetime.now().astimezone()
        targets = []
        for lesson in await self._async_lessons([child_id]):
            starts = lesson.starts_at
            if (
                lesson.is_cancelled
                or starts is None
                or not start <= starts.date() <= end
            ):
                continue
            uuid = _registration_uuid(lesson, child_id)
            if uuid is None or lesson.id is None:
                continue
            # Check every lesson before signing off for any.
            if not lesson.can_report_absence(config, now):
                msg = f"The lesson of {starts:%Y-%m-%d %H:%M} cannot be signed off"
                raise ValueError(msg)
            targets.append((lesson.id, uuid, _uid(lesson)))
        done = []
        for lesson_id, uuid, uid in targets:
            await self._client.async_report_absence(lesson_id, uuid, reason)
            done.append(uid)
        if not done:
            msg = "No lessons of the child in that period"
            raise ValueError(msg)
        return done

    async def async_respond(self, uid: str, child_id: str, *, accepted: bool) -> None:
        """Sign a child off for one lesson, or up again after signing off."""
        self._pupils = None
        lesson_id = uid.removeprefix("lesson-")
        lesson = next(
            (
                lesson
                for lesson in await self._async_lessons([child_id])
                if lesson.id == lesson_id and uid.startswith("lesson-")
            ),
            None,
        )
        if lesson is None or lesson.id is None:
            raise UnknownItemError(uid)
        config = await self._client.async_get_parent_app_config()
        now = datetime.now().astimezone()
        if not accepted:
            uuid = _registration_uuid(lesson, child_id)
            if uuid is None:
                msg = "The child is not signed up for the lesson"
                raise ValueError(msg)
            if not lesson.can_report_absence(config, now):
                msg = "The lesson cannot be signed off"
                raise ValueError(msg)
            await self._client.async_report_absence(lesson.id, uuid, DEFAULT_REASON)
            return
        uuid = _registration_uuid(lesson, child_id, cancelled=True)
        if uuid is None:
            msg = "The child is not signed off for the lesson"
            raise ValueError(msg)
        info = await self._client.async_get_reassign_info(lesson.id, uuid)
        selector = info.provider_selector
        if (
            not lesson.can_reassign(config, now)
            or not info.can_reassign
            or not selector
        ):
            msg = "The child cannot be signed up for the lesson again"
            raise ValueError(msg)
        await self._client.async_reassign_lesson(lesson.id, uuid, selector)

    async def _async_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[tuple[BookingOption, Any]]:
        """Return the lessons a child can make up a missed one in.

        With the first credit that allows it, as the web app offers first.
        The credits are those of the last update, unless the provider
        changed them since; booking checks them with the swim school.
        """
        if self._pupils is None:
            pupils = await self._client.async_get_pupils()
            self._pupils = {p.id: p for p in pupils if p.id}
        pupil = self._pupils.get(child_id)
        if pupil is None or pupil.uuid is None:
            msg = f"Unknown child: {child_id}"
            raise ValueError(msg)
        credit = next(
            (
                (provider, selector)
                for provider in pupil.reschedule_providers
                if provider.can_reschedule
                and (selector := provider.provider_selector) is not None
            ),
            None,
        )
        if credit is None:
            return []
        _provider, selector = credit
        slots = await self._client.async_get_available_lesson_slots(
            pupil.uuid, selector, include_staff=True
        )
        return [
            (
                _makeup_option(f"makeup-{child_id}-{index}", child_id, slot, starts),
                (
                    pupil.uuid,
                    selector,
                    slot,
                ),
            )
            for index, slot in enumerate(slots)
            if (starts := slot.starts_at) is not None and start <= starts.date() <= end
        ]

    async def _async_book(
        self, option: BookingOption, payload: Any, remarks: str | None
    ) -> list[str]:
        """Book the lesson with the credit; it takes one credit."""
        self._pupils = None
        uuid, selector, slot = payload
        lesson = await self._client.async_reschedule_lesson(uuid, selector, slot)
        return [_uid(lesson)] if lesson.id is not None else []

    async def _async_lessons(self, pupil_ids: list[str]) -> list[PlannedLesson]:
        """Return the lessons of the coming weeks, of the given children."""
        if not pupil_ids:
            return []
        lessons: list[PlannedLesson] = []
        for page in range(1, _MAX_PAGES + 1):
            result = await self._client.async_get_planned_lessons(
                page=page,
                per_page=_PER_PAGE,
                pupil_ids=pupil_ids,
                weeks=LESSON_WEEKS,
                include_staff=True,
            )
            lessons.extend(result.data)
            if result.last_page is None or page >= result.last_page:
                break
        return lessons

    async def _async_progress(self, pupil: Pupil) -> SwimProgress:
        """Return the level of a child, with the scores of the current course."""
        course = pupil.active_course
        status = pupil.planning_status
        scores: dict[str, int] = {}
        course_id = course.course.id if course and course.course else None
        if pupil.id and course_id:
            result = await self._client.async_get_pupil_course_scores(
                pupil.id, course_id
            )
            names = {c.uuid: c.name for c in result.competencies}
            scores = {
                name: score.score
                for score in result.current
                if (name := names.get(score.competency_uuid))
                and score.score is not None
            }
        return SwimProgress(
            child_id=pupil.id or "",
            course=course.course.name if course and course.course else None,
            progress=(status.progress if status else None)
            or (course.progress if course else None),
            lessons_attended=status.nr_lessons_attended if status else None,
            lessons_cancelled=status.nr_lessons_cancelled if status else None,
            diplomas=tuple(
                pc.course.name
                for pc in pupil.pupil_courses
                if pc.completed_at is not None and pc.course and pc.course.name
            ),
            credits=sum(c.available_credits or 0 for c in pupil.lesson_credits)
            if pupil.lesson_credits
            else None,
            scores=scores,
        )


def _uid(lesson: PlannedLesson) -> str:
    return f"lesson-{lesson.id}"


def _lesson(lesson: PlannedLesson) -> AgendaItem | None:
    """Return the agenda item of a lesson."""
    if lesson.id is None or lesson.starts_at is None:
        return None
    registrations = [r for r in lesson.registered_pupils if r.pupil and r.pupil.id]
    section = lesson.section
    return AgendaItem(
        uid=_uid(lesson),
        kind=ItemKind.LESSON,
        summary=(lesson.lesson_type.name if lesson.lesson_type else None) or "Zwemles",
        start=lesson.starts_at,
        end=lesson.ends_at or lesson.starts_at,
        child_ids=tuple(r.pupil.id for r in registrations if r.pupil and r.pupil.id),
        location=section.location.name if section and section.location else None,
        cancelled=lesson.is_cancelled
        or (bool(registrations) and all(r.is_cancelled for r in registrations)),
        extra={
            "pool": section.name if section else None,
            "instructors": [
                s.public_display_name
                for s in lesson.staff_members
                if s.public_display_name
            ],
            "signed_off": [
                r.pupil.id for r in registrations if r.is_cancelled and r.pupil
            ],
            "cancelled_by_swim_school": lesson.is_cancelled,
            "cancellation_reason": lesson.cancellation_reason,
        },
    )


def _registration_uuid(
    lesson: PlannedLesson, child_id: str, *, cancelled: bool = False
) -> str | None:
    """Return the child's UUID in a lesson it is registered (or signed off) for."""
    for registration in lesson.registered_pupils:
        pupil = registration.pupil
        if pupil and pupil.id == child_id and registration.is_cancelled is cancelled:
            return pupil.uuid
    return None


def _makeup_option(
    option_id: str, child_id: str, slot: LessonSlot, starts: datetime
) -> BookingOption:
    """Return the option of an available lesson."""
    section = slot.section
    return BookingOption(
        id=option_id,
        kind=BookingKind.MAKEUP_LESSON,
        child_id=child_id,
        summary="Inhaalles",
        start=starts,
        end=slot.ends_at or starts,
        extra={
            "location": section.location.name if section and section.location else None,
            "pool": section.name if section else None,
            "available_places": slot.available_places,
            "instructors": [
                s.public_display_name
                for s in slot.staff_members
                if s.public_display_name
            ],
        },
    )
