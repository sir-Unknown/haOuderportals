"""Tests of the Social Schools provider."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.ouderportals.clients.socialschools import (
    AbsenceReport,
    AbsenceReports,
    AbsenceReportType,
    CommunityPosts,
    Event,
    Inboxes,
    MeetingLocationType,
    MeetingSet,
    Messages,
    NotificationStats,
    SocialSchoolsClient,
    Topics,
    User,
)
from custom_components.ouderportals.providers.model import (
    BookingKind,
    ItemKind,
    MessageKind,
    UnknownItemError,
)
from custom_components.ouderportals.providers.socialschools import (
    SocialSchoolsProvider,
)

from .conftest import NOW, session, stub_client

CHILD = {"id": 13, "roleType": 3, "displayName": "Sam de Vries", "firstName": "Sam"}
USER = {
    "userProfileId": 5,
    "displayName": "Ouder Een",
    "roles": [
        {
            "id": 1,
            "type": 1,
            "school": {"id": 2, "name": "De School"},
            "connections": [CHILD, {"id": 40, "roleType": 2, "displayName": "Juf"}],
        },
        {"id": 9, "type": 2, "school": {"id": 3}},
    ],
}
EVENTS = [
    {
        "id": 1,
        "title": "Kerstviering",
        "description": "<p>Om <b>18:00</b> in de aula</p>",
        "start": "2026-12-23T17:00:00Z",
        "end": "2026-12-23T19:00:00Z",
        "allDay": False,
        "location": "Aula",
        "communities": [{"id": 7, "name": "Groep 5"}],
    },
    {
        "id": 2,
        "title": "Kerstvakantie",
        "start": "2026-12-28T00:00:00Z",
        "end": "2027-01-09T00:00:00Z",
        "allDay": True,
    },
    {"id": 3, "title": "Studiedag", "start": "2027-01-15T00:00:00Z", "allDay": True},
]
REPORT = {
    "id": 30,
    "type": {"id": 1, "description": "Ziek"},
    "start": "2026-12-18T00:00:00Z",
    "allDay": True,
    "studentIds": [13],
}
MEETINGS = [
    {
        "id": 50,
        "title": "Rapportgesprekken",
        "blocks": [
            {
                "id": 51,
                "timeslots": [
                    {
                        "id": 52,
                        "start": "2027-01-20T15:00:00Z",
                        "end": "2027-01-20T15:10:00Z",
                        "meetingId": 53,
                    },
                    {"id": 54, "start": "2027-01-20T15:10:00Z", "meetingId": None},
                ],
            }
        ],
        "meetings": [{"id": 53, "studentId": 13}],
    }
]
POSTS = {
    "values": [
        {
            "id": 100,
            "title": "Sportdag",
            "body": "<p>Neem gymschoenen mee</p>",
            "created": "2026-12-17T08:00:00Z",
            "author": {"id": 40, "displayName": "Juf"},
            "communities": [{"id": 7, "name": "Groep 5"}],
            "media": [
                {"fileName": "brief.pdf", "fullPath": "https://cdn.example.com/b.pdf"},
                {"fileName": "leeg.pdf", "fullPath": ""},
            ],
        }
    ]
}
TOPIC = {
    "id": "t1",
    "title": "Vraag over huiswerk",
    "unseenCount": 2,
    "latestMessage": {
        "id": "m2",
        "preview": "Dat is goed",
        "created": "2026-12-16T10:00:00Z",
        "createdBy": {"displayName": "Juf"},
    },
}


def _provider(**results: Any) -> tuple[SocialSchoolsProvider, Any]:
    provider = SocialSchoolsProvider(session(), {"token": "r"})
    defaults: dict[str, Any] = {
        "async_get_current_user": User.from_api(USER),
        "async_get_events": [Event.from_api(e) for e in EVENTS],
        "async_get_current_absence_reports": AbsenceReports.from_api(
            {"values": [REPORT]}
        ),
        "async_get_parent_meetings": [MeetingSet.from_api(m) for m in MEETINGS],
        "async_get_community_posts": CommunityPosts.from_api(POSTS),
        "async_get_inboxes": Inboxes.from_api(
            {"values": [{"id": 8}, {"id": 9, "archived": True}]}
        ),
        "async_get_topics": Topics.from_api({"values": [TOPIC]}),
        "async_get_notification_stats": NotificationStats.from_api(
            {"unseenCount": 3, "newPostCount": 1, "topicsUnseen": None}
        ),
    }
    return provider, stub_client(provider, SocialSchoolsClient, **(defaults | results))


async def test_login() -> None:
    """The account is the user profile."""
    provider, _ = _provider()

    account = await provider.async_login()

    assert (account.id, account.title) == ("5", "De School")


async def test_children_and_agenda() -> None:
    """Students of the parent roles; events, absences and booked meetings."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    assert [(c.id, c.name) for c in snapshot.children] == [("13", "Sam")]
    assert client.async_get_events.await_args.args[:2] == (1, 2)
    absence, party, holiday, studyday, meeting = snapshot.agenda
    assert (absence.kind, absence.summary, absence.child_ids) == (
        ItemKind.ABSENCE,
        "Afwezig: Ziek",
        ("13",),
    )
    assert (absence.start, absence.end, absence.extra["open_ended"]) == (
        date(2026, 12, 18),
        date(2026, 12, 19),
        True,
    )
    assert (party.summary, party.description, party.location) == (
        "Kerstviering",
        "Om 18:00 in de aula",
        "Aula",
    )
    assert party.start == datetime(2026, 12, 23, 17, tzinfo=UTC)
    assert party.extra["groups"] == ["Groep 5"]
    # All day: midnight UTC of the first day to the exclusive end.
    assert (holiday.start, holiday.end) == (date(2026, 12, 28), date(2027, 1, 9))
    assert (studyday.start, studyday.end) == (date(2027, 1, 15), date(2027, 1, 16))
    assert (meeting.kind, meeting.summary, meeting.child_ids) == (
        ItemKind.MEETING,
        "Rapportgesprekken",
        ("13",),
    )
    assert meeting.start == datetime(2027, 1, 20, 15, tzinfo=UTC)


async def test_messages() -> None:
    """Posts with their files, and conversations of the open inboxes."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    post, topic = snapshot.messages
    assert (post.uid, post.kind, post.text, post.sender) == (
        "post-100",
        MessageKind.POST,
        "Neem gymschoenen mee",
        "Juf",
    )
    assert [(a.id, a.name) for a in post.attachments] == [("post-100/0", "brief.pdf")]
    assert (topic.uid, topic.kind, topic.text, topic.unread) == (
        "topic-8-t1",
        MessageKind.CONVERSATION,
        "Dat is goed",
        True,
    )
    client.async_get_topics.assert_awaited_once_with(1, 2, 8, limit=10)
    assert snapshot.counters == {
        "unread_notifications": 3,
        "new_posts": 1,
        "unread_conversations": 0,
    }


async def test_whole_conversation() -> None:
    """A conversation reads with all its messages and files."""
    messages = Messages.from_api(
        {
            "values": [
                TOPIC["latestMessage"],
                {
                    "id": "m1",
                    "body": "<p>Mag het later?</p>",
                    "created": "2026-12-16T09:00:00Z",
                    "createdBy": {"displayName": "Ouder Een"},
                    "media": [{"fileName": "a.jpg", "fullPath": "https://cdn/a.jpg"}],
                },
            ]
        }
    )
    provider, client = _provider(async_get_topic_messages=messages)
    await provider.async_update(NOW)

    topic = await provider.async_get_message("topic-8-t1")

    client.async_get_topic_messages.assert_awaited_once_with(1, 2, 8, "t1", limit=50)
    assert topic.text == (
        "16-12-2026 10:00 Ouder Een:\nMag het later?\n\n"
        "16-12-2026 11:00 Juf:\nDat is goed"
    )
    assert [a.id for a in topic.attachments] == ["topic-8-t1/m1/0"]


TYPES = [
    AbsenceReportType.from_api({"id": 1, "description": "Ziek"}),
    AbsenceReportType.from_api({"id": 2, "description": "Bezoek arts"}),
]


async def test_report_absence() -> None:
    """The type of absence is the one the reason names."""
    provider, client = _provider(
        async_get_absence_report_types=TYPES,
        async_report_absence=AbsenceReport.from_api({"id": 31}),
    )
    await provider.async_update(NOW)

    done = await provider.async_report_absence(
        "13", date(2026, 12, 21), date(2026, 12, 22), "bezoek arts"
    )

    assert done == ["absence-31"]
    args = client.async_report_absence.await_args
    assert args.args == (1, 2, [13], TYPES[1], date(2026, 12, 21))
    assert args.kwargs == {"end": date(2026, 12, 22)}


async def test_report_absence_errors() -> None:
    """An unknown child or reason is refused, naming the reasons."""
    provider, client = _provider(async_get_absence_report_types=TYPES)
    await provider.async_update(NOW)

    with pytest.raises(ValueError, match="Unknown child"):
        await provider.async_report_absence("99", NOW.date(), NOW.date(), "Ziek")
    with pytest.raises(ValueError, match="Ziek, Bezoek arts"):
        await provider.async_report_absence("13", NOW.date(), NOW.date(), None)
    client.async_report_absence.assert_not_awaited()


def _round(**extra: Any) -> MeetingSet:
    """Return a round with a free slot in the period and one after it."""
    return MeetingSet.from_api(
        {
            "id": 60,
            "title": "Voortgangsgesprekken",
            "description": "<p>10 minuten</p>",
            "registerStart": "2026-12-01T00:00:00Z",
            "registerEnd": "2027-01-10T00:00:00Z",
            "blocks": [
                {
                    "id": 61,
                    "timeslots": [
                        {
                            "id": 62,
                            "start": "2027-01-12T15:00:00Z",
                            "end": "2027-01-12T15:10:00Z",
                            "available": True,
                        },
                        {"id": 63, "start": "2027-01-12T15:10:00Z", "available": False},
                        {"id": 64, "start": "2027-02-01T15:00:00Z", "available": True},
                    ],
                }
            ],
            "meetings": [{"id": 65, "studentId": 13}, {"id": 66, "studentId": 99}],
            **extra,
        }
    )


async def test_meeting_options(freezer: FrozenDateTimeFactory) -> None:
    """Free slots of open rounds with a meeting about the child are offered."""
    freezer.move_to(NOW)
    closed = _round(registerEnd="2026-12-10T00:00:00Z")
    provider, client = _provider(async_get_parent_meetings=[_round(), closed])
    await provider.async_update(NOW)

    [option] = await provider.async_get_booking_options(
        "13", date(2027, 1, 1), date(2027, 1, 31)
    )

    assert (option.id, option.kind, option.summary) == (
        "meeting-60-62",
        BookingKind.MEETING,
        "Voortgangsgesprekken",
    )
    assert (option.start, option.end) == (
        datetime(2027, 1, 12, 15, tzinfo=UTC),
        datetime(2027, 1, 12, 15, 10, tzinfo=UTC),
    )
    assert option.extra == {"description": "10 minuten"}

    assert await provider.async_book(option.id) == ["meeting-60-65"]
    args = client.async_book_parent_meeting.await_args
    assert args.args[:2] == (1, 2)
    assert (args.args[3].id, args.args[4].id) == (62, 65)
    assert args.kwargs == {"location_type": None}


async def test_meeting_options_location(freezer: FrozenDateTimeFactory) -> None:
    """Where parents choose, each slot is offered on premises and by video."""
    freezer.move_to(NOW)
    chosen = _round(meetingLocationType=int(MeetingLocationType.PARENTS_CHOOSE))
    provider, client = _provider(async_get_parent_meetings=[chosen])
    await provider.async_update(NOW)

    options = await provider.async_get_booking_options(
        "13", date(2027, 1, 1), date(2027, 1, 31)
    )

    assert [(o.id, o.summary) for o in options] == [
        ("meeting-60-62-school", "Voortgangsgesprekken (op school)"),
        ("meeting-60-62-video", "Voortgangsgesprekken (video)"),
    ]
    await provider.async_book("meeting-60-62-video")
    assert client.async_book_parent_meeting.await_args.kwargs == {
        "location_type": MeetingLocationType.VIDEO
    }


async def test_cancel_meeting() -> None:
    """Declining a booked meeting frees its time slot."""
    provider, client = _provider()
    await provider.async_update(NOW)

    await provider.async_respond("meeting-50-53", "13", accepted=False)

    [call] = client.async_cancel_parent_meeting.await_args_list
    assert call.args[:2] == (1, 2)
    assert call.args[3].id == 52


@pytest.mark.parametrize(
    ("uid", "child", "accepted", "error"),
    [
        ("meeting-50-53", "13", True, ValueError),
        ("meeting-50-99", "13", False, UnknownItemError),
        ("meeting-51-53", "13", False, UnknownItemError),
        ("absence-30", "13", False, UnknownItemError),
        ("meeting-50-53", "99", False, ValueError),
    ],
)
async def test_respond_errors(
    uid: str, child: str, accepted: bool, error: type[Exception]
) -> None:
    """Only a booked meeting of the child can be declined."""
    provider, client = _provider()
    await provider.async_update(NOW)

    with pytest.raises(error):
        await provider.async_respond(uid, child, accepted=accepted)
    client.async_cancel_parent_meeting.assert_not_awaited()
