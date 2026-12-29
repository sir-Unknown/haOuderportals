"""Tests of the swim school provider."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.ouderportals.clients.times import TIME_ZONE
from custom_components.ouderportals.clients.wescore import (
    LessonReassignInfo,
    LessonSlot,
    ParentAppConfig,
    PlannedLesson,
    PlannedLessons,
    Pupil,
    PupilCourseScores,
    User,
    WeScoreClient,
)
from custom_components.ouderportals.providers.model import (
    BookingKind,
    ItemKind,
    SwimProgress,
    UnknownItemError,
)
from custom_components.ouderportals.providers.wescore import WeScoreProvider

from .conftest import NOW, session, stub_client

PUPIL = {
    "id": "p1",
    "uuid": "u1",
    "first_name": "Sam",
    "pupilCourses": [
        {
            "id": "pc1",
            "completed_at": "2026-06-01 10:00:00",
            "course": {"id": "c1", "name": "Diploma A"},
        },
        {
            "id": "pc2",
            "completed_at": None,
            "progress": 40,
            "course": {"id": "c2", "name": "Diploma B"},
        },
    ],
    "planningStatus": {
        "course_id": "c2",
        "progress": 45,
        "nr_lessons_attended": 12,
        "nr_lessons_cancelled": 2,
    },
    "lessonCreditsInfo": {
        "lessonCreditsForType": [
            {"available_credits": 2, "lessonCreditType": {"id": "t1"}},
            {
                "available_credits": 5,
                "lessonCreditType": {"id": "t2", "deleted_at": "2026-01-01"},
            },
        ]
    },
}
OTHER = {"id": "p2", "uuid": "u2", "first_name": "Noor"}


def _lesson(
    lesson_id: str, starts: str, *registrations: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    return {
        "id": lesson_id,
        "state": 1,
        "starts_at": f"{starts}:00",
        "ends_at": f"{starts[:11]}{int(starts[11:13]):02d}:45:00",
        "lesson_type": {
            "id": "lt",
            "name": "Zwemles A",
            "block_parent_cancellation": False,
        },
        "section": {
            "id": "s1",
            "name": "Bad 1",
            "location": {"id": "l1", "name": "Zwembad De Vijver"},
        },
        "staffMembers": [
            {"staffMember": {"id": "st", "public_display_name": "Meester Bas"}}
        ],
        "registered_pupils": list(registrations),
        **extra,
    }


def _registration(pupil: dict[str, Any], state: int = 1) -> dict[str, Any]:
    return {
        "id": f"r-{pupil['id']}",
        "state": state,
        "pupil": {k: pupil[k] for k in ("id", "uuid", "first_name")},
    }


LESSONS = [
    _lesson(
        "l1", "2026-12-19 09:00", _registration(PUPIL), _registration(OTHER, state=-1)
    ),
    _lesson("l2", "2026-12-26 09:00", _registration(PUPIL, state=-1)),
    _lesson(
        "l3",
        "2027-01-02 09:00",
        _registration(PUPIL),
        state=0,
        cancellation_reason="Bad dicht",
    ),
]
SCORES = {
    "competencies": [
        {"uuid": "k1", "name": "Borstcrawl"},
        {"uuid": "k2", "name": "Duiken"},
    ],
    "current": [
        {"competency_uuid": "k1", "score": 3},
        {"competency_uuid": "k2", "score": None},
        {"competency_uuid": "k9", "score": 1},
    ],
}
CONFIG = {"cancel_days_ahead": 14, "allowed_minutes_before_cancel": 60}


def _provider(**results: Any) -> tuple[WeScoreProvider, Any]:
    provider = WeScoreProvider(session(), {"school": "example", "token": "t"})
    defaults: dict[str, Any] = {
        "async_get_pupils": [Pupil.from_api(PUPIL), Pupil.from_api(OTHER)],
        "async_get_planned_lessons": PlannedLessons.from_api(
            {"data": LESSONS, "paginatorInfo": {"currentPage": 1, "lastPage": 1}}
        ),
        "async_get_pupil_course_scores": PupilCourseScores.from_api(SCORES),
        "async_get_parent_app_config": ParentAppConfig.from_api(CONFIG),
        "async_report_absence": PlannedLesson.from_api({"id": "l1"}),
        "async_get_me": User.from_api({"id": "7", "name": "Ouder"}),
    }
    return provider, stub_client(provider, WeScoreClient, **(defaults | results))


async def test_login_resumes_with_token() -> None:
    """With a token, signing in only reads the user."""
    provider, client = _provider()

    account = await provider.async_login()

    assert (account.id, account.title) == ("7", "Example")
    assert provider.token == "t"  # noqa: S105
    client.async_get_me.assert_awaited_once()


async def test_lessons() -> None:
    """Lessons become agenda items of the registered children."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    assert [(c.id, c.name) for c in snapshot.children] == [
        ("p1", "Sam"),
        ("p2", "Noor"),
    ]
    assert client.async_get_planned_lessons.await_args.kwargs["pupil_ids"] == [
        "p1",
        "p2",
    ]
    first, signed_off, cancelled = snapshot.agenda
    assert (first.uid, first.kind, first.summary) == (
        "lesson-l1",
        ItemKind.LESSON,
        "Zwemles A",
    )
    assert first.start == datetime(2026, 12, 19, 9, tzinfo=TIME_ZONE)
    assert first.end == datetime(2026, 12, 19, 9, 45, tzinfo=TIME_ZONE)
    assert (first.child_ids, first.location, first.cancelled) == (
        ("p1", "p2"),
        "Zwembad De Vijver",
        False,
    )
    assert first.extra["instructors"] == ["Meester Bas"]
    assert first.extra["signed_off"] == ["p2"]
    # Every registered child signed off, or the swim school cancelled it.
    assert (signed_off.cancelled, signed_off.extra["cancelled_by_swim_school"]) == (
        True,
        False,
    )
    assert (
        cancelled.cancelled,
        cancelled.extra["cancelled_by_swim_school"],
        cancelled.extra["cancellation_reason"],
    ) == (True, True, "Bad dicht")


async def test_progress() -> None:
    """The level of each child, with the scores of the current course."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    sam, noor = snapshot.progress
    assert sam == SwimProgress(
        child_id="p1",
        course="Diploma B",
        progress=45,
        lessons_attended=12,
        lessons_cancelled=2,
        diplomas=("Diploma A",),
        credits=2,
        scores={"Borstcrawl": 3},
    )
    client.async_get_pupil_course_scores.assert_awaited_once_with("p1", "c2")
    assert (noor.course, noor.progress, noor.credits, noor.scores) == (
        None,
        None,
        None,
        {},
    )


async def test_pages_of_lessons() -> None:
    """All pages of lessons are read."""
    pages = tuple(
        PlannedLessons.from_api({"data": [lesson], "paginatorInfo": {"lastPage": 2}})
        for lesson in LESSONS[:2]
    )
    provider, client = _provider(async_get_planned_lessons=pages)

    snapshot = await provider.async_update(NOW)

    assert [item.uid for item in snapshot.agenda] == ["lesson-l1", "lesson-l2"]
    assert [
        call.kwargs["page"] for call in client.async_get_planned_lessons.await_args_list
    ] == [1, 2]


async def test_report_absence(freezer: FrozenDateTimeFactory) -> None:
    """A child is signed off for its lessons in the period, with the reason."""
    freezer.move_to(NOW)
    provider, client = _provider()

    done = await provider.async_report_absence(
        "p1", date(2026, 12, 19), date(2027, 1, 5), "Ziek"
    )

    # l2 is already signed off and l3 cancelled by the swim school.
    assert done == ["lesson-l1"]
    client.async_report_absence.assert_awaited_once_with("l1", "u1", "Ziek")


async def test_report_absence_default_reason(freezer: FrozenDateTimeFactory) -> None:
    """Without a reason, the child is signed off as absent."""
    freezer.move_to(NOW)
    provider, client = _provider()

    await provider.async_report_absence(
        "p1", date(2026, 12, 19), date(2026, 12, 19), None
    )

    client.async_report_absence.assert_awaited_once_with("l1", "u1", "Afwezig")


async def test_report_absence_errors(freezer: FrozenDateTimeFactory) -> None:
    """No lessons in the period, or a lesson too close to sign off, is refused."""
    freezer.move_to(NOW)
    provider, client = _provider()
    with pytest.raises(ValueError, match="No lessons"):
        await provider.async_report_absence(
            "p1", date(2027, 2, 1), date(2027, 2, 2), None
        )

    provider, client = _provider(
        async_get_parent_app_config=ParentAppConfig.from_api({"cancel_days_ahead": 0})
    )
    with pytest.raises(ValueError, match="cannot be signed off"):
        await provider.async_report_absence(
            "p1", date(2026, 12, 19), date(2026, 12, 19), None
        )
    client.async_report_absence.assert_not_awaited()


async def test_respond_sign_off(freezer: FrozenDateTimeFactory) -> None:
    """Declining a lesson signs the child off for it."""
    freezer.move_to(NOW)
    provider, client = _provider()

    await provider.async_respond("lesson-l1", "p1", accepted=False)

    client.async_report_absence.assert_awaited_once_with("l1", "u1", "Afwezig")


async def test_respond_sign_up_again(freezer: FrozenDateTimeFactory) -> None:
    """Accepting a lesson the child is signed off for signs it up again."""
    freezer.move_to(NOW)
    info = {"can_reassign": True, "provider_selector": "lesson_credit_type:t1"}
    provider, client = _provider(
        async_get_reassign_info=LessonReassignInfo.from_api(info)
    )

    await provider.async_respond("lesson-l2", "p1", accepted=True)

    client.async_get_reassign_info.assert_awaited_once_with("l2", "u1")
    client.async_reassign_lesson.assert_awaited_once_with(
        "l2", "u1", "lesson_credit_type:t1"
    )


@pytest.mark.parametrize(
    ("uid", "accepted", "error", "match"),
    [
        ("lesson-l9", True, UnknownItemError, "lesson-l9"),
        ("spond-l1", False, UnknownItemError, "spond-l1"),
        ("lesson-l2", False, ValueError, "not signed up"),
        ("lesson-l1", True, ValueError, "not signed off"),
        ("lesson-l2", True, ValueError, "cannot be signed up"),
    ],
)
async def test_respond_errors(
    freezer: FrozenDateTimeFactory,
    uid: str,
    accepted: bool,
    error: type[Exception],
    match: str,
) -> None:
    """Unknown lessons and impossible changes are refused before any write."""
    freezer.move_to(NOW)
    provider, client = _provider(
        async_get_reassign_info=LessonReassignInfo.from_api({"can_reassign": False})
    )

    with pytest.raises(error, match=match):
        await provider.async_respond(uid, "p1", accepted=accepted)
    client.async_report_absence.assert_not_awaited()
    client.async_reassign_lesson.assert_not_awaited()


SLOTS = [
    LessonSlot.from_api(
        {
            "starts_at": "2026-12-23 10:00:00",
            "ends_at": "2026-12-23 10:45:00",
            "availablePlaces": 2,
            "lessonTemplate": {
                "id": "t5",
                "section": {"name": "Bad 2", "location": {"name": "De Vijver"}},
                "staffMembers": [{"staffMember": {"public_display_name": "Juf"}}],
            },
        }
    ),
    LessonSlot.from_api({"starts_at": "2027-02-01 10:00:00"}),
]


async def test_makeup_lessons() -> None:
    """Lessons in the period are offered with the first usable credit."""
    provider, client = _provider(
        async_get_available_lesson_slots=SLOTS,
        async_reschedule_lesson=PlannedLesson.from_api({"id": "l9"}),
    )

    [option] = await provider.async_get_booking_options(
        "p1", date(2026, 12, 20), date(2026, 12, 31)
    )

    client.async_get_available_lesson_slots.assert_awaited_once_with(
        "u1", "lesson_credit_type:t1", include_staff=True
    )
    assert (option.kind, option.child_id, option.summary) == (
        BookingKind.MAKEUP_LESSON,
        "p1",
        "Inhaalles",
    )
    assert option.start == datetime(2026, 12, 23, 10, tzinfo=TIME_ZONE)
    assert option.extra == {
        "location": "De Vijver",
        "pool": "Bad 2",
        "available_places": 2,
        "instructors": ["Juf"],
    }

    assert await provider.async_book(option.id) == ["lesson-l9"]
    client.async_reschedule_lesson.assert_awaited_once_with(
        "u1", "lesson_credit_type:t1", SLOTS[0]
    )
    # An option is booked once.
    with pytest.raises(UnknownItemError):
        await provider.async_book(option.id)


async def test_makeup_lessons_use_the_children_of_the_update() -> None:
    """Options reuse the credits of the update, until the provider changes them."""
    provider, client = _provider(
        async_get_available_lesson_slots=SLOTS,
        async_reschedule_lesson=PlannedLesson.from_api({"id": "l9"}),
    )
    await provider.async_update(NOW)
    client.async_get_pupils.reset_mock()

    [option] = await provider.async_get_booking_options(
        "p1", date(2026, 12, 20), date(2026, 12, 31)
    )
    client.async_get_pupils.assert_not_awaited()

    await provider.async_book(option.id)
    await provider.async_get_booking_options(
        "p1", date(2026, 12, 20), date(2026, 12, 31)
    )
    client.async_get_pupils.assert_awaited_once()


async def test_makeup_lessons_without_credit() -> None:
    """Without credit there is nothing to offer; an unknown child is refused."""
    provider, client = _provider()

    assert await provider.async_get_booking_options("p2", NOW.date(), NOW.date()) == []
    with pytest.raises(ValueError, match="Unknown child"):
        await provider.async_get_booking_options("p9", NOW.date(), NOW.date())
    client.async_get_available_lesson_slots.assert_not_awaited()
