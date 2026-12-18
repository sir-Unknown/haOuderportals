"""Tests of the KOVnet childcare provider."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from custom_components.ouderportals.clients.kovnet import (
    Account,
    Chat,
    ChatMessage,
    KOVnetClient,
    Message,
    Newsletter,
    Profile,
    Schedule,
)
from custom_components.ouderportals.clients.times import TIME_ZONE
from custom_components.ouderportals.providers.kovnet import KOVnetProvider
from custom_components.ouderportals.providers.model import (
    ItemKind,
    MessageKind,
)

from .conftest import NOW, session, stub_client

PROFILE = {
    "children": [{"id": 71, "location_id": 31, "firstname": "Kind"}],
    "locations": [
        {"id": 31, "name": "De Test", "groups": [{"id": 61, "name": "Dolfijnen"}]}
    ],
    "contracts": [{"id": 81, "child_id": 71, "location_id": 31, "parents_id": 91}],
}
SCHEDULE = {
    "meta": {
        "closings": [
            {
                "group_id": 61,
                "dates": [
                    {"date": "2026-12-25", "start_time": "00:00", "end_time": "24:00"},
                    {"date": "2026-12-24", "start_time": "13:00", "end_time": "24:00"},
                ],
            },
            # The other groups of the location: not the child's.
            *(
                {"group_id": group_id, "dates": [{"date": "2026-12-25"}]}
                for group_id in (62, 63, 64, 65)
            ),
        ],
    },
    "workdays": [
        {
            "date": "2026-12-14",
            "occupations": [
                {
                    "contract_id": 81,
                    "group_id": 61,
                    "starttime_hours": 7,
                    "starttime_minutes": 30,
                    "endtime_hours": 24,
                    "endtime_minutes": 0,
                    "remarks": "Opa haalt op",
                    "cancelled": True,
                }
            ],
        },
        # Before the agenda.
        {
            "date": "2026-12-01",
            "occupations": [{"contract_id": 81, "starttime_hours": 8}],
        },
    ],
}
LINE = {
    "id": 7,
    "group_id": 61,
    "contract_id": 81,
    "text": "Goed gegeten",
    "sender_name": "Juf",
    "date": "2026-12-16T12:00:00.000+01:00",
}
CHAT = {
    "group_id": 61,
    "group_name": "Dolfijnen",
    "contract_id": 81,
    "last_message": LINE,
    "counters": {"total_messages": 20, "new_messages": 1},
}


def _provider(**results: Any) -> tuple[KOVnetProvider, Any]:
    provider = KOVnetProvider(
        session(), {"username": "ouder@example.com", "token": "t"}
    )
    defaults: dict[str, Any] = {
        "async_get_profile": Profile.from_api(PROFILE),
        "async_get_schedule": Schedule.from_api(SCHEDULE),
        "async_get_chats": [Chat.from_api(CHAT), Chat.from_api({"group_id": 62})],
        "async_get_messages": [
            Message.from_api(
                {
                    "id": 5,
                    "unique_id": "booking-5",
                    "type": "Booking",
                    "title": "Ruildag goedgekeurd",
                    "message": "<p>Uw ruildag is <b>goedgekeurd</b></p>",
                    "sent_at": "2026-12-17T09:00:00.000+01:00",
                }
            ),
            Message.from_api({"title": "Zonder id"}),
        ],
        "async_get_newsletters": [
            Newsletter.from_api(
                {
                    "id": 3,
                    "subject": "December",
                    "body": "<p>Fijne feestdagen</p>",
                    "sent_at": "2026-12-01T08:00:00.000+01:00",
                    "attachment": {
                        "file_name": "december.pdf",
                        "url": "https://app.kovnet.nl/files/december.pdf",
                    },
                }
            )
        ],
    }
    return provider, stub_client(provider, KOVnetClient, **(defaults | results))


async def test_agenda() -> None:
    """Care days and the closings of the child's group, each once.

    Closings of the other groups of the location are left out, like the app
    does.
    """
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    assert [(c.id, c.name) for c in snapshot.children] == [("71", "Kind")]
    months = [call.args for call in client.async_get_schedule.await_args_list]
    assert months == [(81, 2026, 12), (81, 2027, 1), (81, 2027, 2)]
    care, afternoon, day = snapshot.agenda
    assert (care.kind, care.summary, care.child_ids) == (
        ItemKind.CARE,
        "Opvang Dolfijnen",
        ("71",),
    )
    assert care.start == datetime(2026, 12, 14, 7, 30, tzinfo=TIME_ZONE)
    # Until 24:00: the next midnight.
    assert care.end == datetime(2026, 12, 15, tzinfo=TIME_ZONE)
    assert (care.description, care.cancelled) == ("Opa haalt op", True)
    assert (afternoon.kind, afternoon.start, afternoon.end) == (
        ItemKind.CLOSED,
        datetime(2026, 12, 24, 13, tzinfo=TIME_ZONE),
        datetime(2026, 12, 25, tzinfo=TIME_ZONE),
    )
    assert (day.summary, day.start, day.end) == (
        "Opvang gesloten",
        date(2026, 12, 25),
        date(2026, 12, 26),
    )
    assert day.uid == "closed-71-2026-12-25"


async def test_messages() -> None:
    """Messages, newsletters and the last message of each chat, newest first."""
    provider, _ = _provider()

    snapshot = await provider.async_update(NOW)

    message, chat, newsletter = snapshot.messages
    assert (message.uid, message.kind, message.text) == (
        "message-booking-5",
        MessageKind.MESSAGE,
        "Uw ruildag is goedgekeurd",
    )
    assert message.extra["type"] == "Booking"
    assert (chat.uid, chat.kind, chat.title, chat.sender) == (
        "chat-61-81",
        MessageKind.CHAT,
        "Dolfijnen",
        "Juf",
    )
    assert (chat.child_ids, chat.unread, chat.text) == (("71",), True, "Goed gegeten")
    assert (newsletter.title, newsletter.text) == ("December", "Fijne feestdagen")
    [attachment] = newsletter.attachments
    assert (attachment.id, attachment.name) == ("newsletter-3/0", "december.pdf")
    assert snapshot.counters == {"unread_chat_messages": 1}


async def test_whole_chat() -> None:
    """A chat reads with all its messages and photos."""
    lines = [
        ChatMessage.from_api(
            {**LINE, "date": "2026-12-16T08:00:00.000+01:00", "text": "Goedemorgen"}
        ),
        ChatMessage.from_api({**LINE, "photo": {"url": "https://example.com/p.jpg"}}),
    ]
    provider, client = _provider(async_get_chat_messages=lines)
    await provider.async_update(NOW)

    chat = await provider.async_get_message("chat-61-81")

    client.async_get_chat_messages.assert_awaited_once_with(61, 81)
    assert chat.text == (
        "16-12-2026 08:00 Juf:\nGoedemorgen\n\n16-12-2026 12:00 Juf:\nGoed gegeten"
    )
    assert [a.id for a in chat.attachments] == ["chat-61-81/1"]
    newsletter = await provider.async_get_message("newsletter-3")
    assert newsletter.text == "Fijne feestdagen"


async def test_login_with_code() -> None:
    """The e-mailed code signs in; the account is the parent account."""
    provider = KOVnetProvider(session(), {"username": "ouder@example.com"})
    auth = provider._auth
    auth.async_login = _fake_login(auth, user_id=900)  # type: ignore[method-assign]
    stub_client(provider, KOVnetClient, async_get_profile=Profile.from_api(PROFILE))

    account = await provider.async_login("123456")

    assert (account.id, account.title) == ("900", "KOVnet")
    assert provider.entry_data == {"token": "new", "user_id": 900}
    assert provider.account_choices == ()


def _fake_login(auth: Any, user_id: int) -> Any:
    async def login(code: str | None = None) -> None:
        assert code == "123456"
        auth._user_id = user_id
        auth._token = "new"  # noqa: S105

    return login


async def test_choose_account() -> None:
    """With several parent accounts, the flow can switch between them."""
    provider = KOVnetProvider(session(), {"username": "ouder@example.com"})
    auth = provider._auth
    auth._accounts = [
        Account.from_api(user)
        for user in (
            {"user_id": 1, "parent_user": False},
            {"user_id": 900, "parent_user": True, "organization": {"name": "Opvang"}},
            {"user_id": 901, "parent_user": True},
        )
    ]
    auth._tokens = {900: "t900", 901: "t901"}
    auth._user_id, auth._token = 900, "t900"
    stub_client(provider, KOVnetClient, async_get_profile=Profile.from_api(PROFILE))

    choices = [(a.id, a.title) for a in provider.account_choices]
    account = await provider.async_select_account("901")

    assert choices == [("900", "Opvang"), ("901", "901")]
    assert account.id == "901"
    assert provider.entry_data == {"token": "t901", "user_id": 901}


async def test_title_is_organization() -> None:
    """The account is named after its organization, without spaces around it."""
    provider = KOVnetProvider(
        session(), {"username": "ouder@example.com", "token": "t"}
    )
    auth = provider._auth
    auth._accounts = [
        Account.from_api(
            {
                "user_id": 900,
                "parent_user": True,
                "organization": {"name": " Sportcentrum Test "},
            }
        )
    ]
    auth._user_id = 900
    stub_client(provider, KOVnetClient, async_get_profile=Profile.from_api(PROFILE))

    account = await provider.async_login()

    assert (account.id, account.title) == ("900", "Sportcentrum Test")


def _care(day: str, hours: int, **extra: Any) -> dict[str, Any]:
    """Return a workday with one block of care of contract 81."""
    block = {
        "location_id": 31,
        "contract_id": 81,
        "group_id": 61,
        "starttime_hours": hours,
        "starttime_minutes": 30,
        "endtime_hours": hours + 5,
        "endtime_minutes": 0,
    }
    return {"date": day, "occupations": [block | extra]}


async def test_report_absence() -> None:
    """Each block of care in the period is signed off; cancelled ones not."""
    schedule = Schedule.from_api(
        {
            "meta": {"absent_request_allowed": True},
            "workdays": [
                _care("2026-12-21", 7),
                _care("2026-12-22", 7),
                _care("2026-12-22", 13, cancelled=True),
                _care("2026-12-23", 7),
            ],
        }
    )
    provider, client = _provider(async_get_schedule=schedule)

    uids = await provider.async_report_absence(
        "71", date(2026, 12, 21), date(2026, 12, 22), "Ziek"
    )

    assert uids == ["care-71-2026-12-21-0730", "care-71-2026-12-22-0730"]
    assert client.async_get_schedule.await_args.args == (81, 2026, 12)
    sent = [call.args for call in client.async_report_absence.await_args_list]
    assert [(c.id, c.parents_id, day, reason) for c, day, _, reason in sent] == [
        (81, 91, date(2026, 12, 21), "Ziek"),
        (81, 91, date(2026, 12, 22), "Ziek"),
    ]


@pytest.mark.parametrize(
    ("child_id", "workdays", "allowed", "error"),
    [
        ("72", [_care("2026-12-21", 7)], True, "Unknown child"),
        ("71", [_care("2026-12-28", 7)], True, "No care"),
        ("71", [_care("2026-12-21", 7)], False, "does not allow"),
    ],
)
async def test_report_absence_refused(
    child_id: str, workdays: list[dict[str, Any]], allowed: bool, error: str
) -> None:
    """Nothing is sent for another child, without care, or when not allowed."""
    schedule = Schedule.from_api(
        {"meta": {"absent_request_allowed": allowed}, "workdays": workdays}
    )
    provider, client = _provider(async_get_schedule=schedule)

    with pytest.raises(ValueError, match=error):
        await provider.async_report_absence(
            child_id, date(2026, 12, 21), date(2026, 12, 22), None
        )
    client.async_report_absence.assert_not_awaited()
