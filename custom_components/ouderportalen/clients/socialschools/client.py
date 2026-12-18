"""Client for the Social Schools API."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from .auth import MediaStream, SocialSchoolsAuth, _as_list, _as_object
from .const import (
    ABSENCE_REPORT_CLOSE_PATH,
    ABSENCE_REPORT_PATH,
    ABSENCE_REPORT_TYPES_PATH,
    ABSENCE_REPORTS_PATH,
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
    MEETING_LOCATION_TYPE_PATH,
    MEETING_TIMESLOT_PATH,
    MESSAGE_MAX_LENGTH,
    NOTIFICATION_STATS_PATH,
    NOTIFICATIONS_PATH,
    PARENT_MEETINGS_PATH,
    STUDENT_ABSENCE_REPORTS_PATH,
    STUDENT_LEAVE_REPORTS_PATH,
    TIMESLOT_FIELDS,
    TOPIC_MESSAGES_PATH,
)
from .enums import MeetingLocationType, TimeslotStatus
from .models import (
    AbsenceReport,
    AbsenceReports,
    AbsenceReportType,
    Communities,
    CommunityPost,
    CommunityPosts,
    Documents,
    Event,
    Inboxes,
    LeaveReport,
    MediaAlbums,
    Meeting,
    MeetingSet,
    Message,
    Messages,
    Notifications,
    NotificationStats,
    Timeslot,
    Topics,
    User,
)


def _role_headers(role_type_id: int, school_id: int) -> dict[str, str]:
    """Return the headers that select the role of the user at a school."""
    return {"roletypeid": str(role_type_id), "schoolid": str(school_id)}


def _api_datetime(value: datetime) -> str:
    """Return a timestamp as the API expects it; naive values are local time."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _api_instant(value: datetime) -> str:
    """Return a timestamp like the web app sends it: UTC, without fractions."""
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _api_day(value: date) -> str:
    """Return the start of a day like the web app sends it for all-day times."""
    return f"{value:%Y-%m-%d}T00:00:00.000Z"


def _api_bool(value: bool) -> str:
    """Return a boolean as the API expects it."""
    return "true" if value else "false"


def _absence_time(value: datetime | date, *, last_day: bool = False) -> str:
    """Return the start or end of an absence like the web app sends it.

    Whole days are midnight UTC of the day; the end of whole days is the day
    after the last one.
    """
    if isinstance(value, datetime):
        return _api_instant(value)
    return _api_day(value + timedelta(days=1) if last_day else value)


_FIXED_LOCATION_TYPES = (MeetingLocationType.ON_PREMISES, MeetingLocationType.VIDEO)


def _location_type(
    meeting_set: MeetingSet, chosen: MeetingLocationType | None
) -> MeetingLocationType:
    """Return where a meeting of the round takes place, like the web app."""
    if meeting_set.meeting_location_type in _FIXED_LOCATION_TYPES:
        return MeetingLocationType(meeting_set.meeting_location_type)
    if chosen not in _FIXED_LOCATION_TYPES:
        msg = "this round lets parents choose: pass ON_PREMISES or VIDEO"
        raise ValueError(msg)
    return chosen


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

    async def async_get_absence_report_types(
        self, role_type_id: int, school_id: int
    ) -> list[AbsenceReportType]:
        """Return the reasons to report an absence with, like sick."""
        data = await self.auth.request(
            "GET",
            ABSENCE_REPORT_TYPES_PATH,
            headers=_role_headers(role_type_id, school_id),
        )
        return [AbsenceReportType(item) for item in _as_list(data, "absence types")]

    async def async_report_absence(
        self,
        role_type_id: int,
        school_id: int,
        student_ids: Sequence[int],
        report_type: AbsenceReportType,
        start: datetime | date,
        *,
        end: datetime | date | None = None,
    ) -> AbsenceReport | None:
        """Report students absent, like sick, from `start`.

        Pass dates for whole days (`end` is the last day of absence), or
        datetimes for part of a day; naive ones are local time. Leave out
        `end` for an absence of unknown length, unless the type
        `require_end_date`s; end it later with `async_end_absence`.

        Not yet verified against a live account. Taken from the web app
        (`AbsenceEditor`): `POST /api/v1/absencereport` with `{studentIds,
        type, allDay, start, end}`, all-day times as midnight UTC of the day
        and the end as the day after the last one. Inferred: the response is
        the new report; `None` when Social Schools sends no content.

        A `SocialSchoolsConnectionError`, like a timeout, does not tell
        whether the absence was reported; it is not retried. Raises
        `ValueError` for invalid input, and `SocialSchoolsApiError` when
        Social Schools refuses it, like 409 for a student that is still
        absent without an end.
        """
        if not student_ids:
            msg = "no students to report"
            raise ValueError(msg)
        if report_type.id is None:
            msg = "report type has no ID"
            raise ValueError(msg)
        if end is None and report_type.require_end_date:
            msg = "this report type needs an end"
            raise ValueError(msg)
        all_day = not isinstance(start, datetime)
        if end is not None and isinstance(end, datetime) == all_day:
            msg = "start and end must both be dates or both be datetimes"
            raise ValueError(msg)
        if end is not None and end < start:
            msg = "end is before start"
            raise ValueError(msg)
        body: dict[str, Any] = {
            "studentIds": list(student_ids),
            "type": report_type.id,
            "allDay": all_day,
            "start": _absence_time(start),
            "end": None if end is None else _absence_time(end, last_day=True),
        }
        data = await self.auth.request(
            "POST",
            ABSENCE_REPORTS_PATH,
            headers=_role_headers(role_type_id, school_id),
            json=body,
            write=True,
        )
        return AbsenceReport(data) if isinstance(data, dict) else None

    async def async_end_absence(
        self,
        role_type_id: int,
        school_id: int,
        report: AbsenceReport,
        end: datetime | date,
    ) -> None:
        """End an absence: the student is back after `end`.

        For an all-day report pass the last day of absence, otherwise the
        time the absence ends. Not yet verified against a live account. Taken
        from the web app (`AbsenceControl`): `POST
        /api/v1/absencereport/{id}/close` with `{end}`.
        """
        if report.id is None:
            msg = "report has no ID"
            raise ValueError(msg)
        if report.all_day:
            day = end.date() if isinstance(end, datetime) else end
            value = _api_instant(
                datetime.combine(day + timedelta(days=1), time()).astimezone()
            )
        elif isinstance(end, datetime):
            value = _api_instant(end)
        else:
            msg = "end must be a datetime for a report of part of a day"
            raise ValueError(msg)
        await self.auth.request(
            "POST",
            ABSENCE_REPORT_CLOSE_PATH.format(report_id=report.id),
            headers=_role_headers(role_type_id, school_id),
            json={"end": value},
            write=True,
        )

    async def async_delete_absence(
        self, role_type_id: int, school_id: int, report_id: int
    ) -> None:
        """Delete an absence report that has not started yet.

        The web app offers it only for reports that start later. Not yet
        verified against a live account (`DELETE /api/v1/absencereport/{id}`).
        """
        await self.auth.request(
            "DELETE",
            ABSENCE_REPORT_PATH.format(report_id=report_id),
            headers=_role_headers(role_type_id, school_id),
            write=True,
        )

    async def async_send_message(
        self,
        role_type_id: int,
        school_id: int,
        inbox_id: int,
        topic_id: str,
        body: str,
    ) -> Message | None:
        """Reply in a topic (conversation) of an inbox.

        `topic_id` is `Topic.id`. Attachments are not supported. Not yet
        verified against a live account. Taken from the web app (reply
        composer): `POST /api/v1/inboxes/{inbox}/topics/{topic}/messages`
        with `{postMedia: [], media: [], body}`. Inferred: the response is
        the new message.

        A `SocialSchoolsConnectionError`, like a timeout, does not tell
        whether the message was sent; it is not retried. Raises `ValueError`
        for an empty message or one over 5000 characters.
        """
        if not body.strip():
            msg = "message must not be empty"
            raise ValueError(msg)
        if len(body) > MESSAGE_MAX_LENGTH:
            msg = f"message is longer than {MESSAGE_MAX_LENGTH} characters"
            raise ValueError(msg)
        data = await self.auth.request(
            "POST",
            TOPIC_MESSAGES_PATH.format(inbox_id=inbox_id, topic_id=topic_id),
            headers=_role_headers(role_type_id, school_id),
            json={"postMedia": [], "media": [], "body": body},
            write=True,
        )
        return Message(data) if isinstance(data, dict) else None

    async def async_book_parent_meeting(
        self,
        role_type_id: int,
        school_id: int,
        meeting_set: MeetingSet,
        timeslot: Timeslot,
        meeting: Meeting,
        *,
        location_type: MeetingLocationType | None = None,
    ) -> None:
        """Book a time slot for a meeting about a child.

        `timeslot` is a free slot of one of the `meeting_set`'s blocks
        (`available`), `meeting` one of its `meetings`. Booking another slot
        for a meeting that has one moves it.

        When the round's `meeting_location_type` is `PARENTS_CHOOSE`, pass
        `location_type`: `ON_PREMISES` or `VIDEO`. Otherwise the round's type
        applies and `location_type` is ignored. Like the web app, a type that
        differs from the meeting's is saved first, with
        `PUT /api/v1/meetings/sets/{set}/meetings/{meeting}/meetingLocationType`.

        Not yet verified against a live account. Taken from the web app
        (parent planner): `PUT /api/v1/meetings/sets/{set}/timeslots/{slot}`
        with the time slot as it was read (`id`, `start`, `end`, `blockId`,
        `timestamp`, `notes`), its `meetingId` and status `ASSIGNED`. A slot
        that another family took raises `SocialSchoolsApiError` with status
        409 or 410: read the round again and pick another one.
        """
        if not timeslot.available:
            msg = "time slot is not available"
            raise ValueError(msg)
        if meeting.id is None:
            msg = "meeting has no ID"
            raise ValueError(msg)
        if meeting_set.id is None or timeslot.id is None:
            msg = "round or time slot has no ID"
            raise ValueError(msg)
        chosen = _location_type(meeting_set, location_type)
        if chosen != meeting.meeting_location_type:
            await self.auth.request(
                "PUT",
                MEETING_LOCATION_TYPE_PATH.format(
                    set_id=meeting_set.id, meeting_id=meeting.id
                ),
                headers=_role_headers(role_type_id, school_id),
                json={"meetingLocationType": int(chosen)},
                write=True,
            )
        await self._async_put_timeslot(
            role_type_id,
            school_id,
            meeting_set,
            timeslot,
            meeting_id=meeting.id,
            status=TimeslotStatus.ASSIGNED,
        )

    async def async_cancel_parent_meeting(
        self,
        role_type_id: int,
        school_id: int,
        meeting_set: MeetingSet,
        timeslot: Timeslot,
    ) -> None:
        """Free the time slot booked for a meeting about a child.

        `timeslot` is one of `meeting_set.timeslots_of(meeting)`; the web app
        does not offer it for `locked` slots or after booking closed. Not yet
        verified against a live account; the request of
        `async_book_parent_meeting` with no meeting and status `OPEN`.
        """
        if timeslot.meeting_id is None:
            msg = "time slot is not booked for a meeting of the user"
            raise ValueError(msg)
        if timeslot.locked:
            msg = "time slot is locked"
            raise ValueError(msg)
        await self._async_put_timeslot(
            role_type_id,
            school_id,
            meeting_set,
            timeslot,
            meeting_id=None,
            status=TimeslotStatus.OPEN,
        )

    async def _async_put_timeslot(
        self,
        role_type_id: int,
        school_id: int,
        meeting_set: MeetingSet,
        timeslot: Timeslot,
        *,
        meeting_id: int | None,
        status: TimeslotStatus,
    ) -> None:
        if meeting_set.id is None or timeslot.id is None:
            msg = "round or time slot has no ID"
            raise ValueError(msg)
        body = {
            key: timeslot.raw_data[key]
            for key in TIMESLOT_FIELDS
            if key in timeslot.raw_data
        }
        body.update(meetingId=meeting_id, status=int(status))
        await self.auth.request(
            "PUT",
            MEETING_TIMESLOT_PATH.format(
                set_id=meeting_set.id, timeslot_id=timeslot.id
            ),
            headers=_role_headers(role_type_id, school_id),
            json=body,
            write=True,
        )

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
