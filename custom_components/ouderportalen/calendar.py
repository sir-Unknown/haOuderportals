"""The agenda of a portal account as a calendar."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .coordinator import OuderportalenConfigEntry, OuderportalenCoordinator
from .entity import OuderportalenEntity
from .providers.model import AgendaItem, local_moment

# Read-only entities: the coordinator updates them all at once.
PARALLEL_UPDATES = 0

# The length of an item that is only a moment.
_MOMENT = timedelta(minutes=1)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OuderportalenConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the calendar of the account."""
    async_add_entities([OuderportalenCalendar(entry.runtime_data)])


class OuderportalenCalendar(OuderportalenEntity, CalendarEntity):
    """The lessons, care days, events, activities and absences of an account.

    It covers the period the portal is read for: a week back, two months ahead.
    """

    _attr_translation_key = "agenda"

    def __init__(self, coordinator: OuderportalenCoordinator) -> None:
        """Initialize the calendar."""
        super().__init__(coordinator, "agenda")

    @property
    def event(self) -> CalendarEvent | None:
        """Return the current or next item."""
        now = dt_util.now()
        return next(
            (
                self._event(item)
                for item in self.coordinator.data.agenda
                if local_moment(_end(item)) > now
            ),
            None,
        )

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return the items between two moments."""
        return [
            self._event(item)
            for item in self.coordinator.data.agenda
            if local_moment(item.start) < end_date
            and local_moment(_end(item)) > start_date
        ]

    def _event(self, item: AgendaItem) -> CalendarEvent:
        names = {child.id: child.name for child in self.coordinator.data.children}
        children = ", ".join(
            name for child_id in item.child_ids if (name := names.get(child_id))
        )
        description = "\n\n".join(part for part in (children, item.description) if part)
        return CalendarEvent(
            start=item.start,
            end=_end(item),
            summary=f"Afgelast: {item.summary}" if item.cancelled else item.summary,
            description=description or None,
            location=item.location,
            uid=item.uid,
        )


def _end(item: AgendaItem) -> datetime | date:
    """Return the end; an item of a moment lasts a minute, as HA needs a span."""
    if isinstance(item.end, datetime) and item.end <= item.start:
        return item.end + _MOMENT
    return item.end
