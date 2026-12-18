"""Shared helpers of the provider tests: clients are replaced by stubs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from aiohttp import ClientSession

from custom_components.ouderportalen.clients.times import TIME_ZONE
from custom_components.ouderportalen.providers.model import Provider

# The moment of the tests: a Friday afternoon in Amsterdam.
NOW = datetime(2026, 12, 18, 15, 0, tzinfo=TIME_ZONE)


def session() -> ClientSession:
    """Return a session the stubbed clients never use."""
    return MagicMock(spec=ClientSession)


def stub_client(provider: Provider, client_class: type, **results: Any) -> Any:
    """Replace the client of a provider by a stub with the given results.

    A result that is an exception is raised; a list of results is returned
    one call after another.
    """
    client = AsyncMock(spec=client_class)
    for name, result in results.items():
        method = getattr(client, name)
        if isinstance(result, tuple):
            method.side_effect = list(result)
        elif isinstance(result, BaseException):
            method.side_effect = result
        else:
            method.return_value = result
    provider._client = client  # type: ignore[attr-defined]
    return client
