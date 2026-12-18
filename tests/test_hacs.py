"""Tests of hacs.json, the manifest the Marketplace reads."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.const import __version__ as HA_VERSION


def test_minimum_is_tested_version() -> None:
    """hacs.json requires the Home Assistant version the tests run against.

    When Dependabot raises pytest-homeassistant, and with it Home Assistant,
    raise the minimum in hacs.json too.
    """
    hacs = json.loads(Path("hacs.json").read_text())

    assert hacs["homeassistant"] == HA_VERSION
