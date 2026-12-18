"""Sensors of a portal account: latest message, unread counts and progress."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import OuderportalsConfigEntry, OuderportalsCoordinator
from .entity import OuderportalsEntity, message_attributes
from .providers.model import Message, MessageKind, Service, SwimProgress

# Read-only entities: the coordinator updates them all at once.
PARALLEL_UPDATES = 0

_MESSAGE_SENSORS = (
    ("latest_group_post", (MessageKind.POST,), (Service.SOCIALSCHOOLS, Service.SPOND)),
    (
        "latest_newsletter",
        (MessageKind.NEWSLETTER,),
        (Service.KOVNET, Service.OUDERPORTAAL),
    ),
    (
        "latest_personal_conversation",
        (MessageKind.CONVERSATION, MessageKind.LOGBOOK),
        (Service.SOCIALSCHOOLS, Service.OUDERPORTAAL),
    ),
    ("latest_childcare_chat", (MessageKind.CHAT,), (Service.KOVNET,)),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OuderportalsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the latest messages, a sensor per unread count, and per swimmer."""
    coordinator = entry.runtime_data
    snapshot = coordinator.data
    names = {child.id: child.name for child in snapshot.children}
    entities: list[SensorEntity] = [LatestMessageSensor(coordinator)]
    entities += [
        LatestMessageSensor(coordinator, key, kinds)
        for key, kinds, services in _MESSAGE_SENSORS
        if coordinator.provider.service in services
    ]
    entities += [CounterSensor(coordinator, key) for key in snapshot.counters]
    entities += [
        ProgressSensor(coordinator, progress.child_id, names.get(progress.child_id))
        for progress in snapshot.progress
    ]
    async_add_entities(entities)


class LatestMessageSensor(OuderportalsEntity, SensorEntity):
    """When the newest message was sent, with the message as attributes."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    # The text and files are in the attributes for dashboards, not for history.
    _unrecorded_attributes = frozenset(
        {"text", "text_truncated", "attachments", "sender", "children"}
    )

    def __init__(
        self,
        coordinator: OuderportalsCoordinator,
        key: str = "latest_message",
        kinds: tuple[MessageKind, ...] = (),
    ) -> None:
        """Initialize the sensor for all messages or a subset of kinds."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._kinds = kinds

    @property
    def _message(self) -> Message | None:
        # Newest first; messages without a time come last.
        messages = self.coordinator.data.messages
        if not self._kinds:
            return messages[0] if messages else None
        return next(
            (message for message in messages if message.kind in self._kinds), None
        )

    @property
    def native_value(self) -> datetime | None:
        """Return when the newest message was sent."""
        message = self._message
        return message.sent_at if message else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the message: its kind, title, sender, text, children and files."""
        if (message := self._message) is None:
            return None
        return {
            "kind": str(message.kind),
            "unread": message.unread,
            **message_attributes(self.coordinator, message),
        }


class CounterSensor(OuderportalsEntity, SensorEntity):
    """An unread count the portal keeps, like new newsletters."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: OuderportalsCoordinator, key: str) -> None:
        """Initialize the sensor of a counter."""
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = key

    @property
    def native_value(self) -> int | None:
        """Return the count."""
        return self.coordinator.data.counters.get(self._key)


class ProgressSensor(OuderportalsEntity, SensorEntity):
    """The progress of a child in the current swimming course, in percent.

    The child is an attribute: names stay out of entity names and IDs.
    """

    _attr_translation_key = "progress"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, coordinator: OuderportalsCoordinator, child_id: str, name: str | None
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
