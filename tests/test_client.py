"""Tests for the API client."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from aiohttp import ClientSession
from aresponses import ResponsesMockServer
import pytest

from pysocialschoolsconnect import (
    SocialSchoolsAuth,
    SocialSchoolsClient,
    SocialSchoolsConnectionError,
)

from .conftest import (
    POSTS,
    POSTS_PATH,
    REFRESH_TOKEN,
    USER,
    USER_PATH,
    add_api,
    add_token,
    json_handler,
    token_payload,
)


@pytest.fixture
def client(session: ClientSession) -> SocialSchoolsClient:
    """Return a client with a stored refresh token."""
    return SocialSchoolsClient(SocialSchoolsAuth(session, refresh_token=REFRESH_TOKEN))


async def test_get_current_user(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """The current user is returned as a model."""
    add_token(aresponses, json_handler(token_payload()))
    add_api(aresponses, USER_PATH, json_handler(USER))

    user = await client.async_get_current_user()

    assert user.raw_data == USER
    assert user.display_name == "Test User"


async def test_get_community_posts(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Posts are requested for the given role and school."""
    add_token(aresponses, json_handler(token_payload()))
    calls = add_api(aresponses, POSTS_PATH, json_handler(POSTS))

    posts = await client.async_get_community_posts(3, 7, limit=5)

    assert posts.raw_data == POSTS
    (call,) = calls
    assert call["headers"]["roletypeid"] == "3"
    assert call["headers"]["schoolid"] == "7"
    assert call["query"] == {"offset": "0", "limit": "5", "filterType": "0"}


@pytest.mark.parametrize(
    ("path", "call"),
    [
        (USER_PATH, lambda client: client.async_get_current_user()),
        (POSTS_PATH, lambda client: client.async_get_community_posts(3, 7)),
    ],
)
async def test_unexpected_payload(
    client: SocialSchoolsClient,
    aresponses: ResponsesMockServer,
    path: str,
    call: Callable[[SocialSchoolsClient], Awaitable[object]],
) -> None:
    """A JSON value other than an object is a connection error."""
    add_token(aresponses, json_handler(token_payload()))
    add_api(aresponses, path, json_handler([]))

    with pytest.raises(SocialSchoolsConnectionError, match="JSON object"):
        await call(client)
