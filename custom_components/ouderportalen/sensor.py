"""Sensors of a portal account: unread counts and swimming progress."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import OuderportalenConfigEntry, OuderportalenCoordinator
from .entity import OuderportalenEntity
from .providers.model import SwimProgress

# Read-only entities: the coordinator updates them all at once.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OuderportalenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a sensor per unread count of the portal and per swimming child."""
    coordinator = entry.runtime_data
    snapshot = coordinator.data
    names = {child.id: child.name for child in snapshot.children}
    entities: list[SensorEntity] = [
        CounterSensor(coordinator, key) for key in snapshot.counters
    ]
    entities += [
        ProgressSensor(coordinator, progress.child_id, names.get(progress.child_id))
        for progress in snapshot.progress
    ]
    async_add_entities(entities)


class CounterSensor(OuderportalenEntity, SensorEntity):
    """An unread count the portal keeps, like new newsletters."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: OuderportalenCoordinator, key: str) -> None:
        """Initialize the sensor of a counter."""
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = key

    @property
    def native_value(self) -> int | None:
        """Return the count."""
        return self.coordinator.data.counters.get(self._key)


class ProgressSensor(OuderportalenEntity, SensorEntity):
    """The progress of a child in the current swimming course, in percent.

    The child is an attribute: names stay out of entity names and IDs.
    """

    _attr_translation_key = "progress"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: OuderportalenCoordinator, child_id: str, name: str | None
    ) -> None:
        """Initialize the sensor of a child."""
        super().__init__(coordinator, f"progress_{child_id}")
        self._child_id = child_id
        self._child_name = name

    @property
    def _progress(self) -> SwimProgress | None:
        return next(
            (p for p in self.coordinator.data.progress if p.child_id == self._child_id),
            None,
        )

    @property
    def available(self) -> bool:
        """Return whether the child is still in the account."""
        return super().available and self._progress is not None

    @property
    def native_value(self) -> int | None:
        """Return the progress in percent."""
        progress = self._progress
        return progress.progress if progress else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the child, its course, lessons, diplomas, credits and scores."""
        if (progress := self._progress) is None:
            return None
        return {
            "child": self._child_name,
            "child_id": self._child_id,
            "course": progress.course,
            "lessons_attended": progress.lessons_attended,
            "lessons_cancelled": progress.lessons_cancelled,
            "diplomas": list(progress.diplomas),
            "credits": progress.credits,
            "scores": dict(progress.scores),
        }
