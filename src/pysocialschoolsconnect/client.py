"""Client for the Social Schools API."""

from __future__ import annotations

from .auth import SocialSchoolsAuth, _as_object
from .const import COMMUNITY_POSTS_PATH, CURRENT_USER_PATH
from .models import CommunityPosts, User


class SocialSchoolsClient:
    """Talk to the Social Schools API."""

    def __init__(self, auth: SocialSchoolsAuth) -> None:
        """Initialize the client."""
        self.auth = auth

    async def async_get_current_user(self) -> User:
        """Return the signed-in user."""
        data = await self.auth.request("GET", CURRENT_USER_PATH)
        return User(_as_object(data, "current user"))

    async def async_get_community_posts(
        self,
        role_type_id: int,
        school_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
        filter_type: int = 0,
    ) -> CommunityPosts:
        """Return a page of community posts for a role at a school.

        Take `role_type_id` and `school_id` from a `Role` of the user.
        """
        data = await self.auth.request(
            "GET",
            COMMUNITY_POSTS_PATH,
            headers={"roletypeid": str(role_type_id), "schoolid": str(school_id)},
            params={
                "offset": str(offset),
                "limit": str(limit),
                "filterType": str(filter_type),
            },
        )
        return CommunityPosts(_as_object(data, "community posts"))
