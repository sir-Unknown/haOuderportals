"""Diagnostics of a portal account, without personal data."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import OuderportalsConfigEntry
from .providers.model import CONF_TOKEN

# The children, messages and agenda are personal: only their shape is shown.
TO_REDACT = {CONF_USERNAME, CONF_PASSWORD, CONF_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OuderportalsConfigEntry
) -> dict[str, Any]:
    """Return the config and the shape of the last update."""
    coordinator = entry.runtime_data
    snapshot = coordinator.data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "snapshot": {
            "children": len(snapshot.children),
            "agenda": dict(Counter(str(item.kind) for item in snapshot.agenda)),
            "messages": dict(Counter(str(m.kind) for m in snapshot.messages)),
            "photos": len(snapshot.photos),
            "progress": len(snapshot.progress),
            "counters": dict(snapshot.counters),
        },
        "read_ahead": {
            "error": coordinator.read_ahead_error,
            **coordinator.provider.diagnostics,
        },
    }
