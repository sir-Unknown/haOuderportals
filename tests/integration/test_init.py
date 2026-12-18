"""Tests of setting up an account and its entities."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from custom_components.ouderportals.clients.spond import SpondAuth
from custom_components.ouderportals.const import DOMAIN
from custom_components.ouderportals.providers.model import Message, MessageKind

from .conftest import Portal, snapshot

CALENDAR = "calendar.spond_agenda"


def _state(hass: HomeAssistant, entity_id: str) -> State:
    state = hass.states.get(entity_id)
    assert state is not None
    return state


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_and_unload(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """The account gets a calendar and sensors; a renewed token is stored."""
    await _setup(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["token"] == "token-1"  # noqa: S105
    assert portal.configs[0]["token"] == "token-0"  # noqa: S105
    entities = {
        e.unique_id: e.entity_id
        for e in er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    }
    assert entities == {
        "spond_900_agenda": CALENDAR,
        "spond_900_message": "event.spond_message",
        "spond_900_latest_message": "sensor.spond_latest_message",
        "spond_900_unread_updates": "sensor.spond_unread_updates",
        "spond_900_progress_c1": "sensor.spond_swimming_progress",
    }

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED  # type: ignore[comparison-overlap]


async def test_sensors(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Counters and the swimming progress of a child."""
    await _setup(hass, entry)

    assert _state(hass, "sensor.spond_unread_updates").state == "2"
    progress = _state(hass, "sensor.spond_swimming_progress")
    assert progress.state == "60"
    assert progress.attributes["unit_of_measurement"] == "%"
    assert progress.attributes["child"] == "Sam"
    assert progress.attributes["course"] == "A-diploma"
    assert progress.attributes["diplomas"] == ["Watergewenning"]
    assert progress.attributes["scores"] == {"Borstcrawl": 3}


async def test_latest_message(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """The newest message, also without any new ones since the start."""
    sent = dt_util.parse_datetime("2026-12-18T09:00:00+00:00")
    portal.updates = [
        replace(
            snapshot(),
            messages=(
                Message(
                    uid="newsletter-1",
                    kind=MessageKind.NEWSLETTER,
                    title="December",
                    text="Fijne feestdagen",
                    sender="Juf",
                    sent_at=sent,
                    child_ids=("c1",),
                    unread=True,
                ),
                Message(uid="update-1", kind=MessageKind.UPDATE, title=None, text=None),
            ),
        )
    ]
    await _setup(hass, entry)

    state = _state(hass, "sensor.spond_latest_message")
    assert state.state == "2026-12-18T09:00:00+00:00"
    assert {
        key: state.attributes[key]
        for key in ("kind", "uid", "title", "sender", "children", "text", "unread")
    } == {
        "kind": "newsletter",
        "uid": "newsletter-1",
        "title": "December",
        "sender": "Juf",
        "children": ["Sam"],
        "text": "Fijne feestdagen",
        "unread": True,
    }


async def test_no_messages(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Without messages the latest message is unknown."""
    await _setup(hass, entry)

    state = _state(hass, "sensor.spond_latest_message")
    assert state.state == "unknown"
    assert "uid" not in state.attributes


async def test_calendar(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Items with the names of the children; cancelled ones say so."""
    await _setup(hass, entry)

    state = _state(hass, CALENDAR)
    assert state.attributes["message"] == "Zwemles"
    now = dt_util.now()
    result: Any = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": CALENDAR, "start_date_time": now, "duration": {"days": 10}},
        blocking=True,
        return_response=True,
    )

    lesson, closed, moment = result[CALENDAR]["events"]
    assert lesson["summary"] == "Zwemles"
    assert lesson["description"] == "Sam\n\nBad 1"
    assert lesson["location"] == "Zwembad"
    assert closed["summary"] == "Afgelast: Gesloten"
    assert closed["start"] == (now.date() + timedelta(days=3)).isoformat()
    # A moment lasts a minute.
    start = datetime.fromisoformat(moment["start"])
    end = datetime.fromisoformat(moment["end"])
    assert end - start == timedelta(minutes=1)


async def test_calendar_includes_spond_scheduled_training(
    hass: HomeAssistant, entry: MockConfigEntry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recurring training from the scheduled feed appears in the calendar."""
    now = dt_util.now()
    start = now + timedelta(days=1)
    training = {
        "id": "training-1",
        "type": "RECURRING",
        "heading": "Teamtraining",
        "startTimestamp": start.isoformat(),
        "endTimestamp": (start + timedelta(hours=1)).isoformat(),
        "behalfOfIds": ["member-1"],
    }

    async def request(
        _auth: SpondAuth,
        method: str,
        path: str,
        *,
        params: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        assert method == "GET"
        if path == "sponds":
            return [training] if params and params.get("scheduled") == "true" else []
        assert path in {"activities/summary", "groups", "posts"}
        return []

    monkeypatch.setattr(SpondAuth, "request", request)
    await _setup(hass, entry)

    result: Any = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": CALENDAR, "start_date_time": now, "duration": {"days": 2}},
        blocking=True,
        return_response=True,
    )

    [event] = result[CALENDAR]["events"]
    assert event["summary"] == "Teamtraining"
    assert datetime.fromisoformat(event["start"]) == start


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (PortalConnectionError("down"), ConfigEntryState.SETUP_RETRY),
        (PortalApiError("refused"), ConfigEntryState.SETUP_RETRY),
        (PortalAuthError("rejected"), ConfigEntryState.SETUP_ERROR),
    ],
)
async def test_setup_errors(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
    error: Exception,
    state: ConfigEntryState,
) -> None:
    """A portal that fails is retried; a refused session asks to sign in."""
    portal.updates = [error]

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is state
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == (
        [SOURCE_REAUTH] if isinstance(error, PortalAuthError) else []
    )


async def test_update_failure(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Entities are unavailable while the portal fails, and recover."""
    portal.updates = [snapshot(), PortalConnectionError("down"), snapshot()]
    await _setup(hass, entry)

    for expected in (STATE_UNAVAILABLE, "2"):
        freezer.tick(entry.runtime_data.update_interval)
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        state = _state(hass, "sensor.spond_unread_updates")
        assert state.state == expected


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    portal: Portal,
    entry: MockConfigEntry,
) -> None:
    """Diagnostics show the shape of the data, without credentials or content."""
    await _setup(hass, entry)

    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert result == {
        "entry": {
            "service": "spond",
            "username": "**REDACTED**",
            "password": "**REDACTED**",
            "token": "**REDACTED**",
        },
        "last_update_success": True,
        "snapshot": {
            "children": 1,
            "agenda": {"lesson": 1, "closed": 1, "event": 1},
            "messages": {},
            "photos": 0,
            "progress": 1,
            "counters": {"unread_updates": 2},
        },
    }


async def test_brand_icon(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """Home Assistant serves the icon of the integration from brand/."""
    assert await async_setup_component(hass, "brands", {})
    client = await hass_client()

    for image in ("icon.png", "icon@2x.png", "dark_logo.png"):
        response = await client.get(f"/api/brands/integration/ouderportals/{image}")
        assert response.status == HTTPStatus.OK, image
        assert (await response.read()).startswith(b"\x89PNG"), image
