"""Tests for the API client and its models."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from aiohttp import ClientSession
import pytest

from custom_components.ouderportalen.clients.errors import PortalConnectionError
from custom_components.ouderportalen.clients.times import TIME_ZONE
from custom_components.ouderportalen.clients.wescore import (
    PlannedLessonState,
    WeScoreAuth,
    WeScoreClient,
)

from .conftest import SCHOOL, TOKEN, USER, GraphQL, data

CET = timezone(timedelta(hours=1))

PAGE_INFO = {"currentPage": 1, "lastPage": 3, "total": 25}
PUPIL: dict[str, Any] = {
    "id": "21",
    "uuid": "00000000-0000-4000-8000-000000000021",
    "first_name": "Kind",
    "last_name": "Een",
    "full_name": "Kind Een",
    "status": "active",
    "pupilCourses": [
        {
            "id": "31",
            "state": 5,
            "completed_at": "2026-06-01 10:00:00",
            "progress": 100,
            "course": {"id": "41", "name": "Diploma A"},
        },
        {
            "id": "32",
            "state": 1,
            "completed_at": None,
            "progress": 40,
            "course": {"id": "42", "name": "Diploma B"},
        },
    ],
    "planningStatus": {
        "id": "51",
        "course_id": "42",
        "progress": 40,
        "nr_lessons_attended": 12,
        "nr_lessons_cancelled": 2,
        "nr_lessons_rescheduled": 1,
        "nr_lessons_no_show": 0,
    },
    "validSubscriptions": [
        {
            "id": "151",
            "reschedule_credit": 1.5,
            "valid_from": "2026-09-01",
            "valid_till": None,
            "subscription": {
                "id": "161",
                "name": "Abonnement",
                "allows_rescheduling": True,
            },
        },
        {
            "id": "152",
            "reschedule_credit": 0,
            "subscription": {"id": "162", "name": "Zomer", "allows_rescheduling": True},
        },
        {
            "id": "153",
            "reschedule_credit": 0,
            "subscription": {"id": "163", "name": "Los", "allows_rescheduling": False},
        },
    ],
    "lessonCreditsInfo": {
        "lessonCreditsForType": [
            {
                "lessonCreditType": {
                    "id": "171",
                    "description": "Tien lessen",
                    "credits_name": "Zwemkaartjes",
                    "deleted_at": None,
                },
                "available_credits": 3,
                "firstExpireDate": "2027-03-01",
                "expiring_per_date": [{"date": "2027-03-01", "nr_expiring": 2}],
            },
            {
                "lessonCreditType": {
                    "id": "172",
                    "credits_name": "Oud",
                    "deleted_at": "2026-01-01 00:00:00",
                },
                "available_credits": 5,
            },
        ]
    },
}
LESSON: dict[str, Any] = {
    "id": "61",
    "state": 1,
    "starts_at": "2026-12-19 09:00:00",
    "ends_at": "2026-12-19 09:45:00",
    "cancellation_reason": None,
    "lesson_type": {"id": "71", "name": "Les"},
    "section": {
        "id": "81",
        "name": "Bad 1",
        "location": {"id": "91", "name": "Zwembad"},
    },
    "registered_pupils": [
        {
            "id": "101",
            "state": -2,
            "is_rescheduled": False,
            "cancellation": {"date": "2026-12-18T10:00:00+01:00", "reason": "Ziek"},
            "pupil": {"id": "21", "uuid": PUPIL["uuid"], "first_name": "Kind"},
        },
        {"id": "102", "state": 1, "is_rescheduled": True, "pupil": None},
    ],
    "staffMembers": [
        {"id": "111", "staffMember": {"id": "121", "public_display_name": "Juf"}},
        {"id": "112", "staffMember": None},
    ],
}
SCORES: dict[str, Any] = {
    "id": "131",
    "pupil_id": "21",
    "competencies": [{"id": "141", "uuid": "c-1", "name": "Borstcrawl"}],
    "current": [{"competency_uuid": "c-1", "score": 2, "previous": 1}],
    "stats": {"progress": 40, "lesson_dates": ["2026-12-12 09:00:00", 5]},
}
SLOT: dict[str, Any] = {
    "id": "181:2026-52",
    "starts_at": "2026-12-23 10:00:00",
    "ends_at": "2026-12-23 10:45:00",
    "availablePlaces": 2,
    "lessonTemplate": {
        "id": "181",
        "section": {
            "id": "81",
            "name": "Bad 1",
            "location": {"id": "91", "name": "Zwembad"},
        },
        "staffMembers": [
            {"staffMember": {"id": "122", "public_display_name": "Meester"}}
        ],
    },
    "plannedLesson": {
        "id": "191",
        "staffMembers": [
            {"staffMember": {"id": "121", "public_display_name": "Juf"}},
            {"staffMember": None},
        ],
    },
    "tagsForParents": [
        {"id": "201", "tagDefinition": {"id": "211", "name": "Diploma"}},
        {"id": "202", "tagDefinition": None},
    ],
}


@pytest.fixture
def client(session: ClientSession) -> WeScoreClient:
    """Return a client with a stored token."""
    return WeScoreClient(WeScoreAuth(session, SCHOOL, token=TOKEN))


async def test_get_me(client: WeScoreClient, graphql: GraphQL) -> None:
    """The user is returned with its permissions."""
    graphql.add(data({"me": USER}))

    user = await client.async_get_me()

    assert user.raw_data == USER
    assert user.id == "11"
    assert user.name == "Ouder Een"
    assert user.email == USER["email"]
    assert user.language == "nl"
    assert user.has_customer_access
    assert graphql.operations() == ["Me"]


async def test_get_pupils(client: WeScoreClient, graphql: GraphQL) -> None:
    """Children are returned with their courses and the current course."""
    graphql.add(data({"pupils": [PUPIL, "junk"]}))

    (pupil,) = await client.async_get_pupils()

    assert pupil.id == "21"
    assert pupil.uuid == PUPIL["uuid"]
    assert (pupil.first_name, pupil.last_name) == ("Kind", "Een")
    assert pupil.full_name == "Kind Een"
    assert pupil.status == "active"
    done, active = pupil.pupil_courses
    assert done.completed_at == datetime(2026, 6, 1, 10, 0, tzinfo=TIME_ZONE)
    assert done.state == 5
    assert pupil.active_course == active
    assert active.id == "32"
    assert active.progress == 40
    assert active.course is not None
    assert active.course.name == "Diploma B"
    status = pupil.planning_status
    assert status is not None
    assert status.id == "51"
    assert status.progress == 40
    assert status.nr_lessons_attended == 12
    assert status.nr_lessons_cancelled == 2
    assert status.nr_lessons_rescheduled == 1
    assert status.nr_lessons_no_show == 0


async def test_get_pupils_reschedule_credits(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """Subscriptions and lesson credits tell what to reschedule with."""
    graphql.add(data({"pupils": [PUPIL]}))

    (pupil,) = await client.async_get_pupils()

    with_credit, without_credit, not_allowed = pupil.subscriptions
    assert with_credit.id == "151"
    assert with_credit.reschedule_credit == 1.5
    assert (with_credit.valid_from, with_credit.valid_till) == (date(2026, 9, 1), None)
    assert with_credit.subscription is not None
    assert with_credit.subscription.id == "161"
    assert with_credit.subscription.name == "Abonnement"
    assert with_credit.subscription.allows_rescheduling
    assert with_credit.provider_selector == "pupil_subscription:151"
    assert with_credit.can_reschedule
    assert without_credit.reschedule_credit == 0.0
    assert not without_credit.can_reschedule
    (credits,) = pupil.lesson_credits
    assert credits.available_credits == 3
    assert credits.first_expire_date == date(2027, 3, 1)
    (expiring,) = credits.expiring_per_date
    assert (expiring.date, expiring.nr_expiring) == (date(2027, 3, 1), 2)
    credit_type = credits.lesson_credit_type
    assert credit_type is not None
    assert credit_type.id == "171"
    assert credit_type.credits_name == "Zwemkaartjes"
    assert credit_type.description == "Tien lessen"
    assert credits.provider_selector == "lesson_credit_type:171"
    assert credits.can_reschedule
    assert pupil.reschedule_providers == [with_credit, without_credit, credits]
    assert not_allowed not in pupil.reschedule_providers
    assert [
        provider.provider_selector
        for provider in pupil.reschedule_providers
        if provider.can_reschedule
    ] == ["pupil_subscription:151", "lesson_credit_type:171"]


async def test_get_pupils_unexpected(client: WeScoreClient, graphql: GraphQL) -> None:
    """A missing list of children reads as no children."""
    graphql.add(data({"pupils": None}))

    assert await client.async_get_pupils() == []


async def test_get_planned_lessons(client: WeScoreClient, graphql: GraphQL) -> None:
    """Lessons are requested with the filters, and their fields typed."""
    graphql.add(
        data({"plannedLessons": {"data": [LESSON], "paginatorInfo": PAGE_INFO}})
    )

    lessons = await client.async_get_planned_lessons(
        page=2, per_page=5, pupil_ids=["21"], weeks=4, include_staff=True
    )

    assert graphql.calls[0]["variables"] == {
        "page": 2,
        "first": 5,
        "showStaff": True,
        "pupils": ["21"],
        "weeks": 4,
    }
    assert (lessons.current_page, lessons.last_page, lessons.total) == (1, 3, 25)
    (lesson,) = lessons.data
    assert lesson.id == "61"
    assert lesson.state == PlannedLessonState.PLANNED
    assert not lesson.is_cancelled
    assert lesson.starts_at == datetime(2026, 12, 19, 9, 0, tzinfo=TIME_ZONE)
    assert lesson.ends_at == datetime(2026, 12, 19, 9, 45, tzinfo=TIME_ZONE)
    assert lesson.cancellation_reason is None
    assert lesson.lesson_type is not None
    assert lesson.lesson_type.name == "Les"
    section = lesson.section
    assert section is not None
    assert (section.id, section.name) == ("81", "Bad 1")
    assert section.location is not None
    assert section.location.name == "Zwembad"
    cancelled, rescheduled = lesson.registered_pupils
    assert cancelled.id == "101"
    assert cancelled.is_cancelled
    assert cancelled.state == -2
    assert cancelled.cancellation_date == datetime(2026, 12, 18, 10, 0, tzinfo=CET)
    assert cancelled.cancellation_reason == "Ziek"
    assert cancelled.pupil is not None
    assert cancelled.pupil.id == "21"
    assert cancelled.pupil.uuid == PUPIL["uuid"]
    assert cancelled.pupil.first_name == "Kind"
    assert not rescheduled.is_cancelled
    assert rescheduled.is_rescheduled
    assert rescheduled.pupil is None
    assert rescheduled.cancellation_date is None
    assert rescheduled.cancellation_reason is None
    (staff,) = lesson.staff_members
    assert (staff.id, staff.public_display_name) == ("121", "Juf")


async def test_get_next_lesson(client: WeScoreClient, graphql: GraphQL) -> None:
    """The next lesson is the first confirmed lesson, if there is one."""
    graphql.add(data({"plannedLessons": {"data": [LESSON]}}))
    graphql.add(data({"plannedLessons": {"data": []}}))

    lesson = await client.async_get_next_lesson(weeks=2)
    assert lesson is not None
    assert lesson.id == "61"
    assert await client.async_get_next_lesson() is None

    assert graphql.calls[0]["variables"] == {
        "page": 1,
        "first": 1,
        "showStaff": False,
        "weeks": 2,
        "confirmed": True,
    }


async def test_get_planned_lessons_missing(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A missing result is an unexpected response."""
    graphql.add(data({"plannedLessons": None}))

    with pytest.raises(PortalConnectionError, match="plannedLessons"):
        await client.async_get_planned_lessons()


async def test_get_pupil_course_scores(client: WeScoreClient, graphql: GraphQL) -> None:
    """Scores are requested for a child and course."""
    graphql.add(data({"scores": SCORES}))

    scores = await client.async_get_pupil_course_scores("21", "42")

    assert graphql.calls[0]["variables"] == {"pupil_id": "21", "course_id": "42"}
    assert scores.id == "131"
    assert scores.pupil_id == "21"
    (competency,) = scores.competencies
    assert (competency.id, competency.uuid, competency.name) == (
        "141",
        "c-1",
        "Borstcrawl",
    )
    (current,) = scores.current
    assert (current.competency_uuid, current.score, current.previous) == ("c-1", 2, 1)
    assert scores.progress == 40
    assert scores.lesson_dates == [datetime(2026, 12, 12, 9, 0, tzinfo=TIME_ZONE)]


async def test_get_available_lesson_slots(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """Slots are requested for a child and a provider of credits."""
    template_only = {
        "id": "181:2027-01",
        "availablePlaces": None,
        "lessonTemplate": SLOT["lessonTemplate"],
        "plannedLesson": None,
    }
    graphql.add(data({"availableLessonSlots": [SLOT, template_only, "junk"]}))

    slot, unplanned = await client.async_get_available_lesson_slots(
        PUPIL["uuid"], "pupil_subscription:151", include_staff=True
    )

    assert graphql.operations() == ["AvailableLessonSlots"]
    assert graphql.calls[0]["variables"] == {
        "pupil_uuid": PUPIL["uuid"],
        "provider_selector": "pupil_subscription:151",
        "showStaff": True,
    }
    assert slot.id == "181:2026-52"
    assert slot.starts_at == datetime(2026, 12, 23, 10, 0, tzinfo=TIME_ZONE)
    assert slot.ends_at == datetime(2026, 12, 23, 10, 45, tzinfo=TIME_ZONE)
    assert slot.available_places == 2
    assert slot.lesson_template_id == "181"
    assert slot.planned_lesson_id == "191"
    assert slot.section is not None
    assert slot.section.location is not None
    assert slot.section.location.name == "Zwembad"
    (staff,) = slot.staff_members
    assert (staff.id, staff.public_display_name) == ("121", "Juf")
    assert slot.tag_names == ["Diploma"]
    assert unplanned.planned_lesson_id is None
    assert unplanned.available_places is None
    assert [staff.public_display_name for staff in unplanned.staff_members] == [
        "Meester"
    ]


async def test_get_available_lesson_slots_unexpected(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A missing list of slots reads as no slots."""
    graphql.add(data({"availableLessonSlots": None}))

    assert await client.async_get_available_lesson_slots("u", "s") == []
    assert graphql.calls[0]["variables"]["showStaff"] is False


def test_models_with_missing_fields() -> None:
    """Missing or mistyped fields read as None or empty lists."""
    from custom_components.ouderportalen.clients.wescore import (  # noqa: PLC0415
        LessonCredits,
        LessonSlot,
        PlannedLesson,
        PlannedLessons,
        Pupil,
        PupilCourseScores,
        PupilSubscription,
        User,
    )

    pupil = Pupil({"id": True, "pupilCourses": "x"})
    assert pupil.id is None
    assert pupil.pupil_courses == []
    assert pupil.planning_status is None
    assert pupil.active_course is None
    assert Pupil({**PUPIL, "planningStatus": {"course_id": "99"}}).active_course is None
    lesson = PlannedLesson({"state": 0})
    assert lesson.is_cancelled
    assert lesson.section is None
    assert lesson.lesson_type is None
    assert lesson.registered_pupils == []
    assert PlannedLessons({}).current_page is None
    assert PlannedLessons({}).last_page is None
    assert PlannedLessons({}).total is None
    assert pupil.subscriptions == []
    assert pupil.lesson_credits == []
    assert pupil.reschedule_providers == []
    subscription = PupilSubscription({"id": None, "reschedule_credit": True})
    assert subscription.reschedule_credit is None
    assert subscription.subscription is None
    assert subscription.provider_selector is None
    assert not subscription.can_reschedule
    credits = LessonCredits({"available_credits": "3"})
    assert credits.lesson_credit_type is None
    assert credits.provider_selector is None
    assert not credits.can_reschedule
    assert credits.expiring_per_date == []
    assert LessonCredits({"lessonCreditType": {}}).provider_selector is None
    slot = LessonSlot({"lessonTemplate": {"id": 181}})
    assert slot.lesson_template_id == "181"
    assert slot.id is None
    assert slot.planned_lesson_id is None
    assert slot.section is None
    assert slot.staff_members == []
    assert slot.tag_names == []
    assert LessonSlot({}).section is None
    assert LessonSlot({}).staff_members == []
    scores = PupilCourseScores({})
    assert scores.progress is None
    assert scores.lesson_dates == []
    assert User({"permissions": None}).permissions == []
    assert not User({}).has_customer_access
