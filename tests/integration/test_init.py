"""Tests of setting up an account and its entities."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Any

from freezegun.api import FrozenDateTimeFactory
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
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

from custom_components.ouderportals import CARD_URL
from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from custom_components.ouderportals.clients.spond import SpondAuth
from custom_components.ouderportals.const import CONF_SERVICE, DOMAIN
from custom_components.ouderportals.providers.model import Message, MessageKind, Service

from .conftest import FakeProvider, Portal, snapshot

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
        "spond_900_latest_group_post": "sensor.spond_latest_group_post",
        "spond_900_unread_updates": "sensor.spond_unread_updates",
        "spond_900_progress_c1": "sensor.spond_swimming_progress",
    }

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED  # type: ignore[comparison-overlap]


async def test_read_ahead_is_stored(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    portal: Portal,
    entry: MockConfigEntry,
) -> None:
    """What the provider read ahead survives a restart, until the account goes."""
    key = f"{DOMAIN}.{entry.entry_id}"
    hass_storage[key] = {"version": 1, "key": key, "data": {"days": ["old"]}}
    portal.state = {"days": ["new"]}

    await _setup(hass, entry)

    assert portal.restored == [{"days": ["old"]}]
    assert hass_storage[key]["data"] == {"days": ["new"]}

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_read_ahead_in_the_background(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    hass_storage: dict[str, Any],
    portal: Portal,
    entry: MockConfigEntry,
) -> None:
    """After an update the provider reads ahead; it is stored, an error only shown."""
    portal.read_ahead = {"ahead": [1]}
    await _setup(hass, entry)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert hass_storage[f"{DOMAIN}.{entry.entry_id}"]["data"] == {"ahead": [1]}

    portal.read_ahead = PortalConnectionError("down")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.runtime_data.last_update_success
    result = await get_diagnostics_for_config_entry(hass, hass_client, entry)
    assert result["read_ahead"] == {"error": "PortalConnectionError"}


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


@pytest.mark.parametrize(
    ("service", "expected"),
    [
        (
            Service.SOCIALSCHOOLS,
            {
                "group_post": MessageKind.POST,
                "personal_conversation": MessageKind.CONVERSATION,
            },
        ),
        (
            Service.OUDERPORTAAL,
            {
                "newsletter": MessageKind.NEWSLETTER,
                "personal_conversation": MessageKind.LOGBOOK,
            },
        ),
        (
            Service.KOVNET,
            {"newsletter": MessageKind.NEWSLETTER, "childcare_chat": MessageKind.CHAT},
        ),
        (Service.SPOND, {"group_post": MessageKind.POST}),
        (Service.WESCORE, {}),
    ],
)
async def test_message_categories(
    hass: HomeAssistant,
    portal: Portal,
    entry: MockConfigEntry,
    monkeypatch: pytest.MonkeyPatch,
    service: Service,
    expected: dict[str, MessageKind],
) -> None:
    """Each applicable sensor follows its own feed, not the newest overall."""
    monkeypatch.setattr(FakeProvider, "service", service)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_SERVICE: service.value}
    )
    now = dt_util.utcnow().replace(microsecond=0)
    kinds = (MessageKind.MESSAGE, *expected.values())
    messages = tuple(
        Message(
            uid=f"{kind}-1",
            kind=kind,
            title=f"Title {kind}",
            text=f"Text {kind}",
            sent_at=now - timedelta(minutes=index),
        )
        for index, kind in enumerate(kinds)
    )
    portal.updates = [
        replace(snapshot(), messages=messages[:1]),
        replace(snapshot(), messages=messages),
    ]
    await _setup(hass, entry)

    for category in (
        "group_post",
        "newsletter",
        "personal_conversation",
        "childcare_chat",
    ):
        entity_id = f"sensor.spond_latest_{category}"
        if category in expected:
            assert _state(hass, entity_id).state == STATE_UNKNOWN
        else:
            assert hass.states.get(entity_id) is None

    await entry.runtime_data.async_refresh()

    assert _state(hass, "sensor.spond_latest_message").attributes["uid"] == "message-1"
    for category, kind in expected.items():
        state = _state(hass, f"sensor.spond_latest_{category}")
        assert state.attributes["uid"] == f"{kind}-1"
        assert state.attributes["kind"] == kind.value
        assert state.attributes["text"] == f"Text {kind}"
        assert datetime.fromisoformat(state.state) == next(
            message.sent_at for message in messages if message.kind is kind
        )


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
        if path == "posts":
            if params is None or params.get("type") != "PLAIN":
                raise PortalConnectionError("Spond returned 400 for GET posts")
            return [
                {
                    "id": "post-1",
                    "type": "PLAIN",
                    "timestamp": now.isoformat(),
                    "title": "Neem je bidon mee",
                }
            ]
        assert path in {"activities/summary", "groups"}
        return []

    monkeypatch.setattr(SpondAuth, "request", request)
    await _setup(hass, entry)
    post = _state(hass, "sensor.spond_latest_group_post")
    assert post.attributes["title"] == "Neem je bidon mee"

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
        "read_ahead": {"error": None},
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


async def test_planner_card_is_served_and_loaded(
    hass: HomeAssistant, hass_client: ClientSessionGenerator
) -> None:
    """The planner card is served by the integration and loaded by dashboards."""
    urls = UrlManager(lambda *_: None, [])
    hass.data[DATA_EXTRA_MODULE_URL] = urls

    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_client()

    response = await client.get(CARD_URL)
    assert response.status == HTTPStatus.OK
    assert response.content_type == "text/javascript"
    assert CARD_URL in urls.urls

    # A browser asks again on every load, and only downloads a changed card.
    assert response.headers["Cache-Control"] == "no-cache"
    current = await client.get(
        CARD_URL, headers={"If-None-Match": response.headers["ETag"]}
    )
    assert current.status == HTTPStatus.NOT_MODIFIED
