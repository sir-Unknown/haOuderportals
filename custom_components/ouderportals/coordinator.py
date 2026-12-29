"""The coordinator that reads a portal account."""

from __future__ import annotations

import asyncio
from bisect import bisect_right
from datetime import UTC, datetime, timedelta
import logging
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalError,
)
from .const import DOMAIN, POLL_SCHEDULE
from .providers.model import Provider, Snapshot

_LOGGER = logging.getLogger(__name__)

# An update just before a start hour of the schedule counts as after it, so the
# start hour does not cause a second update right away.
_GRACE = timedelta(minutes=1)
_STORAGE_VERSION = 1


def state_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of what the provider of an entry read ahead."""
    return Store(hass, _STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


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
        self._store = state_store(hass, entry.entry_id)
        self._stored_state: dict[str, Any] = {}
        self._read_ahead: asyncio.Task[None] | None = None
        # The type of error of the last reading ahead, if it failed.
        self.read_ahead_error: str | None = None

    async def async_load_state(self) -> None:
        """Give the provider what it read ahead before a restart."""
        if (state := await self._store.async_load()) is not None:
            self.provider.restore_state(state)
            self._stored_state = state

    async def _async_update_data(self) -> Snapshot:
        """Read the portal; store a renewed token, also when the read fails.

        After an update, the provider reads ahead in the background.
        """
        now = dt_util.now()
        # The coordinator schedules the next update after this one.
        self.update_interval = poll_interval(now)
        try:
            snapshot = await self.provider.async_update(now)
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
            await self.async_store_state()
        if self._read_ahead is None or self._read_ahead.done():
            self._read_ahead = self.config_entry.async_create_background_task(
                self.hass,
                self._async_read_ahead(now),
                f"{DOMAIN} read ahead {self.config_entry.title}",
            )
        return snapshot

    async def _async_read_ahead(self, now: datetime) -> None:
        """Let the provider read ahead; an error only shows in the diagnostics.

        What is not read ahead is read when asked for; the next update tries
        again. A failed sign-in also fails that update.
        """
        try:
            await self.provider.async_read_ahead(now)
        except PortalError as err:
            self.read_ahead_error = type(err).__name__
            _LOGGER.debug("Reading ahead failed: %s", err)
        else:
            self.read_ahead_error = None
        finally:
            self.async_store_session()
            await self.async_store_state()

    def async_store_session(self) -> None:
        """Store the token (and account) of the provider when it changed."""
        entry = self.config_entry
        data = {**entry.data, **self.provider.entry_data}
        if data != entry.data:
            self.hass.config_entries.async_update_entry(entry, data=data)

    async def async_store_state(self) -> None:
        """Store what the provider read ahead when it changed."""
        state = self.provider.stored_state
        if state != self._stored_state:
            await self._store.async_save(state)
            self._stored_state = state
