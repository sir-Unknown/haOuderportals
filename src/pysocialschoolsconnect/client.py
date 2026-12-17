"""Client for the Social Schools API."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime

from .auth import MediaStream, SocialSchoolsAuth, _as_list, _as_object
from .const import (
    ARCHIVED_COMMUNITIES_PATH,
    COMMUNITIES_PATH,
    COMMUNITY_DOCUMENTS_PATH,
    COMMUNITY_MEDIA_PATH,
    COMMUNITY_POST_PATH,
    COMMUNITY_POSTS_PATH,
    COMMUNITY_TIMELINE_PATH,
    CURRENT_ABSENCE_REPORTS_PATH,
    CURRENT_USER_PATH,
    EVENTS_PATH,
    INBOX_TOPICS_PATH,
    INBOXES_PATH,
    NOTIFICATION_STATS_PATH,
    NOTIFICATIONS_PATH,
    PARENT_MEETINGS_PATH,
    STUDENT_ABSENCE_REPORTS_PATH,
    STUDENT_LEAVE_REPORTS_PATH,
    TOPIC_MESSAGES_PATH,
)
from .models import (
    AbsenceReports,
    Communities,
    CommunityPost,
    CommunityPosts,
    Documents,
    Event,
    Inboxes,
    LeaveReport,
    MediaAlbums,
    MeetingSet,
    Messages,
    Notifications,
    NotificationStats,
    Topics,
    User,
)


def _role_headers(role_type_id: int, school_id: int) -> dict[str, str]:
    """Return the headers that select the role of the user at a school."""
    return {"roletypeid": str(role_type_id), "schoolid": str(school_id)}


def _api_datetime(value: datetime) -> str:
    """Return a timestamp as the API expects it; naive values are local time."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _api_bool(value: bool) -> str:
    """Return a boolean as the API expects it."""
    return "true" if value else "false"


def _page(offset: int, limit: int) -> dict[str, str]:
    """Return the query parameters that select a page."""
    return {"offset": str(offset), "limit": str(limit)}


class SocialSchoolsClient:
    """Talk to the Social Schools API.

    Most calls act for one role of the user at a school: take `role_type_id`
    and `school_id` from a `Role` of the user (`role.type`, `role.school.id`).
    Student IDs are the IDs of the role's `connections`.
    """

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
        community_id: int | None = None,
        offset: int = 0,
        limit: int = 10,
        filter_type: int = 0,
    ) -> CommunityPosts:
        """Return a page of community posts, of all or of one community."""
        path = (
            COMMUNITY_POSTS_PATH
            if community_id is None
            else COMMUNITY_TIMELINE_PATH.format(community_id=community_id)
        )
        data = await self.auth.request(
            "GET",
            path,
            headers=_role_headers(role_type_id, school_id),
            params={**_page(offset, limit), "filterType": str(filter_type)},
        )
        return CommunityPosts(_as_object(data, "community posts"))

    async def async_get_community_post(
        self, role_type_id: int, school_id: int, post_id: int
    ) -> CommunityPost:
        """Return a community post, like the post of a `MediaAlbum`.

        Use it for the media of an album, or for fresh media URLs.
        """
        data = await self.auth.request(
            "GET",
            COMMUNITY_POST_PATH.format(post_id=post_id),
            headers=_role_headers(role_type_id, school_id),
        )
        return CommunityPost(_as_object(data, "community post"))

    async def async_get_communities(
        self, role_type_id: int, school_id: int, *, show_all: bool = False
    ) -> Communities:
        """Return the communities (groups) of the user."""
        data = await self.auth.request(
            "GET",
            COMMUNITIES_PATH,
            headers=_role_headers(role_type_id, school_id),
            params={"showAll": _api_bool(show_all)},
        )
        return Communities(_as_object(data, "communities"))

    async def async_get_archived_communities(
        self, role_type_id: int, school_id: int
    ) -> Communities:
        """Return the archived communities of the user."""
        data = await self.auth.request(
            "GET",
            ARCHIVED_COMMUNITIES_PATH,
            headers=_role_headers(role_type_id, school_id),
        )
        return Communities(_as_object(data, "archived communities"))

    async def async_get_community_media(
        self,
        role_type_id: int,
        school_id: int,
        community_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> MediaAlbums:
        """Return a page of the media albums (posts with media) of a community."""
        data = await self.auth.request(
            "GET",
            COMMUNITY_MEDIA_PATH.format(community_id=community_id),
            headers=_role_headers(role_type_id, school_id),
            params=_page(offset, limit),
        )
        return MediaAlbums(_as_object(data, "community media"))

    async def async_get_community_documents(
        self,
        role_type_id: int,
        school_id: int,
        community_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> Documents:
        """Return a page of the documents shared in a community."""
        data = await self.auth.request(
            "GET",
            COMMUNITY_DOCUMENTS_PATH.format(community_id=community_id),
            headers=_role_headers(role_type_id, school_id),
            params=_page(offset, limit),
        )
        return Documents(_as_object(data, "community documents"))

    async def async_get_notifications(
        self, role_type_id: int, school_id: int, *, offset: int = 0, limit: int = 10
    ) -> Notifications:
        """Return a page of the notifications of the user."""
        data = await self.auth.request(
            "GET",
            NOTIFICATIONS_PATH,
            headers=_role_headers(role_type_id, school_id),
            params=_page(offset, limit),
        )
        return Notifications(_as_object(data, "notifications"))

    async def async_get_notification_stats(
        self, role_type_id: int, school_id: int
    ) -> NotificationStats:
        """Return the counters of unseen notifications, posts and messages."""
        data = await self.auth.request(
            "GET",
            NOTIFICATION_STATS_PATH,
            headers=_role_headers(role_type_id, school_id),
        )
        return NotificationStats(_as_object(data, "notification stats"))

    async def async_get_events(
        self, role_type_id: int, school_id: int, start: datetime, end: datetime
    ) -> list[Event]:
        """Return the calendar events between `start` and `end`."""
        data = await self.auth.request(
            "GET",
            EVENTS_PATH,
            headers=_role_headers(role_type_id, school_id),
            params={"from": _api_datetime(start), "until": _api_datetime(end)},
        )
        return [Event(item) for item in _as_list(data, "events")]

    async def async_get_inboxes(self, role_type_id: int, school_id: int) -> Inboxes:
        """Return the message inboxes of the user."""
        data = await self.auth.request(
            "GET", INBOXES_PATH, headers=_role_headers(role_type_id, school_id)
        )
        return Inboxes(_as_object(data, "inboxes"))

    async def async_get_topics(
        self,
        role_type_id: int,
        school_id: int,
        inbox_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> Topics:
        """Return a page of the topics (conversations) in an inbox."""
        data = await self.auth.request(
            "GET",
            INBOX_TOPICS_PATH.format(inbox_id=inbox_id),
            headers=_role_headers(role_type_id, school_id),
            params=_page(offset, limit),
        )
        return Topics(_as_object(data, "topics"))

    async def async_get_topic_messages(
        self,
        role_type_id: int,
        school_id: int,
        inbox_id: int,
        topic_id: str,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> Messages:
        """Return a page of the messages in a topic, newest first.

        `topic_id` is `Topic.id`; offset 0 gives the newest messages.
        """
        data = await self.auth.request(
            "GET",
            TOPIC_MESSAGES_PATH.format(inbox_id=inbox_id, topic_id=topic_id),
            headers=_role_headers(role_type_id, school_id),
            params=_page(offset, limit),
        )
        return Messages(_as_object(data, "messages"))

    async def async_get_current_absence_reports(
        self,
        role_type_id: int,
        school_id: int,
        *,
        include_all: bool = False,
        offset: int = 0,
        limit: int = 10,
    ) -> AbsenceReports:
        """Return a page of the absence reports that apply now.

        With `include_all`, earlier reports are included too.
        """
        data = await self.auth.request(
            "GET",
            CURRENT_ABSENCE_REPORTS_PATH,
            headers=_role_headers(role_type_id, school_id),
            params={"includeAll": _api_bool(include_all), **_page(offset, limit)},
        )
        return AbsenceReports(_as_object(data, "absence reports"))

    async def async_get_student_absence_reports(
        self,
        role_type_id: int,
        school_id: int,
        student_id: int,
        start: datetime,
        end: datetime,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> AbsenceReports:
        """Return a page of a student's absence reports between `start` and `end`."""
        data = await self.auth.request(
            "GET",
            STUDENT_ABSENCE_REPORTS_PATH.format(student_id=student_id),
            headers=_role_headers(role_type_id, school_id),
            params={
                "from": _api_datetime(start),
                "until": _api_datetime(end),
                **_page(offset, limit),
            },
        )
        return AbsenceReports(_as_object(data, "absence reports"))

    async def async_get_student_leave_reports(
        self, role_type_id: int, school_id: int, student_id: int
    ) -> list[LeaveReport]:
        """Return the requests for leave of absence for a student."""
        data = await self.auth.request(
            "GET",
            STUDENT_LEAVE_REPORTS_PATH.format(student_id=student_id),
            headers=_role_headers(role_type_id, school_id),
        )
        return [LeaveReport(item) for item in _as_list(data, "leave reports")]

    async def async_get_parent_meetings(
        self, role_type_id: int, school_id: int
    ) -> list[MeetingSet]:
        """Return the rounds of parent-teacher meetings of the user's children."""
        data = await self.auth.request(
            "GET",
            PARENT_MEETINGS_PATH,
            headers=_role_headers(role_type_id, school_id),
        )
        return [MeetingSet(item) for item in _as_list(data, "parent meetings")]

    async def async_download_media(self, url: str) -> bytes:
        """Download an attachment or thumbnail, like `Media.full_path`.

        The URLs expire; get the post or message again for fresh ones. For
        large files, like videos, use `async_open_media` instead.
        """
        return await self.auth.download(url)

    def async_open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        """Stream an attachment, without holding all of it in memory.

        async with client.async_open_media(media.full_path) as stream:
            async for chunk in stream.iter_chunks():
                ...
        """
        return self.auth.open_media(url)
