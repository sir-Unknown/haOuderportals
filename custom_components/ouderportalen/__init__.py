"""Home Assistant integration for Dutch parent portals.

The clients of the portals live in `clients`, their shared shape in
`providers`; each config entry is one account of one portal.
"""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import CONF_SERVICE, DOMAIN
from .coordinator import OuderportalenConfigEntry, OuderportalenCoordinator
from .media_source import MediaView, async_clear_cache
from .providers import PROVIDERS
from .providers.model import Service
from .services import async_setup_services

PLATFORMS = [Platform.CALENDAR, Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and the view of cached files."""
    async_setup_services(hass)
    hass.http.register_view(MediaView(hass))
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: OuderportalenConfigEntry
) -> bool:
    """Read the account and set up its entities."""
    # Files cached before a restart belong to an earlier update.
    await async_clear_cache(hass, entry.entry_id)
    # A session per account: the portals set cookies of the signed-in user.
    session = async_create_clientsession(hass)
    provider = PROVIDERS[Service(entry.data[CONF_SERVICE])](session, entry.data)
    coordinator = OuderportalenCoordinator(hass, entry, provider)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: OuderportalenConfigEntry
) -> bool:
    """Unload the entities of the account and remove its cached files."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await async_clear_cache(hass, entry.entry_id)
    return unloaded
