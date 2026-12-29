"""Tests of the actions of the integration."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ouderportals.clients.errors import (
    PortalAuthError,
    PortalConnectionError,
)
from custom_components.ouderportals.const import DOMAIN
from custom_components.ouderportals.providers.model import (
    AgendaItem,
    Attachment,
    ItemKind,
    Message,
    MessageKind,
    NotSupportedError,
)

from .conftest import Portal, snapshot

SENT = dt_util.parse_datetime("2026-12-18T09:00:00+01:00")
MESSAGES = (
    Message(
        uid="newsletter-1",
        kind=MessageKind.NEWSLETTER,
        title="December",
        text="Fijne feestdagen",
        sent_at=SENT,
        child_ids=("c1",),
        attachments=(Attachment(id="a1", name="brief.pdf", content_type=None),),
    ),
    Message(uid="update-1", kind=MessageKind.UPDATE, title=None, text="Afgelast"),
)


@pytest.fixture
async def loaded(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the account, loaded with messages."""
    portal.updates = [replace(snapshot(), messages=MESSAGES)]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _call(
    hass: HomeAssistant, entry: MockConfigEntry, service: str, **data: Any
) -> Any:
    supports_response = service.startswith("get_") or service in (
        "report_absence",
        "book",
    )
    return await hass.services.async_call(
        DOMAIN,
        service,
        {"config_entry_id": entry.entry_id, **data},
        blocking=True,
        return_response=supports_response,
    )


async def test_get_agenda_without_calendar(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """Read the snapshot and decline one training without a calendar entity."""
    calendar = er.async_get(hass).async_get_or_create(
        "calendar",
        DOMAIN,
        "spond_900_agenda",
        config_entry=entry,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    day = date(2027, 1, 4)
    midnight = dt_util.start_of_local_day(day)
    training = AgendaItem(
        uid="spond-training",
        kind=ItemKind.ACTIVITY,
        summary="Training",
        start=midnight - timedelta(minutes=30),
        end=midnight + timedelta(minutes=30),
        child_ids=("c1",),
        location="Sportpark",
        extra={"match": {"type": "home", "team": "U8", "opponent": "HRC"}},
    )
    portal.updates = [
        replace(
            snapshot(),
            agenda=(
                AgendaItem(
                    uid="closed-1",
                    kind=ItemKind.CLOSED,
                    summary="Gesloten",
                    start=day - timedelta(days=1),
                    end=day,
                ),
                replace(training, uid="spond-earlier", end=midnight),
                training,
                replace(
                    training,
                    uid="spond-moment",
                    start=midnight,
                    end=midnight,
                ),
                AgendaItem(
                    uid="event-1",
                    kind=ItemKind.EVENT,
                    summary="Vrij",
                    start=day + timedelta(days=1),
                    end=day + timedelta(days=2),
                    cancelled=True,
                ),
            ),
        ),
        snapshot(),
    ]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(calendar.entity_id) is None

    result = await _call(hass, entry, "get_agenda", start_date="2027-01-04")
    selected, moment = result["items"]
    assert selected == {
        "uid": "spond-training",
        "kind": "activity",
        "summary": "Training",
        "start": training.start.isoformat(),
        "end": training.end.isoformat(),
        "child_ids": ["c1"],
        "description": None,
        "location": "Sportpark",
        "cancelled": False,
        "extra": {"match": {"type": "home", "team": "U8", "opponent": "HRC"}},
    }
    assert moment["uid"] == "spond-moment"
    assert moment["start"] == moment["end"]

    result = await _call(
        hass, entry, "get_agenda", start_date="2027-01-04", end_date="2027-01-05"
    )
    assert [item["uid"] for item in result["items"]] == [
        "spond-training",
        "spond-moment",
        "event-1",
    ]
    assert result["items"][-1]["start"] == "2027-01-05"
    assert result["items"][-1]["end"] == "2027-01-06"
    assert result["items"][-1]["cancelled"] is True

    assert not portal.calls
    await _call(
        hass,
        entry,
        "respond",
        uid=selected["uid"],
        child=selected["child_ids"][0],
        accepted=False,
    )
    assert portal.calls == [("respond", "spond-training", "c1", False)]


async def test_get_agenda_empty_and_reversed_period(
    hass: HomeAssistant, loaded: MockConfigEntry
) -> None:
    """An empty valid period is distinct from an invalid date range."""
    future = (dt_util.now().date() + timedelta(days=90)).isoformat()
    assert await _call(hass, loaded, "get_agenda", start_date=future) == {"items": []}

    with pytest.raises(ServiceValidationError) as err:
        await _call(
            hass, loaded, "get_agenda", start_date=future, end_date="2020-01-01"
        )
    assert err.value.translation_key == "end_before_start"


async def test_get_messages(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Messages as JSON, with the names of the children; filtered by kind."""
    result = await _call(hass, loaded, "get_messages")

    newsletter, update = result["messages"]
    assert newsletter == {
        "uid": "newsletter-1",
        "kind": "newsletter",
        "title": "December",
        "text": "Fijne feestdagen",
        "sender": None,
        "sent_at": "2026-12-18T09:00:00+01:00",
        "child_ids": ["c1"],
        "children": ["Sam"],
        "unread": None,
        "attachments": [
            {
                "id": "a1",
                "name": "brief.pdf",
                "content_type": None,
                "media_content_id": f"media-source://ouderportals/{loaded.entry_id}/a1",
            }
        ],
        "extra": {},
    }
    assert update["uid"] == "update-1"

    result = await _call(hass, loaded, "get_messages", kind=["update"])
    assert [m["uid"] for m in result["messages"]] == ["update-1"]


async def test_get_message(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """A message of the last update; an unknown one is refused."""
    result = await _call(hass, loaded, "get_message", uid="newsletter-1")
    assert result["text"] == "Fijne feestdagen"

    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, loaded, "get_message", uid="newsletter-9")
    assert err.value.translation_key == "unknown_item"


async def test_report_absence(
    hass: HomeAssistant, portal: Portal, loaded: MockConfigEntry
) -> None:
    """A child by name; the end defaults to the start."""
    result = await _call(
        hass,
        loaded,
        "report_absence",
        child=" sam ",
        start_date="2026-12-21",
        reason="Ziek",
    )

    assert result == {"items": ["lesson-1"]}
    day = date(2026, 12, 21)
    assert portal.calls == [("report_absence", "c1", day, day, "Ziek")]


@pytest.mark.parametrize(
    ("data", "key"),
    [
        ({"child": "Noor", "start_date": "2026-12-21"}, "unknown_child"),
        (
            {"child": "c1", "start_date": "2026-12-21", "end_date": "2026-12-20"},
            "end_before_start",
        ),
    ],
)
async def test_report_absence_invalid(
    hass: HomeAssistant,
    portal: Portal,
    loaded: MockConfigEntry,
    data: dict[str, Any],
    key: str,
) -> None:
    """An unknown child or a reversed period is refused before any request."""
    with pytest.raises(ServiceValidationError) as err:
        await _call(hass, loaded, "report_absence", **data)

    assert err.value.translation_key == key
    assert portal.calls == []


async def test_respond(
    hass: HomeAssistant, portal: Portal, loaded: MockConfigEntry
) -> None:
    """An agenda item is answered for a child."""
    await _call(hass, loaded, "respond", uid="spond-1", child="c1", accepted=False)

    assert portal.calls == [("respond", "spond-1", "c1", False)]


async def test_booking(
    hass: HomeAssistant, portal: Portal, loaded: MockConfigEntry
) -> None:
    """Options as JSON; one is booked with remarks, and only once."""
    result = await _call(
        hass, loaded, "get_booking_options", child="Sam", start_date="2026-12-21"
    )

    [option] = result["options"]
    assert option == {
        "id": "option-1",
        "kind": "makeup_lesson",
        "child_id": "c1",
        "summary": "Inhaalles",
        "start": "2026-12-21T10:00:00-08:00",
        "end": "2026-12-21T11:00:00-08:00",
        "extra": {"pool": "Bad 2"},
    }

    result = await _call(hass, loaded, "book", option_id="option-1", remarks="Graag")
    assert result == {"items": ["lesson-2"]}
    assert portal.calls[-1] == ("book", "option-1", "slot-1", "Graag")

    with pytest.raises(ServiceValidationError):
        await _call(hass, loaded, "book", option_id="option-1")


@pytest.mark.parametrize(
    ("error", "raised", "key"),
    [
        (ValueError("Lesson is full"), ServiceValidationError, "invalid_request"),
        (NotSupportedError(), ServiceValidationError, "not_supported"),
        (PortalConnectionError("down"), HomeAssistantError, "request_failed"),
        (PortalAuthError("rejected"), HomeAssistantError, "auth_failed"),
    ],
)
async def test_errors(
    hass: HomeAssistant,
    portal: Portal,
    loaded: MockConfigEntry,
    error: Exception,
    raised: type[HomeAssistantError],
    key: str,
) -> None:
    """Errors of the portal become Home Assistant errors.

    A refused session asks to sign in again.
    """
    portal.error = error

    with pytest.raises(raised) as err:
        await _call(hass, loaded, "respond", uid="spond-1", child="c1", accepted=True)

    assert type(err.value) is raised
    assert err.value.translation_key == key
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == (
        [SOURCE_REAUTH] if isinstance(error, PortalAuthError) else []
    )


async def test_entry_errors(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> None:
    """An unknown or unloaded account is refused."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)

    for entry_id, key in (
        ("nope", "unknown_entry"),
        (entry.entry_id, "entry_not_loaded"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                DOMAIN,
                "get_messages",
                {"config_entry_id": entry_id},
                blocking=True,
                return_response=True,
            )
        assert err.value.translation_key == key
