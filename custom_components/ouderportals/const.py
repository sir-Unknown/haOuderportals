"""Constants of the Ouderportals integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

from .providers.model import Service

DOMAIN: Final = "ouderportals"

# The portal of a config entry.
CONF_SERVICE: Final = "service"

# How often a portal is read, every day, in local time: from each start hour
# on, at the interval, until the next start hour (the last runs into the night).
POLL_SCHEDULE: Final = (
    (6, timedelta(minutes=15)),
    (18, timedelta(hours=1)),
    (22, timedelta(hours=2)),
)

# The names of the portals, for devices and the config flow.
SERVICE_NAMES: Final[dict[Service, str]] = {
    Service.WESCORE: "WeScore",
    Service.KOVNET: "KOVnet",
    Service.OUDERPORTAAL: "Ouderportaal (Konnect)",
    Service.SOCIALSCHOOLS: "Social Schools",
    Service.SPOND: "Spond",
}
