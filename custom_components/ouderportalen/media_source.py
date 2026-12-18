"""Photos, videos and attachments of the portal accounts as a media source.

A file is downloaded when it is opened or attached (like to an AI Task), into
a cache folder of the account, and served from there. The cache is emptied
when the account is set up or unloaded.
"""

from __future__ import annotations

from hashlib import sha256
import mimetypes
from pathlib import Path
import re
import shutil

from aiohttp import web
from homeassistant.components.media_player.const import MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import HomeAssistantView

from .clients.errors import PortalError
from .const import DOMAIN
from .coordinator import OuderportalenConfigEntry, OuderportalenCoordinator
from .providers.model import UnknownItemError

URI_PREFIX = f"media-source://{DOMAIN}"
MEDIA_PATH = f"/api/{DOMAIN}/media"

# The folders of an account: photos and videos, and attachments of messages.
_PHOTOS = "photos"
_FILES = "files"
_FOLDER_SEPARATOR = "~"
_OCTET_STREAM = "application/octet-stream"
# The name of a cached file: a hash, with the extension of its type.
_CACHED_NAME = re.compile(r"[0-9a-f]{32}(\.[A-Za-z0-9]+)?")


def media_content_id(entry_id: str, file_id: str) -> str:
    """Return the media content ID of a photo or attachment of an account."""
    return f"{URI_PREFIX}/{entry_id}/{file_id}"


def cache_dir(hass: HomeAssistant, entry_id: str) -> Path:
    """Return the cache folder of the files of an account."""
    return Path(hass.config.cache_path(DOMAIN, entry_id))


async def async_clear_cache(hass: HomeAssistant, entry_id: str) -> None:
    """Remove the cached files of an account."""
    await hass.async_add_executor_job(
        lambda: shutil.rmtree(cache_dir(hass, entry_id), ignore_errors=True)
    )


async def async_get_media_source(hass: HomeAssistant) -> MediaSource:
    """Return the media source of the integration."""
    return OuderportalenMediaSource(hass)


class OuderportalenMediaSource(MediaSource):
    """The photos, videos and attachments of the last update of each account."""

    name = "Ouderportalen"

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the media source."""
        super().__init__(DOMAIN)
        self.hass = hass

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Download a file into the cache, and return where it is served."""
        entry_id, _, file_id = (item.identifier or "").partition("/")
        if not file_id:
            msg = f"Not a file: {item.identifier}"
            raise Unresolvable(msg)
        coordinator = self._coordinator(entry_id)
        if (cached := coordinator.media_cache.get(file_id)) is None:
            cached = await self._async_download(coordinator, entry_id, file_id)
            coordinator.media_cache[file_id] = cached
        path, mime_type = cached
        return PlayMedia(
            url=f"{MEDIA_PATH}/{entry_id}/{path.name}", mime_type=mime_type, path=path
        )

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """Return the accounts, their folders, or the files of a folder."""
        identifier = item.identifier or ""
        if not identifier:
            return self._root()
        entry_id, _, folder = identifier.partition(_FOLDER_SEPARATOR)
        coordinator = self._coordinator(entry_id)
        if not folder:
            return self._account(coordinator)
        if folder == _PHOTOS:
            return self._photos(coordinator)
        if folder == _FILES:
            return self._files(coordinator)
        msg = f"Unknown folder: {identifier}"
        raise Unresolvable(msg)

    def _coordinator(self, entry_id: str) -> OuderportalenCoordinator:
        entry: OuderportalenConfigEntry | None = (
            self.hass.config_entries.async_get_entry(entry_id)
        )
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
        ):
            msg = f"Unknown or unloaded account: {entry_id}"
            raise Unresolvable(msg)
        return entry.runtime_data

    async def _async_download(
        self, coordinator: OuderportalenCoordinator, entry_id: str, file_id: str
    ) -> tuple[Path, str]:
        try:
            download = await coordinator.provider.async_download(file_id)
        except UnknownItemError as err:
            msg = f"Not a file of the last update: {file_id}"
            raise Unresolvable(msg) from err
        except PortalError as err:
            msg = f"Could not download {file_id}: {err}"
            raise Unresolvable(msg) from err
        mime_type = (
            download.content_type
            or mimetypes.guess_type(download.name or "")[0]
            or _OCTET_STREAM
        )
        extension = (
            mimetypes.guess_extension(mime_type)
            or Path(download.name or "").suffix
            or ""
        )
        name = sha256(file_id.encode()).hexdigest()[:32] + extension
        path = cache_dir(self.hass, entry_id) / name
        await self.hass.async_add_executor_job(_write, path, download.content)
        return path, mime_type

    def _root(self) -> BrowseMediaSource:
        entries = [
            entry
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ]
        return _folder(
            "", self.name or DOMAIN, [_folder(e.entry_id, e.title) for e in entries]
        )

    def _account(self, coordinator: OuderportalenCoordinator) -> BrowseMediaSource:
        entry = coordinator.config_entry
        sub = entry.entry_id + _FOLDER_SEPARATOR
        return _folder(
            entry.entry_id,
            entry.title,
            [_folder(sub + _PHOTOS, "Foto's"), _folder(sub + _FILES, "Bijlagen")],
        )

    def _photos(self, coordinator: OuderportalenCoordinator) -> BrowseMediaSource:
        entry_id = coordinator.config_entry.entry_id
        photos = [
            _file(
                entry_id,
                photo.id,
                photo.title
                or (
                    photo.taken_at.strftime("%d-%m-%Y %H:%M")
                    if photo.taken_at
                    else photo.id
                ),
                "video/mp4" if photo.is_video else "image/jpeg",
            )
            for photo in coordinator.data.photos
        ]
        return _folder(entry_id + _FOLDER_SEPARATOR + _PHOTOS, "Foto's", photos)

    def _files(self, coordinator: OuderportalenCoordinator) -> BrowseMediaSource:
        entry_id = coordinator.config_entry.entry_id
        files = [
            _file(
                entry_id,
                attachment.id,
                f"{message.title or message.uid}: {attachment.name or attachment.id}",
                attachment.content_type
                or mimetypes.guess_type(attachment.name or "")[0]
                or _OCTET_STREAM,
            )
            for message in coordinator.data.messages
            for attachment in message.attachments
        ]
        return _folder(entry_id + _FOLDER_SEPARATOR + _FILES, "Bijlagen", files)


class MediaView(HomeAssistantView):
    """Serve the cached files of the accounts to signed-in users."""

    url = MEDIA_PATH + "/{entry_id}/{name}"
    name = f"api:{DOMAIN}:media"

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the view."""
        self.hass = hass

    async def get(
        self, request: web.Request, entry_id: str, name: str
    ) -> web.StreamResponse:
        """Return a cached file."""
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or not _CACHED_NAME.fullmatch(name):
            raise web.HTTPNotFound
        path = cache_dir(self.hass, entry_id) / name
        if not await self.hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(path)


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _folder(
    identifier: str, title: str, children: list[BrowseMediaSource] | None = None
) -> BrowseMediaSource:
    return BrowseMediaSource(
        domain=DOMAIN,
        identifier=identifier,
        media_class=MediaClass.DIRECTORY,
        media_content_type="",
        title=title,
        can_play=False,
        can_expand=True,
        children=children or [],
    )


def _file(entry_id: str, file_id: str, title: str, mime_type: str) -> BrowseMediaSource:
    media_class = (
        MediaClass.IMAGE
        if mime_type.startswith("image/")
        else MediaClass.VIDEO
        if mime_type.startswith("video/")
        else MediaClass.URL
    )
    return BrowseMediaSource(
        domain=DOMAIN,
        identifier=f"{entry_id}/{file_id}",
        media_class=media_class,
        media_content_type=mime_type,
        title=title,
        can_play=True,
        can_expand=False,
    )
