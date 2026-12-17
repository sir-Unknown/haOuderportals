"""Data models of the KOVnet parent app.

Each model wraps the data of KOVnet in `raw_data` and exposes its fields as
typed properties, in snake case. A field that is missing or has an unexpected
type reads as `None`. Dates are returned as sent by KOVnet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _int(data: dict[str, Any], key: str) -> int | None:
    """Return an integer; KOVnet sends some IDs as strings."""
    value = data.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


@dataclass(frozen=True, slots=True)
class _Model:
    """A KOVnet object with an ID."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> int | None:
        """Return the ID."""
        return _int(self.raw_data, "id")


@dataclass(frozen=True, slots=True)
class Location(_Model):
    """A childcare location the account has access to."""

    @property
    def name(self) -> str | None:
        """Return the name of the location."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class Child(_Model):
    """A child at a location."""

    @property
    def name(self) -> str | None:
        """Return the name of the child."""
        return _str(self.raw_data, "name")

    @property
    def nickname(self) -> str | None:
        """Return the nickname of the child."""
        return _str(self.raw_data, "nickname")

    @property
    def date_of_birth(self) -> str | None:
        """Return the date of birth."""
        return _str(self.raw_data, "date_of_birth")


@dataclass(frozen=True, slots=True)
class _Period(_Model):
    """An object that is valid from a start date to an end date."""

    @property
    def start_date(self) -> str | None:
        """Return the start date."""
        return _str(self.raw_data, "start_date")

    @property
    def end_date(self) -> str | None:
        """Return the end date, if any."""
        return _str(self.raw_data, "end_date")


@dataclass(frozen=True, slots=True)
class Contract(_Period):
    """A childcare contract of a child."""

    @property
    def child_id(self) -> int | None:
        """Return the ID of the child."""
        return _int(self.raw_data, "child_id")

    @property
    def calculation_date(self) -> str | None:
        """Return the calculation date."""
        return _str(self.raw_data, "calculation_date")


@dataclass(frozen=True, slots=True)
class ContractRoster(_Period):
    """The schedule of a contract."""

    @property
    def contract_id(self) -> int | None:
        """Return the ID of the contract."""
        return _int(self.raw_data, "contract_id")


@dataclass(frozen=True, slots=True)
class DailyReport(_Model):
    """A daily report about a child."""

    @property
    def date(self) -> str | None:
        """Return the date the report is about."""
        return _str(self.raw_data, "date")


@dataclass(frozen=True, slots=True)
class Chat:
    """A chat with the group of a child, parsed from the chats page."""

    raw_data: dict[str, Any]

    @property
    def chat_key(self) -> str | None:
        """Return the key of the chat."""
        return _str(self.raw_data, "chat_key")

    @property
    def location(self) -> str | None:
        """Return the name of the location."""
        return _str(self.raw_data, "location")

    @property
    def group(self) -> str | None:
        """Return the name of the group."""
        return _str(self.raw_data, "group")

    @property
    def child(self) -> str | None:
        """Return the name of the child."""
        return _str(self.raw_data, "child")

    @property
    def unread_count(self) -> int | None:
        """Return the number of unread messages."""
        return _int(self.raw_data, "unread_count")

    @property
    def is_today_group(self) -> bool | None:
        """Return whether the child is in this group today."""
        return _bool(self.raw_data, "is_today_group")
