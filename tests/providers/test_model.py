"""Tests of the shared provider base."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest

from custom_components.ouderportalen.clients.times import TIME_ZONE
from custom_components.ouderportalen.providers.model import (
    Account,
    AgendaItem,
    ItemKind,
    Message,
    MessageKind,
    NotSupportedError,
    Provider,
    Service,
    Snapshot,
    UnknownItemError,
    newest_first,
    sort_agenda,
)

from .conftest import NOW, session


class _Provider(Provider):
    """A provider with one message that has an attachment."""

    service = Service.SPOND

    @property
    def token(self) -> str | None:
        return None

    async def async_login(self, code: str | None = None) -> Account:
        return Account(id="1", title="Test")

    async def _async_update(self, now: datetime) -> Snapshot:
        files = [
            self._attachment("m1/0", "https://files.example.com/a.pdf", "a.pdf", None),
            self._attachment("m1/1", None, "missing.pdf", None),
        ]
        return Snapshot(
            children=(),
            messages=(
                Message(
                    uid="m1",
                    kind=MessageKind.POST,
                    title="Post",
                    text="Tekst",
                    attachments=tuple(f for f in files if f),
                ),
            ),
        )


def _stream(content: bytes, content_type: str) -> Any:
    @asynccontextmanager
    async def open_media(url: str) -> AsyncIterator[Any]:
        stream = MagicMock(content_type=content_type)

        async def read() -> bytes:
            return content

        stream.read = read
        yield stream

    return open_media


async def test_messages_and_files_of_the_last_update() -> None:
    """Messages and files of the last update can be read and downloaded."""
    provider = _Provider(session(), {})
    provider._open_media = _stream(b"%PDF", "application/pdf")  # type: ignore[method-assign]

    snapshot = await provider.async_update(NOW)

    [message] = snapshot.messages
    assert [a.id for a in message.attachments] == ["m1/0"]
    assert await provider.async_get_message("m1") == message
    download = await provider.async_download("m1/0")
    assert (download.content, download.content_type, download.name) == (
        b"%PDF",
        "application/pdf",
        "a.pdf",
    )
    with pytest.raises(UnknownItemError):
        await provider.async_get_message("m2")
    with pytest.raises(UnknownItemError):
        await provider.async_download("m1/1")


async def test_base_offers_no_writes_or_downloads() -> None:
    """A portal without an action says so."""
    provider = _Provider(session(), {})
    await provider.async_update(NOW)

    with pytest.raises(NotSupportedError):
        await provider.async_report_absence(
            "c1", date(2026, 12, 21), date(2026, 12, 21), None
        )
    with pytest.raises(NotSupportedError):
        await provider.async_respond("x", "c1", accepted=True)
    with pytest.raises(NotSupportedError):
        await provider.async_download("m1/0")


def test_sort_agenda_puts_all_day_items_at_midnight() -> None:
    """An all-day item sorts at the local midnight of its day."""

    def item(uid: str, start: datetime | date) -> AgendaItem:
        return AgendaItem(
            uid=uid, kind=ItemKind.EVENT, summary=uid, start=start, end=start
        )

    morning = datetime(2026, 12, 21, 8, tzinfo=TIME_ZONE)
    items = [
        item("b", morning),
        item("a", date(2026, 12, 21)),
        item("c", morning - timedelta(days=1)),
    ]

    assert [i.uid for i in sort_agenda(items)] == ["c", "a", "b"]


def test_newest_first() -> None:
    """Newer messages first, messages without a time last."""

    def message(uid: str, sent_at: datetime | None) -> Message:
        return Message(
            uid=uid, kind=MessageKind.POST, title=None, text=None, sent_at=sent_at
        )

    messages = [
        message("old", NOW - timedelta(days=1)),
        message("none", None),
        message("new", NOW),
    ]

    assert [m.uid for m in newest_first(messages)] == ["new", "old", "none"]
