"""Tests that the translations are valid for the Home Assistant frontend."""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import re
from typing import Any

import pytest

TRANSLATIONS = Path("custom_components/ouderportalen/translations")
# A placeholder the frontend fills in, like `{service}`.
PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def _strings(data: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(data, dict):
        for key, value in data.items():
            yield from _strings(value, f"{path}.{key}" if path else key)
    elif isinstance(data, str):
        yield path, data


def _load(language: str) -> dict[str, str]:
    return dict(_strings(json.loads((TRANSLATIONS / f"{language}.json").read_text())))


@pytest.mark.parametrize("language", ["en", "nl"])
def test_messages_parse(language: str) -> None:
    """The frontend reads ICU messages: no tags, only simple placeholders.

    `<school>` shows as "Translation error: UNCLOSED_TAG"; an apostrophe
    before a brace or tag quotes it.
    """
    for path, text in _load(language).items():
        assert not re.search(r"[<>]", text), path
        assert not re.search(r"'[{}<#]", text), path
        assert not re.search(r"[{}]", PLACEHOLDER.sub("", text)), path


def test_languages_match() -> None:
    """Dutch has the same strings and placeholders as English."""
    english, dutch = _load("en"), _load("nl")

    assert set(dutch) == set(english)
    for path, text in english.items():
        assert sorted(PLACEHOLDER.findall(dutch[path])) == sorted(
            PLACEHOLDER.findall(text)
        ), path
