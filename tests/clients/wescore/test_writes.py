"""Tests for the write actions and the data they need."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from aiohttp import ClientSession
import pytest

from custom_components.ouderportalen.clients.wescore import (
    LessonSlot,
    ParentAppConfig,
    PlannedLesson,
    WeScoreApiError,
    WeScoreAuth,
    WeScoreClient,
    WeScoreConnectionError,
)

from .conftest import SCHOOL, TOKEN, GraphQL, data, error, json_handler
from .test_client import LESSON, SLOT

PUPIL_UUID = "00000000-0000-4000-8000-000000000021"
RESULT = {"id": "61", "state": 1, "starts_at": "2026-12-19 09:00:00", "ends_at": None}


@pytest.fixture
def client(session: ClientSession) -> WeScoreClient:
    """Return a client with a stored token."""
    return WeScoreClient(WeScoreAuth(session, SCHOOL, access_token=TOKEN))


def _lesson(*, blocked: bool | None = False, state: int = 1) -> PlannedLesson:
    lesson_type: dict[str, Any] = {"id": "71", "name": "Les"}
    if blocked is not None:
        lesson_type["block_parent_cancellation"] = blocked
    return PlannedLesson({**LESSON, "state": state, "lesson_type": lesson_type})


async def test_get_parent_app_config(client: WeScoreClient, graphql: GraphQL) -> None:
    """The rules of the swim school are returned with the reasons."""
    graphql.add(
        data(
            {
                "parentAppConfig": {
                    "values": {
                        "block_parent_app": False,
                        "allowed_minutes_before_cancel": 120,
                        "cancel_days_ahead": 14,
                        "allowed_minutes_before_reassign": 60,
                        "use_cancellation_reasons": True,
                        "cancellation_reasons": [
                            {"reason": "Ziek"},
                            {"reason": ""},
                            {"reason": "Vakantie"},
                        ],
                    }
                }
            }
        )
    )

    config = await client.async_get_parent_app_config()

    assert graphql.operations() == ["ParentAppConfig"]
    assert config.block_parent_app is False
    assert config.allowed_minutes_before_cancel == 120
    assert config.cancel_days_ahead == 14
    assert config.allowed_minutes_before_reassign == 60
    assert config.use_cancellation_reasons
    assert config.cancellation_reasons == ["Ziek", "Vakantie"]


async def test_get_parent_app_config_defaults(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A swim school without a config reads as the defaults of the web app."""
    graphql.add(data({"parentAppConfig": None}))

    config = await client.async_get_parent_app_config()

    assert config.allowed_minutes_before_cancel == 30
    assert config.cancel_days_ahead == 30
    assert config.allowed_minutes_before_reassign == 0
    assert not config.use_cancellation_reasons
    assert config.cancellation_reasons == []
    assert config.block_parent_app is None


async def test_get_message_subjects(client: WeScoreClient, graphql: GraphQL) -> None:
    """Subjects are returned; junk entries are skipped."""
    graphql.add(
        data(
            {
                "messageSubjects": [
                    {"id": "5", "label": "Vraag", "description": "Een vraag"},
                    "junk",
                ]
            }
        )
    )

    (subject,) = await client.async_get_message_subjects()

    assert (subject.id, subject.label, subject.description) == (
        "5",
        "Vraag",
        "Een vraag",
    )


async def test_get_message_subjects_unexpected(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A missing list of subjects reads as no subjects."""
    graphql.add(data({"messageSubjects": None}))

    assert await client.async_get_message_subjects() == []


async def test_send_message(client: WeScoreClient, graphql: GraphQL) -> None:
    """A message is sent with its subject."""
    graphql.add(data({"submitMessage": True}))

    await client.async_send_message("Hallo", subject_id="5")

    assert graphql.operations() == ["SubmitMessage"]
    assert graphql.calls[0]["variables"] == {
        "input": {"message_subject_id": "5", "message": "Hallo"}
    }


async def test_send_message_without_subject(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A message without a subject sends no subject."""
    graphql.add(data({"submitMessage": True}))

    await client.async_send_message("Hallo")

    assert graphql.calls[0]["variables"]["input"]["message_subject_id"] is None


@pytest.mark.parametrize(
    ("message", "subject_id"),
    [("", None), ("   ", None), ("x" * 4001, None), ("Hallo", " ")],
)
async def test_send_message_invalid(
    client: WeScoreClient, graphql: GraphQL, message: str, subject_id: str | None
) -> None:
    """Invalid input is refused before anything is sent."""
    with pytest.raises(ValueError, match=r"must not be empty|longer than"):
        await client.async_send_message(message, subject_id=subject_id)

    assert graphql.calls == []


async def test_send_message_not_retried(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A server error is not retried, as the message may have been sent."""
    graphql.add(json_handler({}, status=500), repeat=2)

    with pytest.raises(WeScoreConnectionError):
        await client.async_send_message("Hallo")

    assert len(graphql.calls) == 1


async def test_report_absence(client: WeScoreClient, graphql: GraphQL) -> None:
    """A child is signed off with a reason."""
    graphql.add(data({"plannedLessonCancel": {**RESULT, "state": -1}}))

    lesson = await client.async_report_absence("61", PUPIL_UUID, "Ziek")

    assert graphql.operations() == ["PlannedLessonCancel"]
    assert graphql.calls[0]["variables"] == {
        "input": {"id": "61", "pupil_uuid": PUPIL_UUID, "reason": "Ziek"}
    }
    assert lesson.id == "61"
    assert lesson.state == -1


@pytest.mark.parametrize(
    ("lesson_id", "pupil_uuid", "reason"),
    [("", PUPIL_UUID, "Ziek"), ("61", "", "Ziek"), ("61", PUPIL_UUID, " ")],
)
async def test_report_absence_invalid(
    client: WeScoreClient,
    graphql: GraphQL,
    lesson_id: str,
    pupil_uuid: str,
    reason: str,
) -> None:
    """Missing input is refused before anything is sent."""
    with pytest.raises(ValueError, match="must not be empty"):
        await client.async_report_absence(lesson_id, pupil_uuid, reason)

    assert graphql.calls == []


async def test_report_absence_refused(client: WeScoreClient, graphql: GraphQL) -> None:
    """A refusal carries the explanation of the API."""
    graphql.add(
        json_handler(
            {
                "errors": [
                    {
                        "message": "Validation failed",
                        "extensions": {
                            "category": "validation",
                            "reason": "too_late",
                            "validation": {
                                "input.reason": ["reason_required", 3],
                                "input.id": "junk",
                            },
                        },
                    }
                ],
                "data": None,
            }
        )
    )

    with pytest.raises(WeScoreApiError, match="too_late") as err:
        await client.async_report_absence("61", PUPIL_UUID, "Ziek")

    assert err.value.category == "validation"
    assert err.value.reason == "too_late"
    assert err.value.validation == {"input.reason": ["reason_required"]}
    assert "input.reason: reason_required" in str(err.value)


async def test_report_absence_refused_without_extensions(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A refusal without an explanation keeps the plain message."""
    graphql.add(error("validation", "Bad input"))

    with pytest.raises(WeScoreApiError) as err:
        await client.async_report_absence("61", PUPIL_UUID, "Ziek")

    assert str(err.value) == "Bad input"
    assert err.value.reason is None
    assert err.value.validation == {}


async def test_get_reassign_info(client: WeScoreClient, graphql: GraphQL) -> None:
    """The credit to sign up with is returned."""
    graphql.add(
        data(
            {
                "canReassignPlannedLesson": {
                    "id": "61",
                    "starts_at": "2026-12-19 09:00:00",
                    "ends_at": "2026-12-19 09:45:00",
                    "can_reassign": True,
                    "provider_selector": "pupil_subscription:151",
                }
            }
        )
    )

    info = await client.async_get_reassign_info("61", PUPIL_UUID)

    assert graphql.operations() == ["CanReassignPlannedLesson"]
    assert graphql.calls[0]["variables"] == {"id": "61", "pupil_uuid": PUPIL_UUID}
    assert info.id == "61"
    assert info.starts_at == "2026-12-19 09:00:00"
    assert info.ends_at == "2026-12-19 09:45:00"
    assert info.can_reassign
    assert info.provider_selector == "pupil_subscription:151"


async def test_reassign_lesson(client: WeScoreClient, graphql: GraphQL) -> None:
    """A child is signed up again with a credit."""
    graphql.add(data({"plannedLessonReassign": RESULT}))

    lesson = await client.async_reassign_lesson(
        "61", PUPIL_UUID, "pupil_subscription:151"
    )

    assert graphql.operations() == ["PlannedLessonReassign"]
    assert graphql.calls[0]["variables"] == {
        "input": {
            "id": "61",
            "pupil_uuid": PUPIL_UUID,
            "provider_selector": "pupil_subscription:151",
        }
    }
    assert lesson.state == 1


async def test_reassign_lesson_invalid(client: WeScoreClient, graphql: GraphQL) -> None:
    """A missing credit is refused before anything is sent."""
    with pytest.raises(ValueError, match="provider_selector"):
        await client.async_reassign_lesson("61", PUPIL_UUID, "")

    assert graphql.calls == []


async def test_reschedule_lesson(client: WeScoreClient, graphql: GraphQL) -> None:
    """A child is booked into a slot with a credit."""
    graphql.add(data({"plannedLessonReschedule": RESULT}))

    lesson = await client.async_reschedule_lesson(
        PUPIL_UUID, "pupil_subscription:151", LessonSlot(SLOT)
    )

    assert graphql.operations() == ["PlannedLessonReschedule"]
    assert graphql.calls[0]["variables"] == {
        "input": {
            "pupil_uuid": PUPIL_UUID,
            "provider_selector": "pupil_subscription:151",
            "starts_at": "2026-12-23 10:00:00",
            "lesson_template_id": "181",
            "planned_lesson_id": "191",
        }
    }
    assert lesson.id == "61"


async def test_reschedule_lesson_without_planned_lesson(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A slot without a planned lesson sends no planned lesson."""
    graphql.add(data({"plannedLessonReschedule": RESULT}))

    await client.async_reschedule_lesson(
        PUPIL_UUID, "s:1", LessonSlot({**SLOT, "plannedLesson": None})
    )

    assert "planned_lesson_id" not in graphql.calls[0]["variables"]["input"]


@pytest.mark.parametrize(
    "slot",
    [
        {**SLOT, "lessonTemplate": None},
        {**SLOT, "starts_at": "tomorrow"},
        {**SLOT, "starts_at": None},
    ],
)
async def test_reschedule_lesson_invalid_slot(
    client: WeScoreClient, graphql: GraphQL, slot: dict[str, Any]
) -> None:
    """A slot that cannot be booked is refused before anything is sent."""
    with pytest.raises(ValueError, match="no weekly lesson or no valid start"):
        await client.async_reschedule_lesson(PUPIL_UUID, "s:1", LessonSlot(slot))

    assert graphql.calls == []


async def test_reschedule_lesson_missing_credit(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A missing credit is refused before anything is sent."""
    with pytest.raises(ValueError, match="provider_selector"):
        await client.async_reschedule_lesson(PUPIL_UUID, " ", LessonSlot(SLOT))

    assert graphql.calls == []


async def test_write_unexpected_response(
    client: WeScoreClient, graphql: GraphQL
) -> None:
    """A response without the lesson is an unexpected response."""
    graphql.add(data({"plannedLessonCancel": None}))

    with pytest.raises(WeScoreConnectionError):
        await client.async_report_absence("61", PUPIL_UUID, "Ziek")


def test_can_report_absence() -> None:
    """Signing off is offered within the window of the swim school."""
    config = ParentAppConfig(
        {"allowed_minutes_before_cancel": 120, "cancel_days_ahead": 7}
    )
    lesson = _lesson()  # starts 2026-12-19 09:00

    assert lesson.can_report_absence(config, datetime(2026, 12, 15, 9, 0))
    assert lesson.can_report_absence(config, datetime(2026, 12, 19, 6, 59))
    # Too close to the lesson.
    assert not lesson.can_report_absence(config, datetime(2026, 12, 19, 7, 0))
    # Too far ahead.
    assert not lesson.can_report_absence(config, datetime(2026, 12, 12, 8, 59))


def test_can_reassign() -> None:
    """Signing up again is offered until the minutes before the lesson."""
    config = ParentAppConfig({"allowed_minutes_before_reassign": 60})
    lesson = _lesson()

    assert lesson.can_reassign(config, datetime(2026, 12, 19, 7, 59))
    assert not lesson.can_reassign(config, datetime(2026, 12, 19, 8, 0))


@pytest.mark.parametrize(
    "lesson",
    [
        _lesson(blocked=True),
        _lesson(blocked=None),
        _lesson(state=0),
        PlannedLesson({**LESSON, "starts_at": None, "lesson_type": None}),
    ],
)
def test_no_changes_offered(lesson: PlannedLesson) -> None:
    """Lessons that parents cannot change are not offered."""
    config = ParentAppConfig({})
    now = datetime(2026, 12, 18, 9, 0)

    assert not lesson.can_report_absence(config, now)
    assert not lesson.can_reassign(config, now)


def test_blocks_parent_cancellation() -> None:
    """The flag of the lesson type is exposed, None if unknown."""
    assert _lesson(blocked=True).blocks_parent_cancellation is True
    assert _lesson(blocked=None).blocks_parent_cancellation is None
    assert PlannedLesson({"lesson_type": None}).blocks_parent_cancellation is None
