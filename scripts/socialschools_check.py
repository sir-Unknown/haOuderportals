"""Check the Social Schools client against the live API.

Run it through `scripts/live_check.py socialschools`. Prints only counts, type
and status numbers and file extensions: no names, texts or URLs, so the output
can be shared. Asks for the username and password, so they do not end up in the
shell history.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Awaitable, Iterable
from datetime import UTC, datetime, timedelta
import getpass
from pathlib import PurePosixPath

from custom_components.ouderportals.clients.errors import PortalError
from custom_components.ouderportals.clients.socialschools import (
    Media,
    MeetingSet,
    SocialSchoolsAuth,
    SocialSchoolsClient,
    Topic,
)
from custom_components.ouderportals.clients.socialschools.const import (
    EVENTS_PATH,
    NOTIFICATION_STATS_PATH,
)
from scripts import timing

failures: list[str] = []
media_kinds: defaultdict[int | None, set[str]] = defaultdict(set)
media_found: list[Media] = []


async def check[T](name: str, awaitable: Awaitable[T]) -> T | None:
    """Run one call and print whether it worked."""
    mark = timing.TIMER.mark()
    try:
        value = await awaitable
    except PortalError as err:
        print(f"FAIL {name}: {err}")
        timing.TIMER.report(mark)
        failures.append(name)
        return None
    print(f"OK   {name}")
    timing.TIMER.report(mark)
    return value


def info(text: str) -> None:
    """Print a finding."""
    print(f"       {text}")


def note_media(items: Iterable[Media]) -> None:
    """Remember the type and extension of each file."""
    for media in items:
        media_kinds[media.type].add(PurePosixPath(media.file_name or "").suffix.lower())
        if media.full_path:
            media_found.append(media)


async def investigate_message_order(
    client: SocialSchoolsClient, rt: int, sid: int, inbox_id: int, topics: list[Topic]
) -> None:
    """Find a topic with several messages and show the order of its messages."""
    for topic in topics[:30]:
        if topic.id is None:
            continue
        try:
            messages = await client.async_get_topic_messages(
                rt, sid, inbox_id, topic.id, limit=50
            )
        except PortalError as err:
            print(f"FAIL messages of a topic: {err}")
            failures.append("message order")
            return
        if (messages.total_count or 0) < 3:
            continue
        created = [m.created.isoformat() if m.created else "" for m in messages.values]
        order = (
            "oldest first"
            if created == sorted(created)
            else "newest first"
            if created == sorted(created, reverse=True)
            else "mixed"
        )
        print(f"OK   message order: {order}")
        info(f"total {messages.total_count}, on page {len(created)}")
        info(f"first on page: {created[:2]}, last on page: {created[-2:]}")
        if (messages.total_count or 0) > 2:
            first_two = await client.async_get_topic_messages(
                rt, sid, inbox_id, topic.id, limit=2
            )
            first = [
                m.created.isoformat() if m.created else None for m in first_two.values
            ]
            info(f"offset 0, limit 2: {first}")
        latest = topic.latest_message.id if topic.latest_message else None
        position = next(
            (i for i, m in enumerate(messages.values) if m.id == latest), None
        )
        info(f"topic.latest_message is at position {position} of the page")
        return
    print("INFO message order: no topic with 3 or more messages in the first 30")


def _day(moment: datetime | None) -> str | None:
    """Return the day of a moment, as text."""
    return moment.date().isoformat() if moment else None


def investigate_meetings(meeting_sets: list[MeetingSet], students: list[int]) -> None:
    """Show per round which meetings have a time slot."""
    for number, meeting_set in enumerate(meeting_sets, 1):
        slots = [slot for block in meeting_set.blocks for slot in block.timeslots]
        statuses = Counter(slot.status for slot in slots)
        days = sorted({slot.start.date().isoformat() for slot in slots if slot.start})
        print(f"INFO meeting round {number}:")
        info(
            f"location type of the round {meeting_set.meeting_location_type}, of the "
            f"meetings {sorted({m.meeting_location_type for m in meeting_set.meetings}, key=str)}"
        )
        info(
            f"register {_day(meeting_set.register_start)} - "
            f"{_day(meeting_set.register_end)}, slot days "
            f"{days[0] if days else None} - {days[-1] if days else None}"
        )
        info(
            f"slots {len(slots)}, by status {dict(sorted(statuses.items(), key=str))}"
            f", with a meeting id {sum(s.meeting_id is not None for s in slots)}"
        )
        meeting_ids = {m.id for m in meeting_set.meetings}
        foreign = [s for s in slots if s.meeting_id and s.meeting_id not in meeting_ids]
        info(f"slot meeting ids not in the meetings: {len(foreign)}")
        # The fields a booking sends back; a missing `timestamp` would be news.
        info(
            "slot keys for booking: "
            f"{sorted({k for s in slots for k in s.raw_data} & {'id', 'start', 'end', 'status', 'blockId', 'meetingId', 'timestamp', 'notes'})}"
        )
        for meeting in meeting_set.meetings:
            child = (
                students.index(meeting.student_id) + 1
                if meeting.student_id in students
                else "other"
            )
            planned = meeting_set.timeslots_of(meeting)
            info(
                f"meeting for child {child}: slots {len(planned)}, "
                f"keys {sorted(meeting.raw_data)}"
            )


async def main() -> None:
    """Run all checks."""
    username = getpass.getpass("Gebruikersnaam (onzichtbaar): ")
    password = getpass.getpass("Wachtwoord (onzichtbaar): ")
    now = datetime.now(UTC)

    async with timing.TIMER.session() as session:
        auth = SocialSchoolsAuth(session, username=username, password=password)
        client = SocialSchoolsClient(auth)

        mark = timing.TIMER.mark()
        user = await client.async_get_current_user()
        print("OK   sign in + current user")
        timing.TIMER.report(mark)
        info(f"roles: {[role.type for role in user.roles]}")
        role = user.roles[0]
        assert role.type is not None
        assert role.school is not None
        assert role.school.id is not None
        rt, sid = role.type, role.school.id
        students = [child.id for child in role.connections if child.id is not None]
        info(f"children: {len(students)}")
        info(
            "children with a first name: "
            f"{sum(bool(child.first_name) for child in role.connections)}"
        )

        # Are the role headers needed?
        for path, params in (
            (NOTIFICATION_STATS_PATH, None),
            (
                EVENTS_PATH,
                {"from": "2026-12-01T00:00:00Z", "until": "2027-01-01T00:00:00Z"},
            ),
        ):
            try:
                await auth.request("GET", path, params=params)
            except PortalError as err:
                print(f"INFO {path} without role headers fails: {err}")
            else:
                print(f"INFO {path} works without role headers")

        if stats := await check(
            "notification stats", client.async_get_notification_stats(rt, sid)
        ):
            info(
                f"unseen {stats.unseen_count}, new posts {stats.new_post_count}, "
                f"unseen topics {stats.topics_unseen}, inboxes {len(stats.inboxes)}"
            )

        if notifications := await check(
            "notifications", client.async_get_notifications(rt, sid, limit=25)
        ):
            info(f"total {notifications.total_count}")
            info(f"routes: {sorted({n.route or '' for n in notifications.values})}")

        if posts := await check(
            "timeline", client.async_get_community_posts(rt, sid, limit=20)
        ):
            info(f"total {posts.total_count}, on page {len(posts.values)}")
            for post in posts.values:
                note_media(post.media)

        communities = await check("communities", client.async_get_communities(rt, sid))
        if communities:
            info(f"total {communities.total_count}")
            info(f"types: {sorted({c.type for c in communities.values}, key=str)}")
        if archived := await check(
            "archived communities", client.async_get_archived_communities(rt, sid)
        ):
            info(f"total {archived.total_count}")

        community_id = (
            next((c.id for c in communities.values if c.id is not None), None)
            if communities
            else None
        )
        album_post_id = None
        if community_id is not None:
            if group_posts := await check(
                "timeline of one community",
                client.async_get_community_posts(rt, sid, community_id=community_id),
            ):
                info(f"total {group_posts.total_count}")
            if albums := await check(
                "media albums",
                client.async_get_community_media(rt, sid, community_id),
            ):
                info(f"total {albums.total_count}")
                album_post_id = next(
                    (a.post.id for a in albums.values if a.post and a.post.id), None
                )
            if documents := await check(
                "documents",
                client.async_get_community_documents(rt, sid, community_id),
            ):
                info(f"total {documents.total_count}")
                note_media(d.document for d in documents.values if d.document)

        if album_post_id is not None and (
            album_post := await check(
                "post of an album",
                client.async_get_community_post(rt, sid, album_post_id),
            )
        ):
            info(f"media in post: {len(album_post.media)}")
            note_media(album_post.media)

        if events := await check(
            "events (last 30 days to next 90)",
            client.async_get_events(
                rt, sid, now - timedelta(days=30), now + timedelta(days=90)
            ),
        ):
            info(f"count {len(events)}, all-day {sum(bool(e.all_day) for e in events)}")
            info(f"types: {sorted({e.type for e in events}, key=str)}")

        if inboxes := await check("inboxes", client.async_get_inboxes(rt, sid)):
            info(f"total {inboxes.total_count}")
            inbox_id = next((i.id for i in inboxes.values if i.id is not None), None)
            if inbox_id is not None and (
                topics := await check(
                    "topics", client.async_get_topics(rt, sid, inbox_id, limit=20)
                )
            ):
                info(f"total {topics.total_count}")
                for topic in topics.values:
                    if topic.latest_message:
                        note_media(topic.latest_message.media)
                await investigate_message_order(
                    client, rt, sid, inbox_id, topics.values
                )

        if types := await check(
            "absence report types", client.async_get_absence_report_types(rt, sid)
        ):
            info(
                f"count {len(types)}, need an end: "
                f"{sum(t.require_end_date is True for t in types)}"
            )

        for include_all in (False, True):
            if current := await check(
                f"current absences (include_all={include_all})",
                client.async_get_current_absence_reports(
                    rt, sid, include_all=include_all
                ),
            ):
                info(f"total {current.total_count}")

        for student_id in students:
            if absences := await check(
                f"absences of child {students.index(student_id) + 1} (last year)",
                client.async_get_student_absence_reports(
                    rt, sid, student_id, now - timedelta(days=365), now
                ),
            ):
                info(f"total {absences.total_count}")
            if leave := await check(
                f"leave reports of child {students.index(student_id) + 1}",
                client.async_get_student_leave_reports(rt, sid, student_id),
            ):
                info(
                    f"count {len(leave)}, statuses "
                    f"{sorted({r.status for r in leave}, key=str)}, report types "
                    f"{sorted({r.report_type for r in leave}, key=str)}"
                )

        if meeting_sets := await check(
            "parent meetings", client.async_get_parent_meetings(rt, sid)
        ):
            slots = [
                slot
                for meeting_set in meeting_sets
                for block in meeting_set.blocks
                for slot in block.timeslots
            ]
            info(
                f"rounds {len(meeting_sets)}, time slots {len(slots)}, meetings "
                f"{sum(len(m.meetings) for m in meeting_sets)}"
            )
            investigate_meetings(meeting_sets, students)

        print("INFO media type -> extensions:")
        for media_type, extensions in sorted(media_kinds.items(), key=str):
            info(f"{media_type}: {sorted(extensions)}")

        image = next((m for m in media_found if m.is_image), None)
        if (
            image is not None
            and image.full_path
            and (
                content := await check(
                    "download an image", client.async_download_media(image.full_path)
                )
            )
        ):
            info(f"{len(content)} bytes")
        other = next((m for m in media_found if not m.is_image), None)
        if other is not None and other.full_path:
            try:
                async with client.async_open_media(other.full_path) as stream:
                    size = 0
                    async for chunk in stream.iter_chunks():
                        size += len(chunk)
            except PortalError as err:
                print(f"FAIL stream a non-image file: {err}")
                failures.append("stream")
            else:
                print("OK   stream a non-image file")
                info(
                    f"type {other.type}, {stream.content_type}, {size} bytes "
                    f"(Content-Length {stream.content_length})"
                )

    print()
    print(f"{len(failures)} failed: {failures}" if failures else "All calls worked.")
