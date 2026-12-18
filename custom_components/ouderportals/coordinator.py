"""The coordinator that reads a portal account."""

from __future__ import annotations

from bisect import bisect_right
from datetime import UTC, datetime, timedelta
import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .clients.errors import PortalApiError, PortalAuthError, PortalConnectionError
from .const import DOMAIN, POLL_SCHEDULE
from .providers.model import Provider, Snapshot

_LOGGER = logging.getLogger(__name__)

# An update just before a start hour of the schedule counts as after it, so the
# start hour does not cause a second update right away.
_GRACE = timedelta(minutes=1)


def poll_interval(now: datetime) -> timedelta:
    """Return the time from an update at `now` (local time) to the next one.

    The interval of the part of `POLL_SCHEDULE` that `now` is in, but no later
    than the start of the next part.
    """
    moment = now + _GRACE
    # Before the first start hour, the last part (of the night before) runs.
    index = bisect_right([hour for hour, _ in POLL_SCHEDULE], moment.hour) - 1
    interval = POLL_SCHEDULE[index][1]
    next_hour = POLL_SCHEDULE[(index + 1) % len(POLL_SCHEDULE)][0]
    start = moment.replace(hour=next_hour, minute=0, second=0, microsecond=0)
    if start <= moment:
        start += timedelta(days=1)
    # In UTC, so a change to or from daylight saving time counts.
    return min(interval, start.astimezone(UTC) - now.astimezone(UTC))


type OuderportalsConfigEntry = ConfigEntry[OuderportalsCoordinator]


class OuderportalsCoordinator(DataUpdateCoordinator[Snapshot]):
    """Read the data of one portal account."""

    config_entry: OuderportalsConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: OuderportalsConfigEntry, provider: Provider
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=poll_interval(dt_util.now()),
        )
        self.provider = provider
        # The cached files of the account and their type, by file ID.
        self.media_cache: dict[str, tuple[Path, str]] = {}

    async def _async_update_data(self) -> Snapshot:
        """Read the portal; store a renewed token, also when the read fails."""
        now = dt_util.now()
        # The coordinator schedules the next update after this one.
        self.update_interval = poll_interval(now)
        try:
            return await self.provider.async_update(now)
        except PortalAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        except (PortalConnectionError, PortalApiError) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        finally:
            self.async_store_session()

    def async_store_session(self) -> None:
        """Store the token (and account) of the provider when it changed."""
        entry = self.config_entry
        data = {**entry.data, **self.provider.entry_data}
        if data != entry.data:
            self.hass.config_entries.async_update_entry(entry, data=data)
