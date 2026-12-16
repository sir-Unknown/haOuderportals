"""Async client for the unofficial Social Schools API."""

from __future__ import annotations

from .auth import SocialSchoolsAuth
from .client import SocialSchoolsClient
from .exceptions import (
    SocialSchoolsAuthError,
    SocialSchoolsConnectionError,
    SocialSchoolsError,
)
from .models import (
    Author,
    Community,
    CommunityPost,
    CommunityPosts,
    Role,
    School,
    User,
)

__all__ = [
    "Author",
    "Community",
    "CommunityPost",
    "CommunityPosts",
    "Role",
    "School",
    "SocialSchoolsAuth",
    "SocialSchoolsAuthError",
    "SocialSchoolsClient",
    "SocialSchoolsConnectionError",
    "SocialSchoolsError",
    "User",
]
