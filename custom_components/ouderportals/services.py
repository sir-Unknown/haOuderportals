"""Actions of the integration.

Read messages and booking options, report absence, respond to agenda items
and book.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import asdict
from datetime import date, datetime, time
from enum import StrEnum
from typing import Any, cast

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util
from homeassistant.util.json import JsonObjectType, JsonValueType
import probatio

from .clients.errors import PortalAuthError, PortalError
from .const import DOMAIN
from .coordinator import OuderportalsConfigEntry, OuderportalsCoordinator
from .media_source import media_content_id
from .providers.model import (
    AgendaItem,
    BookingOption,
    Message,
    MessageKind,
    NotSupportedError,
    UnknownItemError,
)

ATTR_ACCEPTED = "accepted"
ATTR_CHILD = "child"
ATTR_END_DATE = "end_date"
ATTR_KIND = "kind"
ATTR_OPTION_ID = "option_id"
ATTR_REASON = "reason"
ATTR_REMARKS = "remarks"
ATTR_START_DATE = "start_date"
ATTR_UID = "uid"

SERVICE_BOOK = "book"
SERVICE_GET_AGENDA = "get_agenda"
SERVICE_GET_BOOKING_OPTIONS = "get_booking_options"
SERVICE_GET_MESSAGE = "get_message"
SERVICE_GET_MESSAGES = "get_messages"
SERVICE_REPORT_ABSENCE = "report_absence"
SERVICE_RESPOND = "respond"

_ENTRY = {probatio.Required(ATTR_CONFIG_ENTRY_ID): cv.string}
_PERIOD = {
    probatio.Required(ATTR_START_DATE): cv.date,
    probatio.Optional(ATTR_END_DATE): cv.date,
}

SCHEMAS: dict[str, probatio.Schema] = {
    SERVICE_GET_AGENDA: probatio.Schema({**_ENTRY, **_PERIOD}),
    SERVICE_GET_MESSAGES: probatio.Schema(
        {
            **_ENTRY,
            probatio.Optional(ATTR_KIND): probatio.All(
                cv.ensure_list, [probatio.In([str(kind) for kind in MessageKind])]
            ),
        }
    ),
    SERVICE_GET_MESSAGE: probatio.Schema(
        {**_ENTRY, probatio.Required(ATTR_UID): cv.string}
    ),
    SERVICE_REPORT_ABSENCE: probatio.Schema(
        {
            **_ENTRY,
            probatio.Required(ATTR_CHILD): cv.string,
            **_PERIOD,
            probatio.Optional(ATTR_REASON): cv.string,
        }
    ),
    SERVICE_RESPOND: probatio.Schema(
        {
            **_ENTRY,
            probatio.Required(ATTR_UID): cv.string,
            probatio.Required(ATTR_CHILD): cv.string,
            probatio.Required(ATTR_ACCEPTED): cv.boolean,
        }
    ),
    SERVICE_GET_BOOKING_OPTIONS: probatio.Schema(
        {**_ENTRY, probatio.Required(ATTR_CHILD): cv.string, **_PERIOD}
    ),
    SERVICE_BOOK: probatio.Schema(
        {
            **_ENTRY,
            probatio.Required(ATTR_OPTION_ID): cv.string,
            probatio.Optional(ATTR_REMARKS): cv.string,
        }
    ),
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions of the integration."""
    handlers: dict[str, tuple[Callable[..., Awaitable[Any]], SupportsResponse]] = {
        SERVICE_GET_AGENDA: (_get_agenda, SupportsResponse.ONLY),
        SERVICE_GET_MESSAGES: (_get_messages, SupportsResponse.ONLY),
        SERVICE_GET_MESSAGE: (_get_message, SupportsResponse.ONLY),
        SERVICE_REPORT_ABSENCE: (_report_absence, SupportsResponse.OPTIONAL),
        SERVICE_RESPOND: (_respond, SupportsResponse.NONE),
        SERVICE_GET_BOOKING_OPTIONS: (_get_booking_options, SupportsResponse.ONLY),
        SERVICE_BOOK: (_book, SupportsResponse.OPTIONAL),
    }
    for name, (handler, supports) in handlers.items():
        hass.services.async_register(
            DOMAIN,
            name,
            _wrap(handler),
            schema=SCHEMAS[name],
            supports_response=supports,
        )


def _wrap(
    handler: Callable[[ServiceCall, OuderportalsCoordinator], Awaitable[Any]],
) -> Callable[[ServiceCall], Coroutine[Any, Any, ServiceResponse]]:
    """Run an action for its entry and turn errors into Home Assistant's."""

    async def run(call: ServiceCall) -> ServiceResponse:
        coordinator = _coordinator(call)
        try:
            response: ServiceResponse = await handler(call, coordinator)
        except UnknownItemError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_item",
                translation_placeholders={"item": str(err)},
            ) from err
        except NotSupportedError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="not_supported",
                translation_placeholders={"action": call.service},
            ) from err
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_request",
                translation_placeholders={"error": str(err)},
            ) from err
        except PortalAuthError as err:
            coordinator.config_entry.async_start_reauth(call.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except PortalError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            coordinator.async_store_session()
            await coordinator.async_store_state()
        return response

    return run


def _coordinator(call: ServiceCall) -> OuderportalsCoordinator:
    """Return the coordinator of the loaded entry the action is for."""
    entry_id = call.data[ATTR_CONFIG_ENTRY_ID]
    entry: OuderportalsConfigEntry | None = call.hass.config_entries.async_get_entry(
        entry_id
    )
    if entry is None or entry.domain != DOMAIN:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_entry",
            translation_placeholders={"entry_id": entry_id},
        )
    if entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"title": entry.title},
        )
    return entry.runtime_data


def _child_id(coordinator: OuderportalsCoordinator, value: str) -> str:
    """Return the ID of a child given by ID or by (first) name."""
    children = coordinator.data.children
    if any(child.id == value for child in children):
        return value
    wanted = value.strip().casefold()
    matches = [c for c in children if (c.name or "").strip().casefold() == wanted]
    if len(matches) != 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="unknown_child",
            translation_placeholders={
                "child": value,
                "children": ", ".join(c.name or c.id for c in children),
            },
        )
    return matches[0].id


def _period(call: ServiceCall) -> tuple[date, date]:
    start: date = call.data[ATTR_START_DATE]
    end: date = call.data.get(ATTR_END_DATE, start)
    if end < start:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="end_before_start"
        )
    return start, end


async def _get_agenda(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Return agenda items from the last update for an inclusive date range."""
    start, end = _period(call)
    first = dt_util.start_of_local_day(start)
    last = datetime.combine(end, time.max, first.tzinfo)
    return {
        "items": [
            {
                "uid": item.uid,
                "kind": str(item.kind),
                "summary": item.summary,
                "start": item.start.isoformat(),
                "end": item.end.isoformat(),
                "child_ids": list(item.child_ids),
                "description": item.description,
                "location": item.location,
                "cancelled": item.cancelled,
                "extra": _jsonable(dict(item.extra)),
            }
            for item in coordinator.data.agenda
            if _agenda_overlaps(item, first, last)
        ]
    }


def _agenda_overlaps(item: AgendaItem, first: datetime, last: datetime) -> bool:
    start = item.start
    if not isinstance(start, datetime):
        return start <= last.date() and item.end > first.date()
    return start <= last and (start >= first or item.end > first)


async def _get_messages(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Return the messages of the last update, newest first, as previews."""
    kinds = call.data.get(ATTR_KIND)
    return {
        "messages": [
            _message(coordinator, message)
            for message in coordinator.data.messages
            if kinds is None or str(message.kind) in kinds
        ]
    }


async def _get_message(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Return a message with its whole text."""
    message = await coordinator.provider.async_get_message(call.data[ATTR_UID])
    return _message(coordinator, message)


async def _report_absence(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Report a child absent; return the agenda items it applies to."""
    child_id = _child_id(coordinator, call.data[ATTR_CHILD])
    start, end = _period(call)
    uids = await coordinator.provider.async_report_absence(
        child_id, start, end, call.data.get(ATTR_REASON)
    )
    await coordinator.async_request_refresh()
    return {"items": cast(list[JsonValueType], uids)}


async def _respond(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Accept or decline an agenda item for a child."""
    child_id = _child_id(coordinator, call.data[ATTR_CHILD])
    await coordinator.provider.async_respond(
        call.data[ATTR_UID], child_id, accepted=call.data[ATTR_ACCEPTED]
    )
    await coordinator.async_request_refresh()
    return None


async def _get_booking_options(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Return what a child can be booked into."""
    child_id = _child_id(coordinator, call.data[ATTR_CHILD])
    start, end = _period(call)
    options = await coordinator.provider.async_get_booking_options(child_id, start, end)
    return {"options": [_option(option) for option in options]}


async def _book(
    call: ServiceCall, coordinator: OuderportalsCoordinator
) -> ServiceResponse:
    """Book an option of the last `get_booking_options`."""
    uids = await coordinator.provider.async_book(
        call.data[ATTR_OPTION_ID], call.data.get(ATTR_REMARKS)
    )
    await coordinator.async_request_refresh()
    return {"items": cast(list[JsonValueType], uids)}


def _message(coordinator: OuderportalsCoordinator, message: Message) -> JsonObjectType:
    names = {child.id: child.name for child in coordinator.data.children}
    entry_id = coordinator.config_entry.entry_id
    return cast(
        JsonObjectType,
        _jsonable(
            {
                **asdict(message),
                "children": [names.get(child_id) for child_id in message.child_ids],
                "attachments": [
                    {
                        **asdict(attachment),
                        "media_content_id": media_content_id(entry_id, attachment.id),
                    }
                    for attachment in message.attachments
                ],
            }
        ),
    )


def _option(option: BookingOption) -> JsonObjectType:
    return cast(JsonObjectType, _jsonable(asdict(option)))


def _jsonable(value: Any) -> Any:
    """Return a value with dates as ISO 8601 text and enums as their value."""
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, StrEnum):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value
