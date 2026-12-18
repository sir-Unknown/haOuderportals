"""Tests of how the models read missing and unexpected values."""

from __future__ import annotations

from datetime import time

from custom_components.ouderportals.clients.kovnet import (
    Chat,
    Child,
    Location,
    Newsletter,
    Occupation,
    Profile,
    Schedule,
)


def test_missing_fields_read_as_none() -> None:
    profile = Profile.from_api({})
    assert (profile.children, profile.locations) == ([], [])
    chat = Chat.from_api({})
    assert (chat.last_message, chat.total_messages, chat.new_messages) == (
        None,
        None,
        None,
    )
    newsletter = Newsletter.from_api({})
    assert (newsletter.attachment_file_name, newsletter.attachment_url) == (None, None)
    assert Location({}).groups == []
    assert Child({}).contract_ids == []
    contracts = [{"id": 1}, {"id": "2"}, {"id": "x"}, "invalid"]
    assert Child({"contracts": contracts}).contract_ids == [1, 2]
    schedule = Schedule.from_api({})
    assert (schedule.workdays, schedule.closings) == ([], [])
    assert schedule.absent_request_allowed is None


def test_ids_sent_as_strings() -> None:
    assert Child({"id": "71"}).id == 71
    assert Child({"location_id": "x"}).location_id is None
    assert Child({"id": True}).id is None
    assert Child({"id": 1.5}).id is None


def test_mistyped_nested_values_are_kept_and_read_as_none() -> None:
    profile = Profile.from_api({"user": {}, "children": "y", "contracts": []})
    assert profile.raw_data == {"children": "y"}
    assert profile.children == []


def test_times() -> None:
    def block(hours: object, minutes: object) -> Occupation:
        return Occupation({"starttime_hours": hours, "starttime_minutes": minutes})

    assert block(8, None).start_time == time(8)
    assert block(None, 30).start_time is None
    assert block(24, 0).start_time == time.max
    assert block(24, 30).start_time is None
    assert block(25, 0).start_time is None
