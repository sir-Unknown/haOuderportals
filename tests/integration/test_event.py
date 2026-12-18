"""Tests of the event that fires for new messages."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    mock_restore_cache_with_extra_data,
)

from custom_components.ouderportals.entity import TEXT_LENGTH
from custom_components.ouderportals.providers.model import (
    Attachment,
    Message,
    MessageKind,
    Snapshot,
    newest_first,
)

from .conftest import Portal, snapshot

EVENT = "event.spond_message"


def _message(uid: str, sent_at: datetime | None, **extra: object) -> Message:
    fields: dict[str, object] = {
        "kind": MessageKind.NEWSLETTER,
        "title": f"Titel {uid}",
        "text": "Tekst",
    }
    return Message(uid=uid, sent_at=sent_at, **(fields | extra))  # type: ignore[arg-type]


def _with(*messages: Message) -> Snapshot:
    """Return the snapshot with messages, newest first."""
    return replace(snapshot(), messages=tuple(newest_first(messages)))


async def _fired(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    portal: Portal,
    data: Snapshot,
    entry: MockConfigEntry,
) -> list[dict[str, object]]:
    """Run an update with `data`; return the attributes of each event."""
    portal.updates = [data]
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)
    interval = entry.runtime_data.update_interval
    assert interval is not None
    freezer.tick(interval)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    return [
        dict(change.data["new_state"].attributes)
        for change in changes
        if change.data["entity_id"] == EVENT
    ]


async def test_new_messages(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Messages of a new account do not fire; new and updated ones do."""
    now = dt_util.now()
    old = _message("old", now - timedelta(days=1))
    conversation = _message(
        "topic-1", now - timedelta(hours=2), kind=MessageKind.CONVERSATION
    )
    portal.updates = [_with(old, conversation)]
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).state == "unknown"  # type: ignore[union-attr]

    newsletter = _message(
        "newsletter-1",
        now,
        text="x" * (TEXT_LENGTH + 5),
        child_ids=("c1",),
        sender="Juf",
        attachments=(Attachment(id="a1", name="brief.pdf", content_type=None),),
    )
    answered = replace(conversation, sent_at=now - timedelta(minutes=5))
    fired = await _fired(hass, freezer, portal, _with(old, answered, newsletter), entry)

    # Oldest first: the answered conversation, then the newsletter.
    assert [(f["event_type"], f["uid"]) for f in fired] == [
        ("conversation", "topic-1"),
        ("newsletter", "newsletter-1"),
    ]
    last = fired[1]
    assert last["text"] == "x" * TEXT_LENGTH
    assert last["text_truncated"] is True
    assert last["children"] == ["Sam"]
    assert last["sender"] == "Juf"
    assert last["sent_at"] == now.isoformat()
    assert last["attachments"] == [
        {
            "id": "a1",
            "name": "brief.pdf",
            "content_type": None,
            "media_content_id": f"media-source://ouderportals/{entry.entry_id}/a1",
        }
    ]

    assert (
        await _fired(hass, freezer, portal, _with(old, answered, newsletter), entry)
        == []
    )


async def test_messages_while_stopped(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
) -> None:
    """At the start, messages newer than the last event fire."""
    now = dt_util.now()
    last = now - timedelta(hours=1)
    mock_restore_cache_with_extra_data(
        hass,
        (
            (
                State(EVENT, last.isoformat()),
                {
                    "last_event_type": "newsletter",
                    "last_event_attributes": {"sent_at": last.isoformat()},
                },
            ),
        ),
    )
    portal.updates = [
        _with(
            _message("before", last - timedelta(minutes=1)),
            _message("at", last),
            _message("after", now),
            _message("undated", None, kind=MessageKind.UPDATE),
        )
    ]
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    fired = [
        change.data["new_state"].attributes["uid"]
        for change in changes
        if change.data["entity_id"] == EVENT
        and "uid" in change.data["new_state"].attributes
    ]
    assert fired == ["after"]
