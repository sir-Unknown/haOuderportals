"""Data models of the Social Schools API.

Each model wraps the JSON object of the API in `raw_data` and exposes its
fields as typed properties, with the API's field names in snake case. A field
that is missing or has an unexpected type reads as `None` (or an empty list).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _int(data: dict[str, Any], key: str) -> int | None:
    """Return an integer field; the API sends some IDs as strings."""
    value = data.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _object(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


@dataclass(frozen=True, slots=True)
class School:
    """A school, as part of a role."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> int | None:
        """Return the ID of the school."""
        return _int(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the school."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class Role:
    """A role of the user at a school, like parent or teacher."""

    raw_data: dict[str, Any]

    @property
    def type(self) -> int | None:
        """Return the role type ID, sent as `roletypeid` to the API."""
        return _int(self.raw_data, "type")

    @property
    def school(self) -> School | None:
        """Return the school of the role."""
        school = _object(self.raw_data, "school")
        return School(school) if school is not None else None


@dataclass(frozen=True, slots=True)
class User:
    """The signed-in user account (`useraccounts/current`)."""

    raw_data: dict[str, Any]

    @property
    def user_profile_id(self) -> int | None:
        """Return the ID of the user profile."""
        return _int(self.raw_data, "userProfileId")

    @property
    def username(self) -> str | None:
        """Return the username."""
        return _str(self.raw_data, "username")

    @property
    def display_name(self) -> str | None:
        """Return the display name."""
        return _str(self.raw_data, "displayName")

    @property
    def email(self) -> str | None:
        """Return the email address."""
        return _str(self.raw_data, "email")

    @property
    def roles(self) -> list[Role]:
        """Return the roles of the user; the first one is the main role."""
        return [Role(role) for role in _objects(self.raw_data, "roles")]


@dataclass(frozen=True, slots=True)
class Author:
    """The author of a community post."""

    raw_data: dict[str, Any]

    @property
    def display_name(self) -> str | None:
        """Return the display name of the author."""
        return _str(self.raw_data, "displayName")


@dataclass(frozen=True, slots=True)
class Community:
    """A community (group) a post was shared in."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> int | None:
        """Return the ID of the community."""
        return _int(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the community."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class CommunityPost:
    """A post in a community."""

    raw_data: dict[str, Any]

    @property
    def id(self) -> int | None:
        """Return the ID of the post."""
        return _int(self.raw_data, "id")

    @property
    def title(self) -> str | None:
        """Return the title of the post."""
        return _str(self.raw_data, "title")

    @property
    def created(self) -> str | None:
        """Return the creation timestamp, as sent by the API."""
        return _str(self.raw_data, "created")

    @property
    def body(self) -> str | None:
        """Return the body of the post."""
        return _str(self.raw_data, "body")

    @property
    def communities(self) -> list[Community]:
        """Return the communities the post was shared in."""
        return [Community(item) for item in _objects(self.raw_data, "communities")]

    @property
    def author(self) -> Author | None:
        """Return the author of the post."""
        author = _object(self.raw_data, "author")
        return Author(author) if author is not None else None


@dataclass(frozen=True, slots=True)
class CommunityPosts:
    """A page of community posts (`communityposts`)."""

    raw_data: dict[str, Any]

    @property
    def total_count(self) -> int | None:
        """Return the total number of posts, across all pages."""
        return _int(self.raw_data, "totalCount")

    @property
    def values(self) -> list[CommunityPost]:
        """Return the posts on this page, newest first."""
        return [CommunityPost(item) for item in _objects(self.raw_data, "values")]
