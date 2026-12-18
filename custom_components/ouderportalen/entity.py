"""The base of the entities of a portal account."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SERVICE, DOMAIN, SERVICE_NAMES
from .coordinator import OuderportalenCoordinator
from .providers.model import Service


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
