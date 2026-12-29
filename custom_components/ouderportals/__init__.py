"""Home Assistant integration for Dutch parent portals.

The clients of the portals live in `clients`, their shared shape in
`providers`; each config entry is one account of one portal.
"""

from __future__ import annotations

from pathlib import Path

from aiohttp import hdrs, web
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, add_extra_js_url
from homeassistant.components.http import HomeAssistantView
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import CONF_SERVICE, DOMAIN
from .coordinator import OuderportalsConfigEntry, OuderportalsCoordinator, state_store
from .media_source import MediaView, async_clear_cache
from .providers import PROVIDERS
from .providers.model import Service
from .services import async_setup_services

PLATFORMS = [Platform.CALENDAR, Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# The planner card for dashboards, served from the integration.
CARD_URL = f"/{DOMAIN}/planner-card.js"
CARD_PATH = Path(__file__).parent / "frontend" / "ouderportals-planner-card.js"


class CardView(HomeAssistantView):
    """Serve the planner card.

    Not as a static path: without a cache header a browser may keep using an
    old card after an update, so this makes it ask for a newer one every time.
    """

    url = CARD_URL
    name = f"{DOMAIN}:planner_card"
    # The browser loads modules without the token of the user.
    requires_auth = False

    async def get(self, request: web.Request) -> web.StreamResponse:
        """Return the card, or that the one the browser has is current."""
        return web.FileResponse(CARD_PATH, headers={hdrs.CACHE_CONTROL: "no-cache"})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions, the view of cached files and the planner card."""
    async_setup_services(hass)
    hass.http.register_view(MediaView(hass))
    hass.http.register_view(CardView())
    # Without the frontend (a headless install) there is no dashboard to load it.
    if DATA_EXTRA_MODULE_URL in hass.data:
        add_extra_js_url(hass, CARD_URL)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: OuderportalsConfigEntry
) -> bool:
    """Read the account and set up its entities."""
    # Files cached before a restart belong to an earlier update.
    await async_clear_cache(hass, entry.entry_id)
    # A session per account: the portals set cookies of the signed-in user.
    session = async_create_clientsession(hass)
    provider = PROVIDERS[Service(entry.data[CONF_SERVICE])](session, entry.data)
    coordinator = OuderportalsCoordinator(hass, entry, provider)
    await coordinator.async_load_state()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: OuderportalsConfigEntry
) -> bool:
    """Unload the entities of the account and remove its cached files."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await async_clear_cache(hass, entry.entry_id)
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: OuderportalsConfigEntry
) -> None:
    """Remove what the provider of the account read ahead."""
    await state_store(hass, entry.entry_id).async_remove()
