"""Downloading photos, videos and attachments, for all clients."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout
from yarl import URL

from .errors import PortalConnectionError

# Media can be large: limit the time per network operation, not in total.
MEDIA_TIMEOUT = ClientTimeout(sock_connect=30, sock_read=30)
# Size of the chunks a media stream yields by default, in bytes.
MEDIA_CHUNK_SIZE = 64 * 1024
_TRANSPORT_ERRORS = (ClientError, TimeoutError)


class MediaStream:
    """A media file being downloaded; read it inside `open_media`."""

    def __init__(self, response: ClientResponse) -> None:
        """Initialize the stream."""
        self._response = response

    @property
    def content_type(self) -> str:
        """Return the MIME type of the file, like `image/jpeg`."""
        return self._response.content_type

    @property
    def content_length(self) -> int | None:
        """Return the size of the file in bytes, if the server sent it."""
        return self._response.content_length

    async def iter_chunks(
        self, chunk_size: int = MEDIA_CHUNK_SIZE
    ) -> AsyncIterator[bytes]:
        """Yield the content of the file in chunks of at most `chunk_size`."""
        try:
            async for chunk in self._response.content.iter_chunked(chunk_size):
                yield chunk
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise PortalConnectionError(msg) from err

    async def read(self) -> bytes:
        """Return the whole content of the file."""
        try:
            return await self._response.read()
        except _TRANSPORT_ERRORS as err:
            msg = f"Error downloading media: {err!r}"
            raise PortalConnectionError(msg) from err


@asynccontextmanager
async def open_media(
    session: ClientSession, url: str, headers: Mapping[str, str] | None = None
) -> AsyncIterator[MediaStream]:
    """Start downloading a file.

    The URL is sent as is: media URLs often carry a signature that
    re-encoding would invalidate. Each network operation times out
    separately, so large files can take longer than one API request.
    """
    try:
        resp = await session.get(
            URL(url, encoded=True), headers=headers, timeout=MEDIA_TIMEOUT
        )
    except _TRANSPORT_ERRORS as err:
        msg = f"Error downloading media: {err!r}"
        raise PortalConnectionError(msg) from err
    try:
        if resp.status != 200:
            msg = f"Media download returned {resp.status}"
            raise PortalConnectionError(msg)
        yield MediaStream(resp)
    finally:
        resp.release()
