"""Tests of the photos, videos and attachments as a media source."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from http import HTTPStatus

from homeassistant.components import media_source
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ouderportalen.clients.errors import PortalConnectionError
from custom_components.ouderportalen.clients.times import TIME_ZONE
from custom_components.ouderportalen.media_source import cache_dir
from custom_components.ouderportalen.providers.model import (
    Attachment,
    Download,
    Message,
    MessageKind,
    Photo,
)

from .conftest import Portal, snapshot

PREFIX = "media-source://ouderportalen"
PDF = Download(content=b"%PDF", content_type="application/pdf", name="brief.pdf")


@pytest.fixture
async def loaded(
    hass: HomeAssistant, portal: Portal, entry: MockConfigEntry
) -> MockConfigEntry:
    """Return the account, loaded with a photo, a video and an attachment."""
    portal.updates = [
        replace(
            snapshot(),
            photos=(
                Photo(
                    id="photo-1",
                    title=None,
                    taken_at=datetime(2026, 12, 17, 10, tzinfo=TIME_ZONE),
                    is_video=False,
                ),
                Photo(id="photo-2", title="Dansen", taken_at=None, is_video=True),
            ),
            messages=(
                Message(
                    uid="post-1",
                    kind=MessageKind.POST,
                    title="Sportdag",
                    text=None,
                    attachments=(
                        Attachment(id="post-1/0", name="brief.pdf", content_type=None),
                    ),
                ),
            ),
        )
    ]
    portal.files = {"post-1/0": PDF}
    assert await async_setup_component(hass, "media_source", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_browse(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    """Accounts, then photos and attachments."""
    root = await media_source.async_browse_media(hass, "media-source://ouderportalen")
    assert [(c.media_content_id, c.title) for c in root.children or []] == [
        (f"{PREFIX}/{loaded.entry_id}", "Spond: Ouder Een")
    ]

    account = await media_source.async_browse_media(
        hass, f"media-source://ouderportalen/{loaded.entry_id}"
    )
    assert [c.title for c in account.children or []] == ["Foto's", "Bijlagen"]

    photos = await media_source.async_browse_media(
        hass, f"media-source://ouderportalen/{loaded.entry_id}~photos"
    )
    assert [
        (c.media_content_id, c.title, c.media_class, c.media_content_type)
        for c in photos.children or []
    ] == [
        (
            f"{PREFIX}/{loaded.entry_id}/photo-1",
            "17-12-2026 10:00",
            "image",
            "image/jpeg",
        ),
        (f"{PREFIX}/{loaded.entry_id}/photo-2", "Dansen", "video", "video/mp4"),
    ]

    files = await media_source.async_browse_media(
        hass, f"media-source://ouderportalen/{loaded.entry_id}~files"
    )
    [file] = files.children or []
    assert (file.title, file.media_class, file.media_content_type) == (
        "Sportdag: brief.pdf",
        "url",
        "application/pdf",
    )


@pytest.mark.parametrize("identifier", ["nope", "{entry_id}~other"])
async def test_browse_unknown(
    hass: HomeAssistant, loaded: MockConfigEntry, identifier: str
) -> None:
    """An unknown account or folder cannot be browsed."""
    with pytest.raises(media_source.Unresolvable):
        await media_source.async_browse_media(
            hass,
            "media-source://ouderportalen/"
            + identifier.format(entry_id=loaded.entry_id),
        )


async def test_resolve_and_serve(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    portal: Portal,
    loaded: MockConfigEntry,
) -> None:
    """A file is downloaded once into the cache and served to signed-in users."""
    content_id = f"media-source://ouderportalen/{loaded.entry_id}/post-1/0"

    media = await media_source.async_resolve_media(hass, content_id, None)
    again = await media_source.async_resolve_media(hass, content_id, None)

    assert media.mime_type == "application/pdf"
    assert media.path is not None
    assert media.path.read_bytes() == b"%PDF"
    assert media.path.suffix == ".pdf"
    assert again.path == media.path
    assert [c for c in portal.calls if c[0] == "download"] == [("download", "post-1/0")]

    client = await hass_client()
    response = await client.get(media.url)
    assert response.status == HTTPStatus.OK
    assert await response.read() == b"%PDF"
    for url in (
        f"/api/ouderportalen/media/{loaded.entry_id}/..%2Fsecret",
        f"/api/ouderportalen/media/{loaded.entry_id}/{'0' * 32}.pdf",
        f"/api/ouderportalen/media/nope/{media.path.name}",
    ):
        status = (await client.get(url)).status
        assert status in {HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND}

    assert await hass.config_entries.async_unload(loaded.entry_id)
    assert not cache_dir(hass, loaded.entry_id).exists()


@pytest.mark.parametrize(
    ("file_id", "error"),
    [("post-9/0", None), ("post-1/0", PortalConnectionError("down")), ("", None)],
)
async def test_resolve_errors(
    hass: HomeAssistant,
    portal: Portal,
    loaded: MockConfigEntry,
    file_id: str,
    error: Exception | None,
) -> None:
    """Unknown files and failed downloads cannot be resolved."""
    portal.error = error

    with pytest.raises(media_source.Unresolvable):
        await media_source.async_resolve_media(
            hass, f"media-source://ouderportalen/{loaded.entry_id}/{file_id}", None
        )
