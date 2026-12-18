"""Tests of trimming API objects to the fields of a model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from custom_components.ouderportalen.clients.model import ApiModel, Fields


@dataclass(frozen=True, slots=True)
class _Person(ApiModel):
    FIELDS: ClassVar[Fields] = {"id": None, "name": None}


@dataclass(frozen=True, slots=True)
class _Group(ApiModel):
    FIELDS: ClassVar[Fields] = {
        "id": None,
        "members": _Person,
        "owner": _Person,
        "settings": {"color": None},
        "tags": None,
    }


def test_from_api_keeps_only_own_fields() -> None:
    """Unknown keys go, also in nested objects and in each object of a list."""
    group = _Group.from_api(
        {
            "id": "g1",
            "token": "secret",
            "members": [
                {"id": "p1", "name": "Sam", "email": "sam@example.com"},
                "not an object",
            ],
            "owner": {"id": "p2", "phone": "0600000000"},
            "settings": {"color": "red", "iban": "NL00BANK0123456789"},
            "tags": [{"kept": "as is"}],
        }
    )

    assert group.raw_data == {
        "id": "g1",
        "members": [{"id": "p1", "name": "Sam"}],
        "owner": {"id": "p2"},
        "settings": {"color": "red"},
        "tags": [{"kept": "as is"}],
    }


def test_from_api_keeps_unexpected_types() -> None:
    """A nested field of another type stays, for the property to reject."""
    group = _Group.from_api({"owner": "p2", "members": None})

    assert group.raw_data == {"owner": "p2", "members": None}
