"""The base of the entities of a portal account."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SERVICE, DOMAIN, SERVICE_NAMES
from .coordinator import OuderportalenCoordinator
from .media_source import media_content_id
from .providers.model import Message, Service

# The length of the text in attributes; the `get_message` action has all of it.
TEXT_LENGTH = 1000


class OuderportalenEntity(CoordinatorEntity[OuderportalenCoordinator]):
    """An entity of a portal account; the account is a service device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: OuderportalenCoordinator, key: str) -> None:
        """Initialize the entity with a key unique within the account."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        assert entry.unique_id is not None
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.title,
            manufacturer=SERVICE_NAMES[Service(entry.data[CONF_SERVICE])],
            entry_type=DeviceEntryType.SERVICE,
        )


def message_attributes(
    coordinator: OuderportalenCoordinator, message: Message
) -> dict[str, Any]:
    """Return a message as attributes: its start of text, children and files."""
    names = {child.id: child.name for child in coordinator.data.children}
    entry_id = coordinator.config_entry.entry_id
    text = message.text or ""
    return {
        "uid": message.uid,
        "title": message.title,
        "sender": message.sender,
        "sent_at": message.sent_at.isoformat() if message.sent_at else None,
        "children": [
            name for child_id in message.child_ids if (name := names.get(child_id))
        ],
        "text": text[:TEXT_LENGTH] or None,
        "text_truncated": len(text) > TEXT_LENGTH,
        "attachments": [
            {
                "id": a.id,
                "name": a.name,
                "content_type": a.content_type,
                "media_content_id": media_content_id(entry_id, a.id),
            }
            for a in message.attachments
        ],
    }
