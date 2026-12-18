"""Tests of turning HTML and conversations into text."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from custom_components.ouderportalen.providers.text import conversation, html_to_text


@pytest.mark.parametrize(
    ("html", "text"),
    [
        (
            "<p>Beste ouders,</p><p>Morgen is het <b>sportdag</b>.&nbsp;Neem mee:</p>"
            "<ul><li>gymschoenen</li><li>fruit</li></ul>",
            "Beste ouders,\nMorgen is het sportdag. Neem mee:\n- gymschoenen\n- fruit",
        ),
        ("Regel 1<br>Regel 2<br><br><br>Regel 3", "Regel 1\nRegel 2\n\nRegel 3"),
        ("<style>p {color: red}</style><script>x()</script>Tekst", "Tekst"),
        ("Gewone tekst", "Gewone tekst"),
        ("<p> </p>", None),
        ("", None),
        (None, None),
    ],
)
def test_html_to_text(html: str | None, text: str | None) -> None:
    """Paragraphs and list items become lines; layout and scripts go."""
    assert html_to_text(html) == text


def test_conversation_oldest_first() -> None:
    """Messages are sorted, with their local time and sender above the text."""
    text = conversation(
        [
            (datetime(2026, 12, 18, 9, 30, tzinfo=UTC), "Ouder", "Dank je"),
            (datetime(2026, 12, 18, 8, 0, tzinfo=UTC), "Juf Anna", "Hoi\nVraagje"),
            (None, None, "Zonder tijd"),
            (None, None, None),
        ]
    )

    assert text == (
        "Zonder tijd\n\n"
        "18-12-2026 09:00 Juf Anna:\nHoi\nVraagje\n\n"
        "18-12-2026 10:30 Ouder:\nDank je"
    )
    assert conversation([]) is None
