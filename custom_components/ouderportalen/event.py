"""An event entity that fires for each new message of a portal account."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import OuderportalenConfigEntry, OuderportalenCoordinator
from .entity import OuderportalenEntity, message_attributes
from .providers.model import MessageKind

# Read-only entities: the coordinator updates them all at once.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OuderportalenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the message event of the account."""
    async_add_entities([MessageEvent(entry.runtime_data)])


class MessageEvent(OuderportalenEntity, EventEntity):
    """Fires for a new message, newsletter, post or update, oldest first.

    A conversation that gets a new message fires again. Messages that came in
    while Home Assistant was stopped fire at the start; when the account is
    new, the messages it already has do not.
    """

    _attr_translation_key = "message"

    def __init__(self, coordinator: OuderportalenCoordinator) -> None:
        """Initialize the event."""
        super().__init__(coordinator, "message")
        self._attr_event_types = [str(kind) for kind in MessageKind]
        # The time of each message of the last snapshot, by UID.
        self._seen: dict[str, datetime | None] = {}

    async def async_added_to_hass(self) -> None:
        """Fire for the messages newer than the last one fired before."""
        await super().async_added_to_hass()
        last = await self.async_get_last_event_data()
        sent_at = (last.last_event_attributes or {}).get("sent_at") if last else None
        since = dt_util.parse_datetime(sent_at) if isinstance(sent_at, str) else None
        messages = self.coordinator.data.messages
        if since is None:
            self._seen = {m.uid: m.sent_at for m in messages}
        else:
            self._seen = {
                m.uid: m.sent_at
                for m in messages
                if m.sent_at is None or m.sent_at <= since
            }
            self._fire_new()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Fire for the new messages of the update."""
        self._fire_new()
        super()._handle_coordinator_update()

    def _fire_new(self) -> None:
        new = [
            message
            for message in reversed(self.coordinator.data.messages)
            if message.uid not in self._seen
            or (
                message.sent_at is not None
                and (seen := self._seen[message.uid]) is not None
                and message.sent_at > seen
            )
        ]
        # Each event is a state of its own, so automations see all of them.
        for message in new:
            self._trigger_event(
                str(message.kind), message_attributes(self.coordinator, message)
            )
            self.async_write_ha_state()
        # Only the messages of the snapshot: the rest left the period it covers.
        self._seen = {m.uid: m.sent_at for m in self.coordinator.data.messages}
