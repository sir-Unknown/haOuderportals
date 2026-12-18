"""Tests for the API client."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta, timezone
import socket
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.errors import PortalConnectionError
from custom_components.ouderportalen.clients.socialschools import (
    SocialSchoolsAuth,
    SocialSchoolsClient,
)

from .conftest import (
    POSTS,
    POSTS_PATH,
    REFRESH_TOKEN,
    USER,
    USER_PATH,
    Calls,
    add_api,
    add_token,
    json_handler,
    status_handler,
    token_payload,
)

MEDIA_HOST = "media.socialschools.eu"
ROLE_HEADERS = {"roletypeid": "1", "schoolid": "7"}
# A timestamp in another time zone, and the same moment as the API expects it.
START = datetime(2026, 12, 1, 1, 0, tzinfo=timezone(timedelta(hours=1)))
START_API = "2026-12-01T00:00:00Z"
END = datetime(2027, 1, 1, tzinfo=UTC)
END_API = "2027-01-01T00:00:00Z"


@pytest.fixture
def client(session: ClientSession) -> SocialSchoolsClient:
    """Return a client with a stored refresh token."""
    return SocialSchoolsClient(SocialSchoolsAuth(session, token=REFRESH_TOKEN))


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


def _check_role(calls: Calls) -> dict[str, Any]:
    """Assert one call was made with the role headers; return its query."""
    (call,) = calls
    assert {key: call["headers"][key] for key in ROLE_HEADERS} == ROLE_HEADERS
    query: dict[str, Any] = call["query"]
    return query


async def test_get_notification_stats(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Notification counters are requested for the role."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"unseenCount": 2, "inboxes": [{"id": 9, "unseen": 1}]}
    calls = add_api(aresponses, "/api/v1/notifications/stats", json_handler(payload))

    stats = await client.async_get_notification_stats(1, 7)

    assert stats.raw_data == payload
    assert _check_role(calls) == {}


async def test_get_events(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Events are requested for a period in UTC and returned as a list."""
    add_token(aresponses, json_handler(token_payload()))
    calls = add_api(
        aresponses, "/api/v1/events", json_handler([{"id": 1}, "not an object"])
    )

    events = await client.async_get_events(1, 7, START, END)

    assert [event.id for event in events] == [1]
    assert _check_role(calls) == {"from": START_API, "until": END_API}


async def test_get_inboxes(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Inboxes are requested for the role."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"totalCount": 1, "values": [{"id": 9}]}
    calls = add_api(aresponses, "/api/v1/inboxes", json_handler(payload))

    inboxes = await client.async_get_inboxes(1, 7)

    assert inboxes.raw_data == payload
    assert _check_role(calls) == {}


async def test_get_topics(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Topics are requested for an inbox, a page at a time."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"totalCount": 1, "values": [{"id": "uuid-1"}]}
    calls = add_api(aresponses, "/api/v1/inboxes/9/topics", json_handler(payload))

    topics = await client.async_get_topics(1, 7, 9, offset=10, limit=5)

    assert topics.raw_data == payload
    assert _check_role(calls) == {"offset": "10", "limit": "5"}


@pytest.mark.parametrize(("include_all", "sent"), [(False, "false"), (True, "true")])
async def test_get_current_absence_reports(
    client: SocialSchoolsClient,
    aresponses: ResponsesMockServer,
    include_all: bool,
    sent: str,
) -> None:
    """Current absence reports are requested with a JSON boolean."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"totalCount": 0, "values": []}
    calls = add_api(aresponses, "/api/v1/absencereport/current", json_handler(payload))

    reports = await client.async_get_current_absence_reports(
        1, 7, include_all=include_all
    )

    assert reports.raw_data == payload
    assert _check_role(calls) == {"includeAll": sent, "offset": "0", "limit": "10"}


async def test_get_student_absence_reports(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A student's absence reports are requested for a period in UTC."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"totalCount": 1, "values": [{"id": 4}]}
    calls = add_api(
        aresponses, "/api/v1/absencereport/students/13", json_handler(payload)
    )

    reports = await client.async_get_student_absence_reports(1, 7, 13, START, END)

    assert reports.raw_data == payload
    assert _check_role(calls) == {
        "from": START_API,
        "until": END_API,
        "offset": "0",
        "limit": "10",
    }


async def test_get_student_leave_reports(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A student's leave reports are returned as a list."""
    add_token(aresponses, json_handler(token_payload()))
    calls = add_api(
        aresponses, "/api/v1/leavereports/student/13", json_handler([{"id": 5}])
    )

    reports = await client.async_get_student_leave_reports(1, 7, 13)

    assert [report.id for report in reports] == [5]
    assert _check_role(calls) == {}


type Call = Callable[[SocialSchoolsClient], Awaitable[Any]]


@pytest.mark.parametrize(
    ("path", "call", "query"),
    [
        (
            "/api/v1/communities/5/posts",
            lambda client: client.async_get_community_posts(1, 7, community_id=5),
            {"offset": "0", "limit": "10", "filterType": "0"},
        ),
        (
            "/api/v1/communityposts/38",
            lambda client: client.async_get_community_post(1, 7, 38),
            {},
        ),
        (
            "/api/v1/communities",
            lambda client: client.async_get_communities(1, 7),
            {"showAll": "false"},
        ),
        (
            "/api/v1/communities",
            lambda client: client.async_get_communities(1, 7, show_all=True),
            {"showAll": "true"},
        ),
        (
            "/api/v1/communities/archived",
            lambda client: client.async_get_archived_communities(1, 7),
            {},
        ),
        (
            "/api/v1/communities/5/media",
            lambda client: client.async_get_community_media(1, 7, 5, limit=20),
            {"offset": "0", "limit": "20"},
        ),
        (
            "/api/v1/communities/5/documents",
            lambda client: client.async_get_community_documents(1, 7, 5, offset=10),
            {"offset": "10", "limit": "10"},
        ),
        (
            "/api/v1/notifications",
            lambda client: client.async_get_notifications(1, 7, limit=25),
            {"offset": "0", "limit": "25"},
        ),
        (
            "/api/v1/inboxes/9/topics/uuid-1/messages",
            lambda client: client.async_get_topic_messages(1, 7, 9, "uuid-1", limit=50),
            {"offset": "0", "limit": "50"},
        ),
    ],
)
async def test_object_requests(
    client: SocialSchoolsClient,
    aresponses: ResponsesMockServer,
    path: str,
    call: Call,
    query: dict[str, str],
) -> None:
    """Each call requests its path for the role and wraps its own fields."""
    add_token(aresponses, json_handler(token_payload()))
    payload = {"id": 1, "totalCount": 0, "values": [], "other": "dropped"}
    calls = add_api(aresponses, path, json_handler(payload))

    result = await call(client)

    assert result.raw_data
    assert result.raw_data == {
        key: value for key, value in payload.items() if key in type(result).FIELDS
    }
    assert _check_role(calls) == query


async def test_get_parent_meetings(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Rounds of parent-teacher meetings are returned as a list."""
    add_token(aresponses, json_handler(token_payload()))
    calls = add_api(
        aresponses, "/api/v1/meetings/sets/parents", json_handler([{"id": 6}])
    )

    meeting_sets = await client.async_get_parent_meetings(1, 7)

    assert [meeting_set.id for meeting_set in meeting_sets] == [6]
    assert _check_role(calls) == {}


@pytest.mark.parametrize(
    ("path", "call"),
    [
        (USER_PATH, lambda client: client.async_get_current_user()),
        (POSTS_PATH, lambda client: client.async_get_community_posts(3, 7)),
        (
            "/api/v1/notifications/stats",
            lambda client: client.async_get_notification_stats(1, 7),
        ),
        ("/api/v1/inboxes", lambda client: client.async_get_inboxes(1, 7)),
        ("/api/v1/inboxes/9/topics", lambda client: client.async_get_topics(1, 7, 9)),
        (
            "/api/v1/absencereport/current",
            lambda client: client.async_get_current_absence_reports(1, 7),
        ),
        (
            "/api/v1/absencereport/students/13",
            lambda client: client.async_get_student_absence_reports(
                1, 7, 13, START, END
            ),
        ),
        (
            "/api/v1/communityposts/38",
            lambda client: client.async_get_community_post(1, 7, 38),
        ),
        ("/api/v1/communities", lambda client: client.async_get_communities(1, 7)),
        (
            "/api/v1/communities/archived",
            lambda client: client.async_get_archived_communities(1, 7),
        ),
        (
            "/api/v1/communities/5/media",
            lambda client: client.async_get_community_media(1, 7, 5),
        ),
        (
            "/api/v1/communities/5/documents",
            lambda client: client.async_get_community_documents(1, 7, 5),
        ),
        (
            "/api/v1/notifications",
            lambda client: client.async_get_notifications(1, 7),
        ),
        (
            "/api/v1/inboxes/9/topics/uuid-1/messages",
            lambda client: client.async_get_topic_messages(1, 7, 9, "uuid-1"),
        ),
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

    with pytest.raises(PortalConnectionError, match="JSON object"):
        await call(client)


@pytest.mark.parametrize(
    ("path", "call"),
    [
        ("/api/v1/events", lambda client: client.async_get_events(1, 7, START, END)),
        (
            "/api/v1/leavereports/student/13",
            lambda client: client.async_get_student_leave_reports(1, 7, 13),
        ),
        (
            "/api/v1/meetings/sets/parents",
            lambda client: client.async_get_parent_meetings(1, 7),
        ),
    ],
)
async def test_unexpected_list_payload(
    client: SocialSchoolsClient,
    aresponses: ResponsesMockServer,
    path: str,
    call: Callable[[SocialSchoolsClient], Awaitable[object]],
) -> None:
    """A JSON value other than an array is a connection error."""
    add_token(aresponses, json_handler(token_payload()))
    add_api(aresponses, path, json_handler({}))

    with pytest.raises(PortalConnectionError, match="JSON array"):
        await call(client)


async def test_download_media(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """Media is downloaded with the signed URL as is and without a token."""
    requests: list[web.Request] = []

    async def handler(request: web.Request) -> web.StreamResponse:
        requests.append(request)
        return web.Response(body=b"file-content")

    path = "/1/2/3/4/file.jpg"
    query = (
        "response-content-disposition=attachment%3B%20filename%3Da.jpg&Signature=a~b"
    )
    aresponses.add(MEDIA_HOST, path, "GET", handler, match_querystring=False)

    content = await client.async_download_media(f"https://{MEDIA_HOST}{path}?{query}")

    assert content == b"file-content"
    (request,) = requests
    assert request.raw_path == f"{path}?{query}"
    assert "Authorization" not in request.headers


async def test_open_media(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A large file is streamed in chunks, with its type and size."""
    video = bytes(range(256)) * 1000

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(body=video, content_type="video/mp4")

    aresponses.add(MEDIA_HOST, "/video.mp4", "GET", handler)

    async with client.async_open_media(f"https://{MEDIA_HOST}/video.mp4") as stream:
        assert stream.content_type == "video/mp4"
        assert stream.content_length == len(video)
        chunks = [chunk async for chunk in stream.iter_chunks(chunk_size=65536)]

    assert b"".join(chunks) == video
    assert all(len(chunk) <= 65536 for chunk in chunks)


async def test_open_media_keeps_caller_errors(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """An error raised while handling the stream is not turned into an API error."""
    aresponses.add(MEDIA_HOST, "/file.pdf", "GET", json_handler({}))

    with pytest.raises(ValueError, match="caller"):
        async with client.async_open_media(f"https://{MEDIA_HOST}/file.pdf"):
            raise ValueError("caller")


async def _truncated(request: web.Request) -> web.StreamResponse:
    """Promise 1000 bytes, send 10 and close the connection."""
    response = web.StreamResponse(headers={"Content-Length": "1000"})
    await response.prepare(request)
    await response.write(b"0123456789")
    assert request.transport is not None
    request.transport.close()
    return response


async def test_truncated_download(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A download that breaks off is a connection error."""
    aresponses.add(MEDIA_HOST, "/file.jpg", "GET", _truncated)

    with pytest.raises(PortalConnectionError, match="Error downloading"):
        await client.async_download_media(f"https://{MEDIA_HOST}/file.jpg")


async def test_truncated_stream(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """A stream that breaks off is a connection error."""
    aresponses.add(MEDIA_HOST, "/video.mp4", "GET", _truncated)

    async with client.async_open_media(f"https://{MEDIA_HOST}/video.mp4") as stream:
        with pytest.raises(PortalConnectionError, match="Error downloading"):
            async for _chunk in stream.iter_chunks():
                pass


async def test_open_media_unreachable(client: SocialSchoolsClient) -> None:
    """A media server that cannot be reached is a connection error."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # The port is closed now, so the connection is refused.

    with pytest.raises(PortalConnectionError, match="Error downloading"):
        async with client.async_open_media(f"http://127.0.0.1:{port}/video.mp4"):
            pass


async def test_download_media_error(
    client: SocialSchoolsClient, aresponses: ResponsesMockServer
) -> None:
    """An expired or missing file is a connection error."""
    aresponses.add(MEDIA_HOST, "/file.jpg", "GET", status_handler(403))

    with pytest.raises(PortalConnectionError, match="403"):
        await client.async_download_media(f"https://{MEDIA_HOST}/file.jpg")
