"""Tests for the data models."""

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.ouderportals.clients.socialschools import (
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

from .conftest import POSTS, USER

PARENT = {"id": 15, "roleType": 1, "displayName": "Parent"}
TEACHER = {"id": 40, "roleType": 2, "displayName": "Teacher"}
STUDENT = {"id": 13, "roleType": 3, "displayName": "Child"}
IMAGE = {
    "id": "uuid-media",
    "type": 1,
    "fileName": "IMG_1810.jpg",
    "fullPath": "https://media.socialschools.eu/full.jpg?Signature=x",
    "thumb_sm": "",
    "thumb_md": "https://media.socialschools.eu/thumb.jpg?Signature=x",
}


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
    assert post.created == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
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


def test_role_connections() -> None:
    """The children of a parent role are exposed as people."""
    student = {**STUDENT, "displayName": "Child One", "firstName": "Child"}
    role = User({"roles": [{"id": 15, "type": 1, "connections": [student]}]}).roles[0]

    assert role.id == 15
    (child,) = role.connections
    assert child.id == 13
    assert child.role_type == 3
    assert (child.display_name, child.first_name) == ("Child One", "Child")


def test_post_details() -> None:
    """The flags and counters of a post are exposed."""
    post = CommunityPost(
        {
            "modified": None,
            "urgent": False,
            "likesCount": 4,
        }
    )

    assert post.modified is None
    assert post.urgent is False
    assert post.likes_count == 4


def test_communities() -> None:
    """Community fields, including the color, are exposed."""
    communities = Communities(
        {
            "totalCount": 1,
            "values": [
                {
                    "id": 22,
                    "type": 3,
                    "name": "Groep 3",
                    "color": {"r": 30, "g": 136, "b": 229, "hex": "#1e88e5"},
                    "created": "2021-01-11T10:22:50Z",
                    "archived": None,
                }
            ],
        }
    )

    assert communities.total_count == 1
    (community,) = communities.values
    assert community.id == 22
    assert community.type == 3
    assert community.name == "Groep 3"
    assert community.color == "#1e88e5"
    assert community.created == datetime(2021, 1, 11, 10, 22, 50, tzinfo=UTC)
    assert community.archived is None
    assert Communities({"values": [{"color": "#fff"}]}).values[0].color is None


def test_media_albums() -> None:
    """Albums expose their post, counts and thumbnails."""
    albums = MediaAlbums(
        {
            "totalCount": 1,
            "values": [
                {
                    "post": {
                        "id": 33,
                        "title": "Sportdag",
                        "created": "2025-09-25T05:27:00Z",
                        "modified": "2025-09-26T08:00:00Z",
                    },
                    "videoCount": 1,
                    "imageCount": 12,
                    "fileCount": 0,
                    "thumbnailSm": "",
                    "thumbnailMd": "https://media.socialschools.eu/md.jpg",
                }
            ],
        }
    )

    assert albums.total_count == 1
    (album,) = albums.values
    assert album.post is not None
    assert album.post.id == 33
    assert album.post.title == "Sportdag"
    assert album.post.created == datetime(2025, 9, 25, 5, 27, tzinfo=UTC)
    assert album.post.modified == datetime(2025, 9, 26, 8, 0, tzinfo=UTC)
    assert album.video_count == 1
    assert album.image_count == 12
    assert album.file_count == 0
    assert album.thumbnail_sm is None
    assert album.thumbnail_md == "https://media.socialschools.eu/md.jpg"


def test_documents() -> None:
    """Documents expose their file and the post they were shared in."""
    documents = Documents(
        {
            "totalCount": 1,
            "values": [
                {
                    "post": {"id": 28, "title": "Informatie"},
                    "document": {
                        "type": 3,
                        "fileName": "Informatiebrochure groep 3.docx",
                        "fullPath": "https://media.socialschools.eu/doc.docx",
                        "thumb_sm": "",
                    },
                }
            ],
        }
    )

    (document,) = documents.values
    assert document.post is not None
    assert document.post.id == 28
    assert document.document is not None
    assert document.document.file_name == "Informatiebrochure groep 3.docx"
    assert document.document.is_document is True
    assert document.document.is_image is False
    assert document.document.full_path == "https://media.socialschools.eu/doc.docx"
    empty = Documents({"values": [{}]}).values[0]
    assert empty.post is None
    assert empty.document is None


def test_notifications() -> None:
    """Notification fields and route arguments are exposed."""
    notifications = Notifications(
        {
            "totalCount": 1,
            "values": [
                {
                    "id": 129,
                    "title": "Ziekmelding",
                    "body": "Child is ziek gemeld",
                    "icon": None,
                    "created": "2026-11-27T19:01:05Z",
                    "route": "absence",
                    "routeArgs": {"studentId": 13, "groupId": 19},
                }
            ],
        }
    )

    assert notifications.total_count == 1
    (notification,) = notifications.values
    assert notification.id == 129
    assert notification.title == "Ziekmelding"
    assert notification.body == "Child is ziek gemeld"
    assert notification.icon is None
    assert notification.created == datetime(2026, 11, 27, 19, 1, 5, tzinfo=UTC)
    assert notification.route == "absence"
    assert notification.route_args == {"studentId": 13, "groupId": 19}
    assert Notifications({"values": [{}]}).values[0].route_args == {}


def test_post_media() -> None:
    """Attachments read empty URLs as missing."""
    post = CommunityPost({"media": [IMAGE]})

    (media,) = post.media
    assert media.type == 1
    assert media.is_image is True
    assert media.is_video is False
    assert media.is_document is False
    assert media.file_name == "IMG_1810.jpg"
    assert media.full_path == IMAGE["fullPath"]
    assert media.thumb_sm is None
    assert media.thumb_md == IMAGE["thumb_md"]


def test_notification_stats() -> None:
    """Counters, including those per inbox, are exposed."""
    stats = NotificationStats(
        {
            "unseenCount": 3,
            "lastSeen": "2026-12-17T08:00:00Z",
            "newPostCount": 2,
            "topicsUnseen": 1,
            "flaggedCount": 0,
            "inboxes": [{"id": 9, "unseen": 1}],
        }
    )

    assert stats.unseen_count == 3
    assert stats.last_seen == datetime(2026, 12, 17, 8, 0, tzinfo=UTC)
    assert stats.new_post_count == 2
    assert stats.topics_unseen == 1
    assert stats.flagged_count == 0
    (inbox,) = stats.inboxes
    assert inbox.id == 9
    assert inbox.unseen == 1


def test_event() -> None:
    """Event fields and communities are exposed."""
    event = Event(
        {
            "id": 91,
            "type": 1,
            "title": "Kerstviering",
            "description": "",
            "start": "2026-12-03T00:00:00Z",
            "end": "2026-12-04T00:00:00Z",
            "allDay": True,
            "rsvp": False,
            "location": None,
            "communities": [{"id": 22, "name": "Groep 3"}],
        }
    )

    assert event.id == 91
    assert event.type == 1
    assert event.title == "Kerstviering"
    assert event.description == ""
    assert event.start == datetime(2026, 12, 3, 0, 0, tzinfo=UTC)
    assert event.end == datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    assert event.all_day is True
    assert event.rsvp is False
    assert event.location is None
    assert [community.name for community in event.communities] == ["Groep 3"]


def test_inboxes() -> None:
    """Inbox fields are exposed."""
    inboxes = Inboxes(
        {
            "totalCount": 1,
            "values": [
                {
                    "id": 2,
                    "type": 3,
                    "displayName": "Parent",
                    "unseenCount": 1,
                    "archived": False,
                }
            ],
        }
    )

    assert inboxes.total_count == 1
    (inbox,) = inboxes.values
    assert inbox.id == 2
    assert inbox.type == 3
    assert inbox.display_name == "Parent"
    assert inbox.unseen_count == 1
    assert inbox.archived is False


def test_topics() -> None:
    """Topics expose their latest message, its sender and attachments."""
    topics = Topics(
        {
            "totalCount": 1,
            "values": [
                {
                    "id": "uuid-topic",
                    "parentTopicId": None,
                    "title": "Schoolreis",
                    "type": 1,
                    "topicType": 2,
                    "created": "2026-11-22T10:53:00Z",
                    "createdBy": TEACHER,
                    "unseenCount": 1,
                    "participants": [TEACHER],
                    "latestMessage": {
                        "id": "uuid-message",
                        "preview": "Preview",
                        "body": "<p>Body</p>",
                        "created": "2026-11-22T10:53:00Z",
                        "createdBy": TEACHER,
                        "media": [IMAGE],
                    },
                }
            ],
        }
    )

    assert topics.total_count == 1
    (topic,) = topics.values
    assert topic.id == "uuid-topic"
    assert topic.parent_topic_id is None
    assert topic.title == "Schoolreis"
    assert topic.type == 1
    assert topic.topic_type == 2
    assert topic.created == datetime(2026, 11, 22, 10, 53, tzinfo=UTC)
    assert topic.created_by is not None
    assert topic.created_by.display_name == "Teacher"
    assert topic.unseen_count == 1
    assert [person.id for person in topic.participants] == [40]
    message = topic.latest_message
    assert message is not None
    assert message.id == "uuid-message"
    assert message.preview == "Preview"
    assert message.body == "<p>Body</p>"
    assert message.created == datetime(2026, 11, 22, 10, 53, tzinfo=UTC)
    assert message.created_by is not None
    assert message.created_by.role_type == 2
    assert [media.file_name for media in message.media] == ["IMG_1810.jpg"]


def test_messages() -> None:
    """The messages of a topic expose their sender and attachments."""
    messages = Messages(
        {
            "totalCount": 2,
            "values": [
                {
                    "id": "uuid-message",
                    "body": "<p>Body</p>",
                    "createdBy": PARENT,
                    "media": [IMAGE],
                }
            ],
        }
    )

    assert messages.total_count == 2
    (message,) = messages.values
    assert message.id == "uuid-message"
    assert message.body == "<p>Body</p>"
    assert message.created_by is not None
    assert message.created_by.id == 15
    assert [media.is_image for media in message.media] == [True]


def test_absence_reports() -> None:
    """Absence reports expose their type, student and reporting parent."""
    reports = AbsenceReports(
        {
            "totalCount": 1,
            "values": [
                {
                    "id": 14,
                    "type": {"id": 20, "description": "Ziek", "requireEndDate": False},
                    "start": "2026-11-18T07:00:00Z",
                    "end": "2026-11-24T14:00:00Z",
                    "allDay": True,
                    "created": "2026-11-18T09:14:47Z",
                    "student": STUDENT,
                    "parent": PARENT,
                    "studentIds": ["13"],
                }
            ],
        }
    )

    assert reports.total_count == 1
    (report,) = reports.values
    assert report.id == 14
    assert report.type is not None
    assert report.type.id == 20
    assert report.type.description == "Ziek"
    assert report.type.require_end_date is False
    assert report.start == datetime(2026, 11, 18, 7, 0, tzinfo=UTC)
    assert report.end == datetime(2026, 11, 24, 14, 0, tzinfo=UTC)
    assert report.all_day is True
    assert report.created == datetime(2026, 11, 18, 9, 14, 47, tzinfo=UTC)
    assert report.student is not None
    assert report.student.display_name == "Child"
    assert report.parent is not None
    assert report.parent.id == 15
    assert report.student_ids == [13]


def test_leave_report() -> None:
    """Leave report fields and the employee who decided are exposed."""
    report = LeaveReport(
        {
            "id": 116,
            "reportType": 1,
            "created": "2025-08-22T10:23:18Z",
            "start": "2025-10-06T00:00:00Z",
            "end": "2025-10-07T00:00:00Z",
            "explanation": "Bruiloft",
            "status": 4,
            "statusDate": "2025-08-25T09:00:00Z",
            "statusExplanation": "Akkoord",
            "statusBy": TEACHER,
            "studentIds": [13, None],
        }
    )

    assert report.id == 116
    assert report.report_type == 1
    assert report.created == datetime(2025, 8, 22, 10, 23, 18, tzinfo=UTC)
    assert report.start == datetime(2025, 10, 6, 0, 0, tzinfo=UTC)
    assert report.end == datetime(2025, 10, 7, 0, 0, tzinfo=UTC)
    assert report.explanation == "Bruiloft"
    assert report.status == 4
    assert report.status_date == datetime(2025, 8, 25, 9, 0, tzinfo=UTC)
    assert report.status_explanation == "Akkoord"
    assert report.status_by is not None
    assert report.status_by.display_name == "Teacher"
    assert report.student_ids == [13]


def test_meeting_set() -> None:
    """Meeting rounds expose their time slots and which meetings are planned."""
    meeting_set = MeetingSet(
        {
            "id": 123,
            "title": "Oudergesprekken",
            "description": "Rapportgesprekken",
            "registerStart": "2026-11-10T00:00:00Z",
            "registerEnd": "2026-11-20T00:00:00Z",
            "duration": 10,
            "blocks": [
                {
                    "id": 126,
                    "timeslots": [
                        {
                            "id": 92,
                            "start": "2026-12-03T14:45:00Z",
                            "end": "2026-12-03T14:55:00Z",
                            "status": 2,
                            "available": False,
                            "hasReservation": True,
                            "locked": False,
                            "meetingId": 128,
                        }
                    ],
                }
            ],
            "meetings": [
                {"id": 128, "studentId": 13, "parentIds": [15]},
                {"id": 122, "studentId": 13, "parentIds": [15]},
                {"studentId": 13},
            ],
        }
    )

    assert meeting_set.id == 123
    assert meeting_set.title == "Oudergesprekken"
    assert meeting_set.description == "Rapportgesprekken"
    assert meeting_set.register_start == datetime(2026, 11, 10, 0, 0, tzinfo=UTC)
    assert meeting_set.register_end == datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    assert meeting_set.duration == 10
    (block,) = meeting_set.blocks
    assert block.id == 126
    (slot,) = block.timeslots
    assert slot.id == 92
    assert slot.start == datetime(2026, 12, 3, 14, 45, tzinfo=UTC)
    assert slot.end == datetime(2026, 12, 3, 14, 55, tzinfo=UTC)
    assert slot.status == 2
    assert slot.available is False
    assert slot.has_reservation is True
    assert slot.locked is False
    assert slot.meeting_id == 128
    planned, unplanned, without_id = meeting_set.meetings
    assert planned.id == 128
    assert planned.student_id == 13
    assert planned.parent_ids == [15]
    assert meeting_set.timeslots_of(planned) == [slot]
    assert meeting_set.timeslots_of(unplanned) == []
    assert meeting_set.timeslots_of(without_id) == []


def test_missing_nested_fields() -> None:
    """Missing nested objects and lists read as None or as empty lists."""
    topic = Topics({"values": [{"latestMessage": None}]}).values[0]
    assert topic.latest_message is None
    assert topic.created_by is None
    assert topic.participants == []

    report = AbsenceReports({"values": [{"studentIds": "13"}]}).values[0]
    assert report.type is None
    assert report.student is None
    assert report.parent is None
    assert report.student_ids == []

    assert LeaveReport({}).status_by is None
    assert Event({"allDay": "yes"}).all_day is None
