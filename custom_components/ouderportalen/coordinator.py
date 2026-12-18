"""The coordinator that reads a portal account."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .clients.errors import PortalApiError, PortalAuthError, PortalConnectionError
from .const import DOMAIN, UPDATE_INTERVAL
from .providers.model import Provider, Snapshot

_LOGGER = logging.getLogger(__name__)

type OuderportalenConfigEntry = ConfigEntry[OuderportalenCoordinator]


class OuderportalenCoordinator(DataUpdateCoordinator[Snapshot]):
    """Read the data of one portal account."""

    config_entry: OuderportalenConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: OuderportalenConfigEntry, provider: Provider
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.provider = provider
        # The cached files of the account and their type, by file ID.
        self.media_cache: dict[str, tuple[Path, str]] = {}

    async def _async_update_data(self) -> Snapshot:
        """Read the portal; store a renewed token, also when the read fails."""
        try:
            return await self.provider.async_update(dt_util.now())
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
