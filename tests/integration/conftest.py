"""Fixtures of the integration tests: a fake provider instead of a portal."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from unittest.mock import patch

from aiohttp import ClientSession
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ouderportalen.const import CONF_SERVICE, DOMAIN
from custom_components.ouderportalen.providers import PROVIDERS
from custom_components.ouderportalen.providers.model import (
    CONF_TOKEN,
    Account,
    AgendaItem,
    Child,
    ItemKind,
    Provider,
    Service,
    Snapshot,
    SwimProgress,
)

ACCOUNT = Account(id="900", title="Ouder Een")
CONFIG = {
    CONF_SERVICE: "spond",
    CONF_USERNAME: "ouder@example.com",
    CONF_PASSWORD: "secret",
}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@dataclass
class Portal:
    """What the fake provider answers; set by the tests."""

    # Results of `async_login`, one per call: an account or an exception.
    logins: list[Account | Exception] = field(default_factory=lambda: [ACCOUNT])
    choices: tuple[Account, ...] = ()
    # Results of `async_update`: a snapshot or an exception, the last repeats.
    updates: list[Snapshot | Exception] = field(default_factory=list)
    token: str | None = "token-1"  # noqa: S105
    codes: list[str | None] = field(default_factory=list)
    configs: list[Mapping[str, Any]] = field(default_factory=list)


class FakeProvider(Provider):
    """A provider that answers from `Portal`."""

    service = Service.SPOND
    portal: Portal

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Refuse an organization name with a space, like the clients."""
        if " " in config.get("school", ""):
            msg = "Invalid school"
            raise ValueError(msg)
        super().__init__(session, config)
        self.portal.configs.append(config)
        self._selected: Account | None = None

    @property
    def token(self) -> str | None:
        """Return the token of the portal."""
        return self.portal.token

    async def async_login(self, code: str | None = None) -> Account:
        """Return or raise the next login result."""
        self.portal.codes.append(code)
        result = self.portal.logins.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    @property
    def account_choices(self) -> tuple[Account, ...]:
        """Return the accounts to choose from, until one is chosen."""
        return () if self._selected else self.portal.choices

    async def async_select_account(self, account_id: str) -> Account:
        """Choose one of the accounts."""
        self._selected = next(a for a in self.portal.choices if a.id == account_id)
        return self._selected

    async def _async_update(self, now: datetime) -> Snapshot:
        result = (
            self.portal.updates.pop(0)
            if len(self.portal.updates) > 1
            else self.portal.updates[0]
        )
        if isinstance(result, Exception):
            raise result
        return result


def snapshot() -> Snapshot:
    """Return a snapshot around now."""
    now = dt_util.now().replace(microsecond=0)
    today = now.date()
    return Snapshot(
        children=(Child(id="c1", name="Sam"),),
        agenda=(
            AgendaItem(
                uid="lesson-1",
                kind=ItemKind.LESSON,
                summary="Zwemles",
                start=now + timedelta(hours=1),
                end=now + timedelta(hours=2),
                child_ids=("c1",),
                description="Bad 1",
                location="Zwembad",
            ),
            AgendaItem(
                uid="closed-1",
                kind=ItemKind.CLOSED,
                summary="Gesloten",
                start=today + timedelta(days=3),
                end=today + timedelta(days=4),
                cancelled=True,
            ),
            AgendaItem(
                uid="deadline-1",
                kind=ItemKind.EVENT,
                summary="Moment",
                start=now + timedelta(days=5),
                end=now + timedelta(days=5),
            ),
        ),
        progress=(
            SwimProgress(
                child_id="c1",
                course="A-diploma",
                progress=60,
                lessons_attended=12,
                lessons_cancelled=1,
                diplomas=("Watergewenning",),
                credits=2,
                scores={"Borstcrawl": 3},
            ),
        ),
        counters={"unread_updates": 2},
    )


@pytest.fixture
def portal() -> Generator[Portal]:
    """Replace every provider by the fake one, answering from a portal."""
    portal = Portal(updates=[snapshot()])
    FakeProvider.portal = portal
    with patch.dict(PROVIDERS, dict.fromkeys(Service, FakeProvider)):
        yield portal


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a stored Spond account."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Spond: Ouder Een",
        unique_id="spond_900",
        data={**CONFIG, CONF_TOKEN: "token-0"},
    )
    entry.add_to_hass(hass)
    return entry
