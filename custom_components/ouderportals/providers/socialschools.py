"""The provider of school (Social Schools)."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from aiohttp import ClientSession

from ..clients.media import MediaStream
from ..clients.socialschools import (
    AbsenceReport,
    CommunityPost,
    Event,
    Media,
    MeetingLocationType,
    MeetingSet,
    Person,
    RoleType,
    SocialSchoolsAuth,
    SocialSchoolsClient,
    Topic,
    User,
)
from ..clients.times import TIME_ZONE
from .model import (
    AGENDA_AHEAD,
    AGENDA_PAST,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    Account,
    AgendaItem,
    Attachment,
    BookingKind,
    BookingOption,
    Child,
    ItemKind,
    Message,
    MessageKind,
    Provider,
    Service,
    Snapshot,
    UnknownItemError,
    newest_first,
    sort_agenda,
)
from .text import conversation, html_to_text

# How many posts and conversations per inbox an update reads.
POST_LIMIT = 20
TOPIC_LIMIT = 10
# How many messages of a conversation `async_get_message` reads.
TOPIC_MESSAGE_LIMIT = 50


@dataclass(frozen=True, slots=True)
class _Role:
    """A parent role at a school: what the API calls need."""

    role_type_id: int
    school_id: int
    children: tuple[Person, ...]


class SocialSchoolsProvider(Provider):
    """A parent account of Social Schools."""

    service = Service.SOCIALSCHOOLS

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the credentials and the refresh token."""
        super().__init__(session, config)
        self._auth = SocialSchoolsAuth(
            session,
            username=config.get(CONF_USERNAME),
            password=config.get(CONF_PASSWORD),
            token=config.get(CONF_TOKEN),
        )
        self._client = SocialSchoolsClient(self._auth)
        self._roles: list[_Role] = []

    @property
    def token(self) -> str | None:
        """Return the refresh token."""
        return self._auth.token

    async def async_login(self, code: str | None = None) -> Account:
        """Sign in and return the user."""
        user = await self._client.async_get_current_user()
        schools = sorted(
            {
                name
                for role in user.roles
                if role.type == RoleType.PARENT
                and role.school
                and (name := (role.school.name or "").strip())
            }
        )
        return Account(
            id=str(user.user_profile_id), title=", ".join(schools) or "Social Schools"
        )

    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the children, events, absences, meetings, posts and conversations."""
        self._roles = _parent_roles(await self._client.async_get_current_user())
        agenda: list[AgendaItem] = []
        messages: list[Message] = []
        counters: dict[str, int] = {}
        for role in self._roles:
            agenda += await self._async_agenda(role, now)
            messages += await self._async_messages(role)
            stats = await self._client.async_get_notification_stats(
                role.role_type_id, role.school_id
            )
            for key, value in (
                ("unread_notifications", stats.unseen_count),
                ("new_posts", stats.new_post_count),
                ("unread_conversations", stats.topics_unseen),
            ):
                counters[key] = counters.get(key, 0) + (value or 0)
        return Snapshot(
            children=tuple(
                Child(id=str(person.id), name=_first_name(person.display_name))
                for role in self._roles
                for person in role.children
            ),
            agenda=tuple(sort_agenda(agenda)),
            messages=tuple(newest_first(messages)),
            counters=counters,
        )

    async def async_get_message(self, uid: str) -> Message:
        """Return a message; a conversation with all its messages."""
        message = await super().async_get_message(uid)
        if message.kind is not MessageKind.CONVERSATION:
            return message
        extra = message.extra
        result = await self._client.async_get_topic_messages(
            extra["role_type_id"],
            extra["school_id"],
            extra["inbox_id"],
            extra["topic_id"],
            limit=TOPIC_MESSAGE_LIMIT,
        )
        files = [
            file
            for item in result.values
            for file in self._files(f"{uid}/{item.id}", item.media)
        ]
        text = conversation(
            (
                item.created,
                item.created_by.display_name if item.created_by else None,
                html_to_text(item.body) or item.preview,
            )
            for item in result.values
        )
        return replace(
            message,
            text=text or message.text,
            attachments=tuple(files) or message.attachments,
        )

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Report a child absent, for a type of absence that `reason` names."""
        role = self._role_of(child_id)
        types = await self._client.async_get_absence_report_types(
            role.role_type_id, role.school_id
        )
        wanted = (reason or "").strip().lower()
        report_type = next(
            (t for t in types if (t.description or "").strip().lower() == wanted),
            types[0] if len(types) == 1 and not wanted else None,
        )
        if report_type is None:
            options = ", ".join(t.description or str(t.id) for t in types)
            msg = f"Give one of the reasons of the school: {options}"
            raise ValueError(msg)
        report = await self._client.async_report_absence(
            role.role_type_id,
            role.school_id,
            [int(child_id)],
            report_type,
            start,
            end=end,
        )
        return [f"absence-{report.id}"] if report and report.id is not None else []

    async def async_respond(self, uid: str, child_id: str, *, accepted: bool) -> None:
        """Cancel a booked parent-teacher meeting; book one with the options."""
        prefix, _, ids = uid.partition("-")
        set_id, _, meeting_id = ids.partition("-")
        if prefix != "meeting" or not set_id.isdigit() or not meeting_id.isdigit():
            raise UnknownItemError(uid)
        if accepted:
            msg = "Book a time slot of the booking options instead"
            raise ValueError(msg)
        role = self._role_of(child_id)
        rt, school = role.role_type_id, role.school_id
        for meeting_set in await self._client.async_get_parent_meetings(rt, school):
            if meeting_set.id != int(set_id):
                continue
            for meeting in meeting_set.meetings:
                if (
                    meeting.id == int(meeting_id)
                    and str(meeting.student_id) == child_id
                ):
                    for slot in meeting_set.timeslots_of(meeting):
                        await self._client.async_cancel_parent_meeting(
                            rt, school, meeting_set, slot
                        )
                    return
        raise UnknownItemError(uid)

    async def _async_booking_options(
        self, child_id: str, start: date, end: date
    ) -> list[tuple[BookingOption, Any]]:
        """Return the free time slots of the open meeting rounds of a child.

        Where parents choose the location, each slot is offered on premises
        and by video.
        """
        role = self._role_of(child_id)
        now = datetime.now(UTC)
        options: list[tuple[BookingOption, Any]] = []
        for meeting_set in await self._client.async_get_parent_meetings(
            role.role_type_id, role.school_id
        ):
            meeting = next(
                (m for m in meeting_set.meetings if str(m.student_id) == child_id), None
            )
            if meeting is None or not _open(meeting_set, now):
                continue
            locations: tuple[MeetingLocationType | None, ...] = (
                (MeetingLocationType.ON_PREMISES, MeetingLocationType.VIDEO)
                if meeting_set.meeting_location_type
                == MeetingLocationType.PARENTS_CHOOSE
                else (None,)
            )
            for block in meeting_set.blocks:
                for slot in block.timeslots:
                    slot_start = slot.start
                    if (
                        not slot.available
                        or slot.id is None
                        or slot_start is None
                        or not start <= slot_start.astimezone(TIME_ZONE).date() <= end
                    ):
                        continue
                    for location in locations:
                        option = _meeting_option(
                            meeting_set,
                            slot.id,
                            start=slot_start,
                            end=slot.end,
                            child_id=child_id,
                            location=location,
                        )
                        payload = (role, meeting_set, slot, meeting, location)
                        options.append((option, payload))
        return options

    async def _async_book(
        self, option: BookingOption, payload: Any, remarks: str | None
    ) -> list[str]:
        """Book the time slot; a meeting that has one moves to it."""
        role, meeting_set, slot, meeting, location = payload
        await self._client.async_book_parent_meeting(
            role.role_type_id,
            role.school_id,
            meeting_set,
            slot,
            meeting,
            location_type=location,
        )
        return [f"meeting-{meeting_set.id}-{meeting.id}"]

    def _role_of(self, child_id: str) -> _Role:
        """Return the parent role of a child of the last update."""
        role = next(
            (r for r in self._roles for p in r.children if str(p.id) == child_id),
            None,
        )
        if role is None:
            msg = f"Unknown child {child_id}"
            raise ValueError(msg)
        return role

    def _open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        return self._client.async_open_media(url)

    async def _async_agenda(self, role: _Role, now: datetime) -> list[AgendaItem]:
        rt, school = role.role_type_id, role.school_id
        events = await self._client.async_get_events(
            rt, school, now - AGENDA_PAST, now + AGENDA_AHEAD
        )
        reports = await self._client.async_get_current_absence_reports(rt, school)
        meetings = await self._client.async_get_parent_meetings(rt, school)
        return [
            *(item for event in events if (item := _event(event))),
            *(item for report in reports.values if (item := _absence(report))),
            *(item for meeting_set in meetings for item in _meetings(meeting_set)),
        ]

    async def _async_messages(self, role: _Role) -> list[Message]:
        rt, school = role.role_type_id, role.school_id
        posts = await self._client.async_get_community_posts(
            rt, school, limit=POST_LIMIT
        )
        messages = [message for post in posts.values if (message := self._post(post))]
        inboxes = await self._client.async_get_inboxes(rt, school)
        for inbox in inboxes.values:
            if inbox.id is None or inbox.archived:
                continue
            topics = await self._client.async_get_topics(
                rt, school, inbox.id, limit=TOPIC_LIMIT
            )
            messages += [
                message
                for topic in topics.values
                if (message := _topic(topic, role, inbox.id))
            ]
        return messages

    def _post(self, post: CommunityPost) -> Message | None:
        if post.id is None:
            return None
        uid = f"post-{post.id}"
        return Message(
            uid=uid,
            kind=MessageKind.POST,
            title=post.title,
            text=html_to_text(post.body),
            sender=post.author.display_name if post.author else None,
            sent_at=post.created,
            attachments=tuple(self._files(uid, post.media)),
            extra={
                "groups": [c.name for c in post.communities if c.name],
                "urgent": post.urgent,
            },
        )

    def _files(self, prefix: str, media: list[Media]) -> list[Attachment]:
        return [
            attachment
            for index, item in enumerate(media)
            if (
                attachment := self._attachment(
                    f"{prefix}/{index}", item.full_path, item.file_name, None
                )
            )
        ]


def _parent_roles(user: User) -> list[_Role]:
    """Return the parent roles at a school, with their children."""
    return [
        _Role(
            role_type_id=role.type,
            school_id=role.school.id,
            children=tuple(
                person
                for person in role.connections
                if person.id is not None and person.role_type == RoleType.STUDENT
            ),
        )
        for role in user.roles
        if role.type == RoleType.PARENT
        and role.type is not None
        and role.school is not None
        and role.school.id is not None
    ]


def _first_name(display_name: str | None) -> str | None:
    """Return the first name of a child, like `Sam` of `Sam de Vries`.

    The other portals name a child by first name; Social Schools only sends
    the display name, first name first.
    """
    words = (display_name or "").split()
    return words[0] if words else None


def _span(
    start: datetime, end: datetime | None, all_day: bool | None
) -> tuple[datetime | date, datetime | date]:
    """Return the start and end of an item; all-day ones as days.

    An all-day item starts at midnight UTC of its first day; its end is
    taken as exclusive, and at least the day after the start.
    """
    if not all_day:
        return start, end or start
    first = start.astimezone(UTC).date()
    last = end.astimezone(UTC).date() if end else first
    if end is not None and end.astimezone(UTC).time() != time.min:
        last += timedelta(days=1)
    return first, max(last, first + timedelta(days=1))


def _event(event: Event) -> AgendaItem | None:
    if event.id is None or event.start is None:
        return None
    start, end = _span(event.start, event.end, event.all_day)
    return AgendaItem(
        uid=f"event-{event.id}",
        kind=ItemKind.EVENT,
        summary=event.title or "Activiteit",
        start=start,
        end=end,
        description=html_to_text(event.description),
        location=event.location,
        extra={
            "type": event.type,
            "groups": [c.name for c in event.communities if c.name],
        },
    )


def _absence(report: AbsenceReport) -> AgendaItem | None:
    if report.id is None or report.start is None:
        return None
    start, end = _span(report.start, report.end, report.all_day)
    reason = report.type.description if report.type else None
    student = report.student.id if report.student else None
    child_ids = [str(i) for i in report.student_ids] or (
        [str(student)] if student is not None else []
    )
    return AgendaItem(
        uid=f"absence-{report.id}",
        kind=ItemKind.ABSENCE,
        summary=f"Afwezig: {reason}" if reason else "Afwezig",
        start=start,
        end=end,
        child_ids=tuple(child_ids),
        extra={"reason": reason, "open_ended": report.end is None},
    )


# The option ID suffix and summary suffix of a location parents choose.
_LOCATIONS = {
    MeetingLocationType.ON_PREMISES: ("-school", " (op school)"),
    MeetingLocationType.VIDEO: ("-video", " (video)"),
}


def _open(meeting_set: MeetingSet, now: datetime) -> bool:
    """Return whether parents can book in the round now, as far as known."""
    opens, closes = meeting_set.register_start, meeting_set.register_end
    return (opens is None or opens <= now) and (closes is None or now <= closes)


def _meeting_option(
    meeting_set: MeetingSet,
    slot_id: int,
    *,
    start: datetime,
    end: datetime | None,
    child_id: str,
    location: MeetingLocationType | None,
) -> BookingOption:
    key, label = _LOCATIONS.get(location, ("", "")) if location else ("", "")
    return BookingOption(
        id=f"meeting-{meeting_set.id}-{slot_id}{key}",
        kind=BookingKind.MEETING,
        child_id=child_id,
        summary=f"{meeting_set.title or 'Oudergesprek'}{label}",
        start=start,
        end=end or start,
        extra={"description": html_to_text(meeting_set.description)},
    )


def _meetings(meeting_set: MeetingSet) -> list[AgendaItem]:
    return [
        AgendaItem(
            uid=f"meeting-{meeting_set.id}-{meeting.id}",
            kind=ItemKind.MEETING,
            summary=meeting_set.title or "Oudergesprek",
            start=slot.start,
            end=slot.end or slot.start,
            child_ids=(str(meeting.student_id),)
            if meeting.student_id is not None
            else (),
            description=html_to_text(meeting_set.description),
        )
        for meeting in meeting_set.meetings
        for slot in meeting_set.timeslots_of(meeting)
        if slot.start is not None
    ]


def _topic(topic: Topic, role: _Role, inbox_id: int) -> Message | None:
    if topic.id is None:
        return None
    latest = topic.latest_message
    return Message(
        uid=f"topic-{inbox_id}-{topic.id}",
        kind=MessageKind.CONVERSATION,
        title=topic.title,
        text=(html_to_text(latest.preview) if latest else None),
        sender=latest.created_by.display_name if latest and latest.created_by else None,
        sent_at=(latest.created if latest else None) or topic.created,
        unread=topic.unseen_count > 0 if topic.unseen_count is not None else None,
        extra={
            "role_type_id": role.role_type_id,
            "school_id": role.school_id,
            "inbox_id": inbox_id,
            "topic_id": topic.id,
        },
    )
