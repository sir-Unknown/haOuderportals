"""Tests for the data models."""

from __future__ import annotations

from pysocialschoolsconnect import CommunityPosts, User

from .conftest import POSTS, USER


def test_user() -> None:
    """User fields are exposed with their types."""
    user = User(USER)

    assert user.user_profile_id == 42
    assert user.username == "user"
    assert user.display_name == "Test User"
    assert user.email == "user@example.com"
    (role,) = user.roles
    assert role.type == 3
    assert role.raw_data == USER["roles"][0]
    assert role.school is not None
    assert role.school.id == 7
    assert role.school.name == "Test School"


def test_community_posts() -> None:
    """Post fields, communities and author are exposed with their types."""
    posts = CommunityPosts(POSTS)

    assert posts.total_count == 1
    (post,) = posts.values
    assert post.id == 1
    assert post.title == "Hello"
    assert post.created == "2026-12-01T08:00:00Z"
    assert post.body == "Body"
    (community,) = post.communities
    assert community.id == 5
    assert community.name == "Group 1"
    assert post.author is not None
    assert post.author.display_name == "Teacher"


def test_numeric_strings_are_integers() -> None:
    """IDs that the API sends as strings read as integers."""
    user = User(
        {"userProfileId": "42", "roles": [{"type": "3", "school": {"id": "7"}}]}
    )

    assert user.user_profile_id == 42
    assert user.roles[0].type == 3
    school = user.roles[0].school
    assert school is not None
    assert school.id == 7


def test_missing_and_invalid_fields() -> None:
    """Missing or mistyped fields read as None or as empty lists."""
    user = User(
        {
            "userProfileId": True,
            "username": 1,
            "displayName": None,
            "roles": [{"type": "admin", "school": "x"}, "not an object"],
        }
    )

    assert user.user_profile_id is None
    assert user.username is None
    assert user.display_name is None
    assert user.email is None
    (role,) = user.roles
    assert role.type is None
    assert role.school is None

    posts = CommunityPosts({"totalCount": 1.5, "values": {"id": 1}})
    assert posts.total_count is None
    assert posts.values == []

    post = CommunityPosts({"values": [{"communities": None, "author": []}]}).values[0]
    assert post.id is None
    assert post.communities == []
    assert post.author is None
