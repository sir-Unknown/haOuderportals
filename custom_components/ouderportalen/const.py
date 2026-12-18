"""Constants of the Ouderportalen integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from .providers.model import Service

DOMAIN: Final = "ouderportalen"

# The portal of a config entry.
CONF_SERVICE: Final = "service"

# How often a portal is read.
UPDATE_INTERVAL: Final = timedelta(minutes=15)

# The names of the portals, for devices and the config flow.
SERVICE_NAMES: Final[dict[Service, str]] = {
    Service.WESCORE: "WeScore",
    Service.KOVNET: "KOVnet",
    Service.OUDERPORTAAL: "Ouderportaal (Konnect)",
    Service.SOCIALSCHOOLS: "Social Schools",
    Service.SPOND: "Spond",
}
