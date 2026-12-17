"""Tests for the models."""

from __future__ import annotations

from pykovnet import Chat, Child, Contract, ContractRoster, DailyReport, Location


def test_properties() -> None:
    """Fields are exposed in snake case, IDs sent as strings as integers."""
    location = Location({"id": "3", "name": "Location A"})
    child = Child(
        {"id": 11, "name": "Test Child", "nickname": "Tess", "date_of_birth": "2022"}
    )
    contract = Contract(
        {
            "id": 21,
            "child_id": 11,
            "start_date": "2026-01-01",
            "end_date": "2027-01-01",
            "calculation_date": "2026-02-01",
        }
    )
    chat = Chat(
        {
            "chat_key": "key1",
            "location": "Location A",
            "group": "Group 1",
            "child": "Test Child",
            "unread_count": 2,
            "is_today_group": True,
        }
    )

    assert (location.id, location.name) == (3, "Location A")
    assert (child.id, child.name, child.nickname, child.date_of_birth) == (
        11,
        "Test Child",
        "Tess",
        "2022",
    )
    assert (
        contract.child_id,
        contract.start_date,
        contract.end_date,
        contract.calculation_date,
    ) == (11, "2026-01-01", "2027-01-01", "2026-02-01")
    assert ContractRoster({"contract_id": "21"}).contract_id == 21
    assert DailyReport({"date": "2026-12-01"}).date == "2026-12-01"
    assert (
        chat.chat_key,
        chat.location,
        chat.group,
        chat.child,
        chat.unread_count,
        chat.is_today_group,
    ) == ("key1", "Location A", "Group 1", "Test Child", 2, True)


def test_missing_or_invalid_fields() -> None:
    """Missing fields and fields of the wrong type read as None."""
    chat = Chat({"unread_count": True, "is_today_group": "yes"})
    contract = Contract({"id": "abc", "child_id": 1.5, "end_date": None})

    assert Child({}).name is None
    assert (contract.id, contract.child_id, contract.end_date) == (None, None, None)
    assert (chat.chat_key, chat.unread_count, chat.is_today_group) == (
        None,
        None,
        None,
    )
