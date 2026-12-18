"""Shared settings of the client tests."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _allow_local_sockets(socket_enabled: None) -> None:
    """Let the mocked servers of the clients listen on localhost.

    The Home Assistant test plugin blocks sockets; the clients are tested
    against local mock servers instead of Home Assistant.
    """
