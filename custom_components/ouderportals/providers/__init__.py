"""The providers: one portal account each, in the shape Home Assistant uses."""

from __future__ import annotations

from .kovnet import KOVnetProvider
from .model import Provider, Service
from .ouderportaal import OuderportaalProvider
from .socialschools import SocialSchoolsProvider
from .spond import SpondProvider
from .wescore import WeScoreProvider

PROVIDERS: dict[Service, type[Provider]] = {
    Service.WESCORE: WeScoreProvider,
    Service.KOVNET: KOVnetProvider,
    Service.OUDERPORTAAL: OuderportaalProvider,
    Service.SOCIALSCHOOLS: SocialSchoolsProvider,
    Service.SPOND: SpondProvider,
}
