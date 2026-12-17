"""Tests of the API calls and the models they return."""

from __future__ import annotations

from datetime import time
from typing import Any

from aresponses import ResponsesMockServer
import pytest

from pykovnet import KOVnetAuth, KOVnetClient, KOVnetConnectionError

from .conftest import LOCATION, add_api, json_handler, ok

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

    assert profile.contract_acceptance_needed is False
    user = profile.user
    assert user is not None
    assert (user.id, user.fullname, user.email) == (
        900,
        "Ouder Een",
        "parent@example.com",
    )
    assert (user.language, user.roles, user.use_2fa) == ("nl", ["parent"], True)

    [child] = profile.children
    assert (child.id, child.location_id, child.firstname) == (71, 31, "Kind")
    assert (child.normal_name, child.archive, child.gender) == ("Kind Een", False, "m")
    assert (child.months_old, child.date_of_birth) == (40, "2023-08-01")
    assert child.profile_photo_url == "https://example.com/p.jpg"
    assert child.profile_photo == {"tiny": "https://example.com/t.jpg"}

    [location] = profile.locations
    assert (location.id, location.name, location.short_name) == (
        31,
        "Kinderopvang De Test",
        "Test",
    )
    assert location.logo == "https://example.com/logo.png"
    assert location.features == ["daily_reports", "chats"]
    assert location.organization is not None
    assert (location.organization.id, location.organization.name) == (4, "Opvang Test")
    [group] = location.groups
    assert (group.id, group.location_id, group.name, group.archive) == (
        61,
        31,
        "Dolfijnen",
        False,
    )

    [contract] = profile.contracts
    assert (contract.id, contract.contract_number) == (81, "12345")
    assert (contract.location_id, contract.child_id) == (31, 71)
    assert (contract.start_date, contract.end_date, contract.date_signed) == (
        "2024-01-01",
        "2027-08-01",
        "2023-11-20",
    )
    assert (contract.state, contract.flex_contract, contract.archive) == (
        "accepted",
        False,
        False,
    )
    assert contract.preferred_group is not None
    assert contract.preferred_group.name == "Dolfijnen"


async def test_profile_keeps_only_exposed_fields(
    aresponses: ResponsesMockServer, client: KOVnetClient
) -> None:
    add_api(aresponses, "user/profile/", json_handler(ok(PROFILE)))

    profile = await client.async_get_profile()

    assert set(profile.raw_data) == {
        "user",
        "children",
        "locations",
        "contracts",
        "contract_acceptance_needed",
    }
    assert "company" not in profile.raw_data["user"]
    assert set(profile.raw_data["locations"][0]) == {
        "id",
        "name",
        "logo",
        "short_name",
        "features",
        "organization",
        "groups",
    }
    assert "place" not in profile.raw_data["locations"][0]["groups"][0]
    contract = profile.raw_data["contracts"][0]
    assert not {"parents_id", "pdf_link", "created_at"} & set(contract)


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
        "closed_weeks": [{"start_date": "2026-12-28", "end_date": "2027-01-01"}],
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
    assert schedule.timeblocks == {"1": ["07:00-13:00", "13:00-18:30"]}
    assert schedule.absent_request_allowed is True
    assert schedule.flex_contract is False
    assert "switch_weeks" not in schedule.raw_data["meta"]

    [closing] = schedule.closings
    assert closing.group_id == 61
    [day] = closing.dates
    assert (day.date, day.start_time, day.end_time) == ("2026-12-25", "00:00", "24:00")
    [week] = schedule.closed_weeks
    assert (week.start_date, week.end_date) == ("2026-12-28", "2027-01-01")

    [workday] = schedule.workdays
    assert (workday.date, workday.hours_bucket_available_hours) == ("2026-12-14", 0)
    [block] = workday.occupations
    assert (block.location_id, block.contract_id, block.group_id) == (31, 81, 61)
    assert (block.start_time, block.end_time) == (time(7, 30), time.max)
    assert (block.remarks, block.cancelled, block.moved) == (
        "Opa haalt op",
        False,
        True,
    )
    assert (block.authorized, block.on_waiting_list, block.flexoccupation) == (
        None,
        False,
        False,
    )
    assert "employees" not in block.raw_data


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
    assert message.sent_at == "2026-12-16T09:00:00.000+01:00"
    assert message.location is not None
    assert message.location.name == "Kinderopvang De Test"
    assert "registration_token" not in message.location.raw_data
    assert "extra_data" not in message.raw_data


CHAT = {
    "group_id": 61,
    "group_name": "Dolfijnen",
    "contract_id": 81,
    "contract_child_name": "Kind Een",
    "group_for_today": True,
    "can_chat_today": False,
    "location_id": 31,
    "location": LOCATION,
    "last_message": {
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
    },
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
    assert message.date == "2026-12-16T12:00:00.000+01:00"
    assert message.raw_data["photo"] == {"url": None}
    assert "user_id" not in message.raw_data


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
    assert result.sent_at == "2026-12-01T08:00:00.000+01:00"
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

    with pytest.raises(KOVnetConnectionError, match="Unexpected"):
        await call(client)
