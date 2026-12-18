"""Turn the HTML of messages and newsletters into plain text."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

from bs4 import BeautifulSoup

from ..clients.times import TIME_ZONE

_EPOCH = datetime.fromtimestamp(0, UTC)

# Elements that end a line of text.
_BLOCKS = (
    "p", "div", "br", "li", "tr", "table", "ul", "ol",
    "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "section",
)  # fmt: skip


def html_to_text(html: str | None) -> str | None:
    """Return the text of HTML, a line per paragraph, or None when empty."""
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    for tag in soup.find_all("li"):
        tag.insert_before("- ")
    for tag in soup.find_all(_BLOCKS):
        tag.insert_after("\n")
    lines: list[str] = []
    for raw in soup.get_text().splitlines():
        line = " ".join(raw.split())
        if line or (lines and lines[-1]):
            lines.append(line)
    text = "\n".join(lines).strip()
    return text or None


def conversation(
    entries: Iterable[tuple[datetime | None, str | None, str | None]],
) -> str | None:
    """Return the messages of a conversation as text, oldest first.

    Each entry is the time, the sender and the plain text of a message; a
    message reads as `18-12-2026 09:30 Juf Anna:` and its text below it.
    """
    blocks = []
    for moment, sender, body in sorted(entries, key=lambda e: e[0] or _EPOCH):
        when = f"{moment.astimezone(TIME_ZONE):%d-%m-%Y %H:%M}" if moment else None
        head = " ".join(part for part in (when, sender) if part)
        if head and body:
            blocks.append(f"{head}:\n{body}")
        elif head or body:
            blocks.append(head or body or "")
    return "\n\n".join(blocks) or None
