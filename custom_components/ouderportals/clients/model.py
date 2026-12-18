"""The base of the models of all clients.

A model wraps a JSON object of a portal in `raw_data`. `from_api` keeps only
the fields the model reads (its `FIELDS`), so `raw_data` never holds the rest
of an answer, like the personal data of other children or parents.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, ClassVar, Self

# The fields to keep of a JSON object: `None` keeps a value as is, a model or
# a nested spec trims an object (or each object of a list).
type Fields = dict[str, type[ApiModel] | Fields | None]


def trim(data: dict[str, Any], fields: Fields) -> dict[str, Any]:
    """Return `data` with only the given fields, trimmed recursively."""
    result: dict[str, Any] = {}
    for key, spec in fields.items():
        if key not in data:
            continue
        value = data[key]
        if spec is not None:
            nested = spec if isinstance(spec, dict) else spec.FIELDS
            if isinstance(value, dict):
                value = trim(value, nested)
            elif isinstance(value, list):
                value = [trim(item, nested) for item in value if isinstance(item, dict)]
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class ApiModel:
    """A JSON object of a portal."""

    FIELDS: ClassVar[Fields] = {}

    raw_data: dict[str, Any]

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Self:
        """Return the model of an API object, keeping only its own fields."""
        return cls(trim(data, cls.FIELDS))
