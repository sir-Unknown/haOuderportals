"""Fixtures of the integration tests: a fake provider instead of a portal."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from unittest.mock import patch

from aiohttp import ClientSession
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ouderportals.const import CONF_SERVICE, DOMAIN
from custom_components.ouderportals.providers import PROVIDERS
from custom_components.ouderportals.providers.model import (
    CONF_TOKEN,
    Account,
    AgendaItem,
    BookingKind,
    BookingOption,
    Child,
    Download,
    ItemKind,
    Provider,
    Service,
    Snapshot,
    SwimProgress,
    UnknownItemError,
)

ACCOUNT = Account(id="900", title="Spond")
CONFIG = {
    CONF_SERVICE: "spond",
    CONF_USERNAME: "ouder@example.com",
    CONF_PASSWORD: "secret",
}


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Give each test its own config folder: the media cache writes to it."""
    return hass_tmp_config_dir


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
    # The writes and booking calls, and an error they raise if set.
    calls: list[tuple[Any, ...]] = field(default_factory=list)
    error: Exception | None = None
    # The files that can be downloaded, by file ID.
    files: dict[str, Download] = field(default_factory=dict)
    # What the provider read ahead, and what it got back after a restart.
    state: dict[str, Any] = field(default_factory=dict)
    restored: list[Mapping[str, Any]] = field(default_factory=list)
    # What reading ahead after an update stores, or the error it raises.
    read_ahead: dict[str, Any] | Exception = field(default_factory=dict)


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

    @property
    def stored_state(self) -> dict[str, Any]:
        """Return what the portal has as read ahead."""
        return dict(self.portal.state)

    def restore_state(self, state: Mapping[str, Any]) -> None:
        """Record what was given back."""
        self.portal.restored.append(state)

    async def async_read_ahead(self, now: datetime) -> None:
        """Add what the portal reads ahead to the state, or raise its error."""
        if isinstance(self.portal.read_ahead, Exception):
            raise self.portal.read_ahead
        self.portal.state |= self.portal.read_ahead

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

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Record the report."""
        self._record("report_absence", child_id, start, end, reason)
        return ["lesson-1"]

    async def async_respond(self, uid: str, child_id: str, *, accepted: bool) -> None:
        """Record the response."""
        self._record("respond", uid, child_id, accepted)

    async def _async_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[tuple[BookingOption, Any]]:
        self._record("options", child_id, start, end)
        option = BookingOption(
            id="option-1",
            kind=BookingKind.MAKEUP_LESSON,
            child_id=child_id,
            summary="Inhaalles",
            start=datetime.combine(start, time(10), dt_util.DEFAULT_TIME_ZONE),
            end=datetime.combine(start, time(11), dt_util.DEFAULT_TIME_ZONE),
            extra={"pool": "Bad 2"},
        )
        return [(option, "slot-1")]

    async def _async_book(
        self, option: BookingOption, payload: Any, remarks: str | None
    ) -> list[str]:
        self._record("book", option.id, payload, remarks)
        return ["lesson-2"]

    async def async_download(self, file_id: str) -> Download:
        """Return a file of the portal."""
        self._record("download", file_id)
        if (download := self.portal.files.get(file_id)) is None:
            raise UnknownItemError(file_id)
        return download

    def _record(self, *call: Any) -> None:
        self.portal.calls.append(call)
        if self.portal.error is not None:
            raise self.portal.error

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
        title="Spond",
        unique_id="spond_900",
        data={**CONFIG, CONF_TOKEN: "token-0"},
    )
    entry.add_to_hass(hass)
    return entry
