"""Tests of the API calls and the models they return."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from aiohttp import web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalConnectionError,
)
from custom_components.ouderportals.clients.kovnet import (
    ChildContract,
    KOVnetAuth,
    KOVnetClient,
    Occupation,
)

from .conftest import LOCATION, TOKEN, add_api, failed, json_handler, ok

CET = timezone(timedelta(hours=1))

GROUP = {
    "id": 61,
    "location_id": 31,
    "name": "Dolfijnen",
    "place": None,
    "archive": False,
}
PERSON = {
    "id": 1,
    "firstname": "Dokter",
    "lastname": "Test",
    "function": "Huisarts",
    "phone": None,
}

PROFILE = {
    "user": {
        "id": 900,
        "company": "Ouder",
        "fullname": "Ouder Een",
        "language": "nl",
        "transplan": False,
        "roles": ["parent"],
        "use_2fa": True,
        "use_custom_groups": False,
        "group_ids": [],
        "email": "parent@example.com",
    },
    "children": [
        {
            "id": 71,
            "location_id": 31,
            "firstname": "Kind",
            "normal_name": "Kind Een",
            "archive": False,
            "gender": "m",
            "months_old": 40,
            "date_of_birth": "2023-08-01",
            "profile_photo_url": "https://example.com/p.jpg",
            "profile_photo": {"tiny": "https://example.com/t.jpg", "native": None},
        }
    ],
    "locations": [
        {
            **LOCATION,
            "short_name": "Test",
            "features": ["daily_reports", "chats", 5],
            "registration_token": "secret-registration",
            "parent_request_weeks_limit": 6,
            "organization": {"id": 4, "name": "Opvang Test", "logo": None},
            "groups": [GROUP],
            "doctors": [PERSON],
            "dentists": [PERSON],
            "class_rooms": [{"id": 3, "name": "Groep 1"}],
        }
    ],
    "contracts": [
        {
            "id": 81,
            "contract_number": "12345",
            "location_id": 31,
            "child_id": 71,
            "parents_id": 91,
            "start_date": "2024-01-01",
            "end_date": "2027-08-01",
            "date_signed": "2023-11-20",
            "created_at": "2023-11-01T10:00:00.000+01:00",
            "preferred_sorted_groups": [61],
            "preferred_group": GROUP,
            "flex_contract": False,
            "state": "accepted",
            "pdf_link": "https://example.com/contract.pdf",
            "prefix": None,
            "archive": False,
        }
    ],
    "contract_acceptance_needed": False,
    "contract_waiting_acceptance": [],
    "contract_blocked_by_other_parent": None,
    "locations_for_extra_child": [LOCATION],
}


@pytest.fixture
def client(token_auth: KOVnetAuth) -> KOVnetClient:
    """Return a client with a stored token."""
    return KOVnetClient(token_auth)


async def test_profile(aresponses: ResponsesMockServer, client: KOVnetClient) -> None:
    add_api(aresponses, "user/profile/", json_handler(ok(PROFILE)))

    profile = await client.async_get_profile()

    [child] = profile.children
    assert (child.id, child.location_id, child.firstname) == (71, 31, "Kind")
    assert child.normal_name == "Kind Een"
    assert child.contract_ids == [81]

    [location] = profile.locations
    assert (location.id, location.name) == (31, "Kinderopvang De Test")
    [group] = location.groups
    assert (group.id, group.name) == (61, "Dolfijnen")


async def test_profile_keeps_only_exposed_fields(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    add_api(aresponses, "user/profile/", json_handler(ok(PROFILE)))

    profile = await client.async_get_profile()

    assert profile.raw_data == {
        "children": [
            {
                "id": 71,
                "location_id": 31,
                "firstname": "Kind",
                "normal_name": "Kind Een",
                "contracts": [{"id": 81, "location_id": 31, "parents_id": 91}],
            }
        ],
        "locations": [
            {
                "id": 31,
                "name": "Kinderopvang De Test",
                "groups": [{"id": 61, "name": "Dolfijnen"}],
            }
        ],
    }


CONTRACT = ChildContract({"id": 81, "location_id": 31, "parents_id": 91})
BLOCK = Occupation(
    {
        "location_id": 31,
        "contract_id": 81,
        "group_id": 61,
        "starttime_hours": 7,
        "starttime_minutes": 30,
        "endtime_hours": 13,
        "endtime_minutes": 0,
    }
)


async def test_report_absence(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    """A block is signed off with the request of the app."""
    calls = add_api(
        aresponses, "contracts/81/schedule", json_handler(ok(None)), method="POST"
    )

    await client.async_report_absence(CONTRACT, date(2027, 1, 5), BLOCK, "Ziek")

    assert calls[0]["json"] == {
        "contract_id": 81,
        "occupation": {
            "choice": "free",
            "group_id": 61,
            "flex_date": "05-01-2027",
            "day": "5",
            "month": "1",
            "year": "2027",
            "switch_date": "05-01-2027",
            "timeblock": "",
            "starttime_hours": "7",
            "starttime_minutes": "30",
            "endtime_hours": "13",
            "endtime_minutes": "0",
            "absence_reason": "Ziek",
            "remarks": "",
            "location_id": "31",
            "contract_id": "81",
            "parents_id": "91",
            "form_title": "Afmelding: ",
            "destroy": False,
        },
        "use_hours_bucket": False,
    }


async def test_report_absence_refused(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    add_api(
        aresponses,
        "contracts/81/schedule",
        json_handler(failed(9, "Te laat")),
        method="POST",
    )

    with pytest.raises(PortalApiError, match="Te laat"):
        await client.async_report_absence(CONTRACT, date(2027, 1, 5), BLOCK, None)


async def test_report_absence_incomplete(client: KOVnetClient) -> None:
    """Nothing is sent without the parent account or the times of the block."""
    without_parent = ChildContract({"id": 81, "location_id": 31})
    without_times = Occupation({"location_id": 31, "group_id": 61})

    with pytest.raises(ValueError, match="incomplete"):
        await client.async_report_absence(without_parent, date(2027, 1, 5), BLOCK)
    with pytest.raises(ValueError, match="incomplete"):
        await client.async_report_absence(CONTRACT, date(2027, 1, 5), without_times)


async def test_profile_contract_ids(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    contracts = [
        {"id": 81, "child_id": 71, "archive": False},
        {"id": 82, "child_id": 71, "archive": True},
        {"id": 83, "child_id": "71"},
        {"id": 84, "child_id": 72},
        {"id": None, "child_id": 71},
        {"id": 85},
        "invalid",
    ]
    children = [{"id": 71}, {"id": 72}, {"firstname": "Zonder id"}, "invalid"]
    body = {"children": children, "contracts": contracts}
    add_api(aresponses, "user/profile/", json_handler(ok(body)))

    profile = await client.async_get_profile()

    assert [child.contract_ids for child in profile.children] == [[81, 83], [84], []]


SCHEDULE = {
    "meta": {
        "timeblocks": {"1": ["07:00-13:00", "13:00-18:30"], "2": "invalid"},
        "closings": [
            {
                "group_id": 61,
                "dates": [
                    {"date": "2026-12-25", "start_time": "00:00", "end_time": "24:00"}
                ],
            }
        ],
        "switch_weeks": 4,
        "time_limit": 48,
        "weeks_limit": 6,
        "auto_accept_parents_request": 0,
        "absent_request_allowed": True,
        "flex_contract": False,
    },
    "workdays": [
        {
            "date": "2026-12-14",
            "hours_bucket_available_hours": 0,
            "occupations": [
                {
                    "location_id": 31,
                    "contract_id": 81,
                    "group_id": 61,
                    "starttime_hours": 7,
                    "starttime_minutes": 30,
                    "endtime_hours": 24,
                    "endtime_minutes": 0,
                    "remarks": "Opa haalt op",
                    "cancelled": False,
                    "moved": True,
                    "authorized": None,
                    "on_waiting_list": False,
                    "flexoccupation": False,
                    "employees": [{"name": "Juf"}],
                }
            ],
        }
    ],
}


async def test_schedule(aresponses: ResponsesMockServer, client: KOVnetClient) -> None:
    calls = add_api(aresponses, "contracts/81/schedule", json_handler(ok(SCHEDULE)))

    schedule = await client.async_get_schedule(81, 2026, 12)

    assert calls[0]["query"] == {"month": "12", "year": "2026"}
    assert set(schedule.raw_data["meta"]) == {"closings", "absent_request_allowed"}
    assert schedule.absent_request_allowed is True

    [closing] = schedule.closings
    assert closing.group_id == 61
    [day] = closing.dates
    assert (day.date, day.start_time, day.end_time) == (
        date(2026, 12, 25),
        time(0, 0),
        time.max,
    )

    [workday] = schedule.workdays
    assert workday.date == date(2026, 12, 14)
    assert set(workday.raw_data) == {"date", "occupations"}
    [block] = workday.occupations
    assert (block.location_id, block.contract_id, block.group_id) == (31, 81, 61)
    assert (block.start_time, block.end_time) == (time(7, 30), time.max)
    assert (block.remarks, block.cancelled, block.moved) == (
        "Opa haalt op",
        False,
        True,
    )
    assert (block.authorized, block.on_waiting_list) == (None, False)
    assert not {"employees", "flexoccupation"} & set(block.raw_data)


MESSAGE = {
    "id": 5,
    "unique_id": "chat-5",
    "type": "Chat",
    "title": "Nieuw bericht",
    "entity_id": 61,
    "message": "Er is een nieuw bericht",
    "location": {**LOCATION, "registration_token": "secret-registration"},
    "sent_at": "2026-12-16T09:00:00.000+01:00",
    "extra_data": {"x": 1},
}


async def test_messages(aresponses: ResponsesMockServer, client: KOVnetClient) -> None:
    add_api(aresponses, "messages/", json_handler(ok([MESSAGE, "skip"])))

    [message] = await client.async_get_messages()

    assert (message.id, message.unique_id, message.type) == (5, "chat-5", "Chat")
    assert (message.title, message.entity_id) == ("Nieuw bericht", 61)
    assert message.message == "Er is een nieuw bericht"
    assert message.sent_at == datetime(2026, 12, 16, 9, tzinfo=CET)
    assert message.location is not None
    assert message.location.raw_data == {"id": 31, "name": "Kinderopvang De Test"}
    assert "extra_data" not in message.raw_data


CHAT_MESSAGE: dict[str, Any] = {
    "id": 7,
    "group_id": 61,
    "user_id": 12,
    "contract_id": 81,
    "to_parent": True,
    "readed": False,
    "text": "Goed gegeten",
    "sender_name": "Juf",
    "date": "2026-12-16T12:00:00.000+01:00",
    "photo": {"url": None, "size": 3},
}
CHAT = {
    "group_id": 61,
    "group_name": "Dolfijnen",
    "contract_id": 81,
    "contract_child_name": "Kind Een",
    "group_for_today": True,
    "can_chat_today": False,
    "location_id": 31,
    "location": LOCATION,
    "last_message": CHAT_MESSAGE,
    "counters": {"total_messages": 20, "new_messages": 1},
}


async def test_chats(aresponses: ResponsesMockServer, client: KOVnetClient) -> None:
    add_api(aresponses, "chats/", json_handler(ok([CHAT])))

    [chat] = await client.async_get_chats()

    assert (chat.group_id, chat.group_name, chat.contract_id) == (61, "Dolfijnen", 81)
    assert chat.contract_child_name == "Kind Een"
    assert (chat.group_for_today, chat.can_chat_today, chat.location_id) == (
        True,
        False,
        31,
    )
    assert (chat.total_messages, chat.new_messages) == (20, 1)
    assert "location" not in chat.raw_data
    message = chat.last_message
    assert message is not None
    assert (message.id, message.group_id, message.contract_id) == (7, 61, 81)
    assert (message.to_parent, message.read, message.text) == (
        True,
        False,
        "Goed gegeten",
    )
    assert (message.sender_name, message.photo_url) == ("Juf", None)
    assert message.date == datetime(2026, 12, 16, 12, tzinfo=CET)
    assert message.raw_data["photo"] == {"url": None}
    assert "user_id" not in message.raw_data


async def test_chat_messages(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    calls = add_api(
        aresponses,
        "chats/messages",
        json_handler(ok([CHAT_MESSAGE, "junk"])),
    )

    [message] = await client.async_get_chat_messages(61, 81)

    assert calls[0]["query"] == {"group_id": "61", "contract_id": "81"}
    assert (message.id, message.text, message.read) == (7, "Goed gegeten", False)
    assert "user_id" not in message.raw_data


async def test_chat_messages_unexpected(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    add_api(aresponses, "chats/messages", json_handler(ok({})))

    with pytest.raises(PortalConnectionError):
        await client.async_get_chat_messages(61, 81)


async def test_newsletters(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    newsletter = {
        "id": 3,
        "location_id": 31,
        "subject": "December",
        "body": "<p>Fijne feestdagen</p>",
        "sent_at": "2026-12-01T08:00:00.000+01:00",
        "attachment": {"file_name": "december.pdf", "url": "https://example.com/d.pdf"},
    }
    add_api(aresponses, "newsletters/", json_handler(ok([newsletter])))

    [result] = await client.async_get_newsletters()

    assert (result.id, result.location_id, result.subject) == (3, 31, "December")
    assert result.body == "<p>Fijne feestdagen</p>"
    assert result.sent_at == datetime(2026, 12, 1, 8, tzinfo=CET)
    assert result.attachment_file_name == "december.pdf"
    assert result.attachment_url == "https://example.com/d.pdf"


@pytest.mark.parametrize(
    ("path", "body", "call"),
    [
        ("user/profile/", [], lambda c: c.async_get_profile()),
        ("contracts/1/schedule", None, lambda c: c.async_get_schedule(1, 2026, 1)),
        ("messages/", {}, lambda c: c.async_get_messages()),
        ("chats/", None, lambda c: c.async_get_chats()),
        ("newsletters/", "x", lambda c: c.async_get_newsletters()),
    ],
)
async def test_unexpected_body(
    aresponses: ResponsesMockServer,
    client: KOVnetClient,
    path: str,
    body: Any,
    call: Any,
) -> None:
    add_api(aresponses, path, json_handler(ok(body)))

    with pytest.raises(PortalConnectionError, match="Unexpected"):
        await call(client)


async def _record_media(
    aresponses: ResponsesMockServer, host: str, path: str
) -> list[dict[str, str]]:
    """Serve a file and record the headers of each request for it."""
    headers: list[dict[str, str]] = []

    async def handler(request: web.Request) -> web.StreamResponse:
        headers.append(dict(request.headers))
        return web.Response(body=b"%PDF", content_type="application/pdf")

    aresponses.add(host, path, "GET", handler)
    return headers


async def test_download_media_of_kovnet_sends_token(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    """A file of the KOVnet app is requested with the token."""
    headers = await _record_media(aresponses, "app.kovnet.nl", "/files/brief.pdf")

    content = await client.async_download_media("https://app.kovnet.nl/files/brief.pdf")

    assert content == b"%PDF"
    assert headers[0]["Authorization"] == f"Bearer {TOKEN}"


async def test_open_media_of_other_host_sends_no_token(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    """A file elsewhere, like a signed storage URL, gets no token."""
    headers = await _record_media(aresponses, "files.example.com", "/photo.jpg")

    async with client.async_open_media("https://files.example.com/photo.jpg") as stream:
        assert stream.content_type == "application/pdf"
        assert await stream.read() == b"%PDF"

    assert "Authorization" not in headers[0]


async def test_download_media_error(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    """A refused download is a connection error."""
    aresponses.add("files.example.com", "/gone.jpg", "GET", json_handler({}, 404))

    with pytest.raises(PortalConnectionError, match="returned 404"):
        await client.async_download_media("https://files.example.com/gone.jpg")
