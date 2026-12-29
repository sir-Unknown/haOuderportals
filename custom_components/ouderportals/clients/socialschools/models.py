"""Data models of the Social Schools API.

Each model wraps the JSON object of the API in `raw_data` and exposes its
fields as typed properties, with the API's field names in snake case. `raw_data`
keeps only the fields a model reads (see `ApiModel.from_api`). A field that is
missing or has an unexpected type reads as `None` (or an empty list).
Moments are aware `datetime`s; the API sends ISO 8601 strings in UTC, which
stay in `raw_data`. An all-day event or absence starts at midnight UTC of its
first day; see its `all_day`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar

from ..model import ApiModel, Fields
from ..times import (
    parse_datetime,
)
from .const import TIMESLOT_FIELDS
from .enums import MediaType


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _to_int(value: Any) -> int | None:
    """Return an integer; the API sends some IDs as strings."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _int(data: dict[str, Any], key: str) -> int | None:
    return _to_int(data.get(key))


def _ints(data: dict[str, Any], key: str) -> list[int]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [number for item in value if (number := _to_int(item)) is not None]


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any] | None:
    value = data.get(key)
    return value if isinstance(value, dict) else None


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


@dataclass(frozen=True, slots=True)
class _Page(ApiModel):
    """A page of a paginated list (`{totalCount, values}`)."""

    FIELDS: ClassVar[Fields] = {"totalCount": None}

    @property
    def total_count(self) -> int | None:
        """Return the total number of items, across all pages."""
        return _int(self.raw_data, "totalCount")


@dataclass(frozen=True, slots=True)
class Person(ApiModel):
    """A user, like a post author, message sender, participant or child."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "roleType": None,
        "displayName": None,
        "firstName": None,
    }

    @property
    def id(self) -> int | None:
        """Return the role ID of the person; for a child, the student ID."""
        return _int(self.raw_data, "id")

    @property
    def role_type(self) -> int | None:
        """Return the role type, a `RoleType`."""
        return _int(self.raw_data, "roleType")

    @property
    def display_name(self) -> str | None:
        """Return the display name."""
        return _str(self.raw_data, "displayName")

    @property
    def first_name(self) -> str | None:
        """Return the first name; sent for the connections of a role."""
        return _str(self.raw_data, "firstName")


@dataclass(frozen=True, slots=True)
class School(ApiModel):
    """A school, as part of a role."""

    FIELDS: ClassVar[Fields] = {"id": None, "name": None}

    @property
    def id(self) -> int | None:
        """Return the ID of the school."""
        return _int(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the school."""
        return _str(self.raw_data, "name")


@dataclass(frozen=True, slots=True)
class Role(ApiModel):
    """A role of the user at a school, like parent or teacher."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "school": School,
        "connections": Person,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the role."""
        return _int(self.raw_data, "id")

    @property
    def type(self) -> int | None:
        """Return the role type, a `RoleType`; sent as `roletypeid` to the API."""
        return _int(self.raw_data, "type")

    @property
    def school(self) -> School | None:
        """Return the school of the role."""
        school = _object(self.raw_data, "school")
        return School(school) if school is not None else None

    @property
    def connections(self) -> list[Person]:
        """Return the connected people; for a parent, the children."""
        return [Person(item) for item in _objects(self.raw_data, "connections")]


@dataclass(frozen=True, slots=True)
class User(ApiModel):
    """The signed-in user account (`useraccounts/current`)."""

    FIELDS: ClassVar[Fields] = {
        "userProfileId": None,
        "username": None,
        "displayName": None,
        "email": None,
        "roles": Role,
    }

    @property
    def user_profile_id(self) -> int | None:
        """Return the ID of the user profile."""
        return _int(self.raw_data, "userProfileId")

    @property
    def username(self) -> str | None:
        """Return the username."""
        return _str(self.raw_data, "username")

    @property
    def display_name(self) -> str | None:
        """Return the display name."""
        return _str(self.raw_data, "displayName")

    @property
    def email(self) -> str | None:
        """Return the email address."""
        return _str(self.raw_data, "email")

    @property
    def roles(self) -> list[Role]:
        """Return the roles of the user; the first one is the main role."""
        return [Role(role) for role in _objects(self.raw_data, "roles")]


@dataclass(frozen=True, slots=True)
class Media(ApiModel):
    """A file attached to a post or message.

    The URLs are signed and expire; fetch the post or message again for fresh
    ones, and download them with `SocialSchoolsClient.async_download_media`.
    """

    FIELDS: ClassVar[Fields] = {
        "type": None,
        "fileName": None,
        "fullPath": None,
        "thumb_sm": None,
        "thumb_md": None,
    }

    @property
    def type(self) -> int | None:
        """Return the media type, a `MediaType`."""
        return _int(self.raw_data, "type")

    @property
    def is_image(self) -> bool:
        """Return whether the file is an image (media type 1)."""
        return self.type == MediaType.IMAGE

    @property
    def is_video(self) -> bool:
        """Return whether the file is a video (media type 2)."""
        return self.type == MediaType.VIDEO

    @property
    def is_document(self) -> bool:
        """Return whether the file is a document, like a PDF (media type 3)."""
        return self.type == MediaType.DOCUMENT

    @property
    def file_name(self) -> str | None:
        """Return the file name."""
        return _str(self.raw_data, "fileName")

    @property
    def full_path(self) -> str | None:
        """Return the download URL of the file."""
        return _str(self.raw_data, "fullPath") or None

    @property
    def thumb_sm(self) -> str | None:
        """Return the URL of the small thumbnail, if there is one."""
        return _str(self.raw_data, "thumb_sm") or None

    @property
    def thumb_md(self) -> str | None:
        """Return the URL of the medium thumbnail, if there is one."""
        return _str(self.raw_data, "thumb_md") or None


@dataclass(frozen=True, slots=True)
class Community(ApiModel):
    """A community (group) a post or event was shared in."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "name": None,
        "type": None,
        "created": None,
        "archived": None,
        "color": {"hex": None},
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the community."""
        return _int(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name of the community."""
        return _str(self.raw_data, "name")

    @property
    def type(self) -> int | None:
        """Return the community type, a `CommunityType`."""
        return _int(self.raw_data, "type")

    @property
    def color(self) -> str | None:
        """Return the color of the community, like `#1e88e5`."""
        color = _object(self.raw_data, "color")
        return _str(color, "hex") if color is not None else None

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def archived(self) -> str | None:
        """Return when the community was archived, if it was."""
        return _str(self.raw_data, "archived")


@dataclass(frozen=True, slots=True)
class Communities(_Page):
    """The communities (groups) of the user (`communities`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Community}

    @property
    def values(self) -> list[Community]:
        """Return the communities."""
        return [Community(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class CommunityPost(ApiModel):
    """A post in a community."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "title": None,
        "created": None,
        "modified": None,
        "body": None,
        "urgent": None,
        "likesCount": None,
        "communities": Community,
        "author": Person,
        "media": Media,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the post."""
        return _int(self.raw_data, "id")

    @property
    def title(self) -> str | None:
        """Return the title of the post."""
        return _str(self.raw_data, "title")

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def modified(self) -> datetime | None:
        """Return when the post was last changed, if it was."""
        return parse_datetime(self.raw_data.get("modified"))

    @property
    def body(self) -> str | None:
        """Return the body of the post."""
        return _str(self.raw_data, "body")

    @property
    def urgent(self) -> bool | None:
        """Return whether the post is marked as urgent."""
        return _bool(self.raw_data, "urgent")

    @property
    def likes_count(self) -> int | None:
        """Return the number of likes."""
        return _int(self.raw_data, "likesCount")

    @property
    def communities(self) -> list[Community]:
        """Return the communities the post was shared in."""
        return [Community(item) for item in _objects(self.raw_data, "communities")]

    @property
    def author(self) -> Person | None:
        """Return the author of the post."""
        author = _object(self.raw_data, "author")
        return Person(author) if author is not None else None

    @property
    def media(self) -> list[Media]:
        """Return the attached images, videos and documents."""
        return [Media(item) for item in _objects(self.raw_data, "media")]


@dataclass(frozen=True, slots=True)
class CommunityPosts(_Page):
    """A page of community posts (`communityposts`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": CommunityPost}

    @property
    def values(self) -> list[CommunityPost]:
        """Return the posts on this page, newest first."""
        return [CommunityPost(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class PostSummary(ApiModel):
    """The post a media album or document belongs to."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "title": None,
        "created": None,
        "modified": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the post."""
        return _int(self.raw_data, "id")

    @property
    def title(self) -> str | None:
        """Return the title of the post."""
        return _str(self.raw_data, "title")

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def modified(self) -> datetime | None:
        """Return when the post was last changed, if it was."""
        return parse_datetime(self.raw_data.get("modified"))


@dataclass(frozen=True, slots=True)
class MediaAlbum(ApiModel):
    """The images and videos of one post in a community."""

    FIELDS: ClassVar[Fields] = {
        "post": PostSummary,
        "imageCount": None,
        "videoCount": None,
        "fileCount": None,
        "thumbnailSm": None,
        "thumbnailMd": None,
    }

    @property
    def post(self) -> PostSummary | None:
        """Return the post; get it for the media themselves."""
        post = _object(self.raw_data, "post")
        return PostSummary(post) if post is not None else None

    @property
    def image_count(self) -> int | None:
        """Return the number of images."""
        return _int(self.raw_data, "imageCount")

    @property
    def video_count(self) -> int | None:
        """Return the number of videos."""
        return _int(self.raw_data, "videoCount")

    @property
    def file_count(self) -> int | None:
        """Return the number of other files."""
        return _int(self.raw_data, "fileCount")

    @property
    def thumbnail_sm(self) -> str | None:
        """Return the URL of the small thumbnail, if there is one."""
        return _str(self.raw_data, "thumbnailSm") or None

    @property
    def thumbnail_md(self) -> str | None:
        """Return the URL of the medium thumbnail, if there is one."""
        return _str(self.raw_data, "thumbnailMd") or None


@dataclass(frozen=True, slots=True)
class MediaAlbums(_Page):
    """A page of media albums of a community (`communities/{id}/media`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": MediaAlbum}

    @property
    def values(self) -> list[MediaAlbum]:
        """Return the albums on this page."""
        return [MediaAlbum(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class Document(ApiModel):
    """A document shared in a community, with the post it was shared in."""

    FIELDS: ClassVar[Fields] = {"post": PostSummary, "document": Media}

    @property
    def post(self) -> PostSummary | None:
        """Return the post the document was shared in."""
        post = _object(self.raw_data, "post")
        return PostSummary(post) if post is not None else None

    @property
    def document(self) -> Media | None:
        """Return the file."""
        document = _object(self.raw_data, "document")
        return Media(document) if document is not None else None


@dataclass(frozen=True, slots=True)
class Documents(_Page):
    """A page of documents of a community (`communities/{id}/documents`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Document}

    @property
    def values(self) -> list[Document]:
        """Return the documents on this page."""
        return [Document(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class Notification(ApiModel):
    """A notification of the user (`notifications`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "title": None,
        "body": None,
        "icon": None,
        "created": None,
        "route": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the notification."""
        return _int(self.raw_data, "id")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def body(self) -> str | None:
        """Return the text."""
        return _str(self.raw_data, "body")

    @property
    def icon(self) -> str | None:
        """Return the URL of the icon, like the avatar of the sender."""
        return _str(self.raw_data, "icon")

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def route(self) -> str | None:
        """Return the page of the web app the notification opens."""
        return _str(self.raw_data, "route")

    @property
    def route_args(self) -> dict[str, Any]:
        """Return the arguments of the route, like `studentId`."""
        return _object(self.raw_data, "routeArgs") or {}


@dataclass(frozen=True, slots=True)
class Notifications(_Page):
    """A page of notifications (`notifications`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Notification}

    @property
    def values(self) -> list[Notification]:
        """Return the notifications on this page, newest first."""
        return [Notification(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class InboxStats(ApiModel):
    """The number of unseen topics in an inbox."""

    FIELDS: ClassVar[Fields] = {"id": None, "unseen": None}

    @property
    def id(self) -> int | None:
        """Return the ID of the inbox."""
        return _int(self.raw_data, "id")

    @property
    def unseen(self) -> int | None:
        """Return the number of unseen topics."""
        return _int(self.raw_data, "unseen")


@dataclass(frozen=True, slots=True)
class NotificationStats(ApiModel):
    """Counters of unseen items (`notifications/stats`)."""

    FIELDS: ClassVar[Fields] = {
        "unseenCount": None,
        "lastSeen": None,
        "newPostCount": None,
        "topicsUnseen": None,
        "flaggedCount": None,
        "inboxes": InboxStats,
    }

    @property
    def unseen_count(self) -> int | None:
        """Return the number of unseen notifications."""
        return _int(self.raw_data, "unseenCount")

    @property
    def last_seen(self) -> datetime | None:
        """Return when the notifications were last seen."""
        return parse_datetime(self.raw_data.get("lastSeen"))

    @property
    def new_post_count(self) -> int | None:
        """Return the number of new community posts."""
        return _int(self.raw_data, "newPostCount")

    @property
    def topics_unseen(self) -> int | None:
        """Return the number of unseen message topics, across all inboxes."""
        return _int(self.raw_data, "topicsUnseen")

    @property
    def flagged_count(self) -> int | None:
        """Return the number of flagged items."""
        return _int(self.raw_data, "flaggedCount")

    @property
    def inboxes(self) -> list[InboxStats]:
        """Return the number of unseen topics per inbox."""
        return [InboxStats(item) for item in _objects(self.raw_data, "inboxes")]


@dataclass(frozen=True, slots=True)
class Event(ApiModel):
    """An event in the calendar (`events`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "title": None,
        "description": None,
        "start": None,
        "end": None,
        "allDay": None,
        "location": None,
        "rsvp": None,
        "communities": Community,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the event."""
        return _int(self.raw_data, "id")

    @property
    def type(self) -> int | None:
        """Return the event type, an `EventType`."""
        return _int(self.raw_data, "type")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def description(self) -> str | None:
        """Return the description."""
        return _str(self.raw_data, "description")

    @property
    def start(self) -> datetime | None:
        """Return the start timestamp."""
        return parse_datetime(self.raw_data.get("start"))

    @property
    def end(self) -> datetime | None:
        """Return the end timestamp; exclusive midnight for all-day events."""
        return parse_datetime(self.raw_data.get("end"))

    @property
    def all_day(self) -> bool | None:
        """Return whether the event lasts all day."""
        return _bool(self.raw_data, "allDay")

    @property
    def location(self) -> str | None:
        """Return the location."""
        return _str(self.raw_data, "location")

    @property
    def rsvp(self) -> bool | None:
        """Return whether the event asks for a response."""
        return _bool(self.raw_data, "rsvp")

    @property
    def communities(self) -> list[Community]:
        """Return the communities the event belongs to."""
        return [Community(item) for item in _objects(self.raw_data, "communities")]


@dataclass(frozen=True, slots=True)
class Inbox(ApiModel):
    """A message inbox of the user (`inboxes`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": None,
        "displayName": None,
        "unseenCount": None,
        "archived": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the inbox."""
        return _int(self.raw_data, "id")

    @property
    def type(self) -> int | None:
        """Return the inbox type ID."""
        return _int(self.raw_data, "type")

    @property
    def display_name(self) -> str | None:
        """Return the name of the inbox owner."""
        return _str(self.raw_data, "displayName")

    @property
    def unseen_count(self) -> int | None:
        """Return the number of unseen topics."""
        return _int(self.raw_data, "unseenCount")

    @property
    def archived(self) -> bool | None:
        """Return whether the inbox is archived."""
        return _bool(self.raw_data, "archived")


@dataclass(frozen=True, slots=True)
class Inboxes(_Page):
    """The inboxes of the user (`inboxes`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Inbox}

    @property
    def values(self) -> list[Inbox]:
        """Return the inboxes."""
        return [Inbox(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class Message(ApiModel):
    """A message in a topic."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "preview": None,
        "body": None,
        "created": None,
        "createdBy": Person,
        "media": Media,
    }

    @property
    def id(self) -> str | None:
        """Return the ID (a UUID) of the message."""
        return _str(self.raw_data, "id")

    @property
    def preview(self) -> str | None:
        """Return a plain text preview of the body."""
        return _str(self.raw_data, "preview")

    @property
    def body(self) -> str | None:
        """Return the body."""
        return _str(self.raw_data, "body")

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def created_by(self) -> Person | None:
        """Return the sender."""
        sender = _object(self.raw_data, "createdBy")
        return Person(sender) if sender is not None else None

    @property
    def media(self) -> list[Media]:
        """Return the attached files."""
        return [Media(item) for item in _objects(self.raw_data, "media")]


@dataclass(frozen=True, slots=True)
class Messages(_Page):
    """A page of the messages in a topic (`inboxes/{id}/topics/{id}/messages`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Message}

    @property
    def values(self) -> list[Message]:
        """Return the messages on this page, newest first."""
        return [Message(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class Topic(ApiModel):
    """A conversation in an inbox."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "parentTopicId": None,
        "title": None,
        "type": None,
        "topicType": None,
        "created": None,
        "createdBy": Person,
        "unseenCount": None,
        "latestMessage": Message,
        "participants": Person,
    }

    @property
    def id(self) -> str | None:
        """Return the ID (a UUID) of the topic."""
        return _str(self.raw_data, "id")

    @property
    def parent_topic_id(self) -> str | None:
        """Return the ID of the topic this one was split off from, if any."""
        return _str(self.raw_data, "parentTopicId")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def type(self) -> int | None:
        """Return the type ID."""
        return _int(self.raw_data, "type")

    @property
    def topic_type(self) -> int | None:
        """Return the topic type, a `TopicType`."""
        return _int(self.raw_data, "topicType")

    @property
    def created(self) -> datetime | None:
        """Return the creation timestamp."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def created_by(self) -> Person | None:
        """Return the person who started the topic."""
        creator = _object(self.raw_data, "createdBy")
        return Person(creator) if creator is not None else None

    @property
    def unseen_count(self) -> int | None:
        """Return the number of unseen messages."""
        return _int(self.raw_data, "unseenCount")

    @property
    def latest_message(self) -> Message | None:
        """Return the latest message."""
        message = _object(self.raw_data, "latestMessage")
        return Message(message) if message is not None else None

    @property
    def participants(self) -> list[Person]:
        """Return the participants, other than the inbox owner."""
        return [Person(item) for item in _objects(self.raw_data, "participants")]


@dataclass(frozen=True, slots=True)
class Topics(_Page):
    """A page of topics in an inbox (`inboxes/{id}/topics`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": Topic}

    @property
    def values(self) -> list[Topic]:
        """Return the topics on this page, latest activity first."""
        return [Topic(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class AbsenceReportType(ApiModel):
    """The kind of an absence report, like sick."""

    FIELDS: ClassVar[Fields] = {"id": None, "description": None, "requireEndDate": None}

    @property
    def id(self) -> int | None:
        """Return the ID of the type."""
        return _int(self.raw_data, "id")

    @property
    def description(self) -> str | None:
        """Return the name of the type."""
        return _str(self.raw_data, "description")

    @property
    def require_end_date(self) -> bool | None:
        """Return whether a report of this type needs an end date."""
        return _bool(self.raw_data, "requireEndDate")


@dataclass(frozen=True, slots=True)
class AbsenceReport(ApiModel):
    """A report of a student's absence, like a sick note."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "type": AbsenceReportType,
        "start": None,
        "end": None,
        "allDay": None,
        "created": None,
        "student": Person,
        "parent": Person,
        "studentIds": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the report."""
        return _int(self.raw_data, "id")

    @property
    def type(self) -> AbsenceReportType | None:
        """Return the kind of absence."""
        report_type = _object(self.raw_data, "type")
        return AbsenceReportType(report_type) if report_type is not None else None

    @property
    def start(self) -> datetime | None:
        """Return the start timestamp."""
        return parse_datetime(self.raw_data.get("start"))

    @property
    def end(self) -> datetime | None:
        """Return the end timestamp."""
        return parse_datetime(self.raw_data.get("end"))

    @property
    def all_day(self) -> bool | None:
        """Return whether the absence covers whole days."""
        return _bool(self.raw_data, "allDay")

    @property
    def created(self) -> datetime | None:
        """Return when the absence was reported."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def student(self) -> Person | None:
        """Return the absent student."""
        student = _object(self.raw_data, "student")
        return Person(student) if student is not None else None

    @property
    def parent(self) -> Person | None:
        """Return the parent who reported the absence."""
        parent = _object(self.raw_data, "parent")
        return Person(parent) if parent is not None else None

    @property
    def student_ids(self) -> list[int]:
        """Return the IDs of the absent students."""
        return _ints(self.raw_data, "studentIds")


@dataclass(frozen=True, slots=True)
class AbsenceReports(_Page):
    """A page of absence reports (`absencereport`)."""

    FIELDS: ClassVar[Fields] = {**_Page.FIELDS, "values": AbsenceReport}

    @property
    def values(self) -> list[AbsenceReport]:
        """Return the reports on this page."""
        return [AbsenceReport(item) for item in _objects(self.raw_data, "values")]


@dataclass(frozen=True, slots=True)
class LeaveReport(ApiModel):
    """A request for leave of absence for a student (`leavereports`)."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "reportType": None,
        "created": None,
        "start": None,
        "end": None,
        "explanation": None,
        "status": None,
        "statusDate": None,
        "statusExplanation": None,
        "statusBy": Person,
        "studentIds": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the request."""
        return _int(self.raw_data, "id")

    @property
    def report_type(self) -> int | None:
        """Return the ID of the leave type; the types differ per school."""
        return _int(self.raw_data, "reportType")

    @property
    def created(self) -> datetime | None:
        """Return when the request was made."""
        return parse_datetime(self.raw_data.get("created"))

    @property
    def start(self) -> datetime | None:
        """Return the start timestamp."""
        return parse_datetime(self.raw_data.get("start"))

    @property
    def end(self) -> datetime | None:
        """Return the end timestamp."""
        return parse_datetime(self.raw_data.get("end"))

    @property
    def explanation(self) -> str | None:
        """Return the reason given by the parent."""
        return _str(self.raw_data, "explanation")

    @property
    def status(self) -> int | None:
        """Return the status of the request, a `LeaveReportStatus`."""
        return _int(self.raw_data, "status")

    @property
    def status_date(self) -> datetime | None:
        """Return when the status was last changed."""
        return parse_datetime(self.raw_data.get("statusDate"))

    @property
    def status_explanation(self) -> str | None:
        """Return the explanation of the school for the status."""
        return _str(self.raw_data, "statusExplanation")

    @property
    def status_by(self) -> Person | None:
        """Return the employee who set the status."""
        person = _object(self.raw_data, "statusBy")
        return Person(person) if person is not None else None

    @property
    def student_ids(self) -> list[int]:
        """Return the IDs of the students the request is for."""
        return _ints(self.raw_data, "studentIds")


@dataclass(frozen=True, slots=True)
class Timeslot(ApiModel):
    """A time slot in a block of parent-teacher meetings."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "start": None,
        "end": None,
        "status": None,
        "available": None,
        "hasReservation": None,
        "locked": None,
        "meetingId": None,
        **dict.fromkeys(TIMESLOT_FIELDS),
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the time slot."""
        return _int(self.raw_data, "id")

    @property
    def start(self) -> datetime | None:
        """Return the start timestamp."""
        return parse_datetime(self.raw_data.get("start"))

    @property
    def end(self) -> datetime | None:
        """Return the end timestamp."""
        return parse_datetime(self.raw_data.get("end"))

    @property
    def status(self) -> int | None:
        """Return the status of the time slot, a `TimeslotStatus`."""
        return _int(self.raw_data, "status")

    @property
    def available(self) -> bool | None:
        """Return whether the time slot can be booked."""
        return _bool(self.raw_data, "available")

    @property
    def has_reservation(self) -> bool | None:
        """Return whether the time slot is booked."""
        return _bool(self.raw_data, "hasReservation")

    @property
    def locked(self) -> bool | None:
        """Return whether the time slot is locked."""
        return _bool(self.raw_data, "locked")

    @property
    def meeting_id(self) -> int | None:
        """Return the ID of the meeting in this slot, if it is one of the user's.

        A slot taken by another family has status `ASSIGNED` but no meeting ID.
        """
        return _int(self.raw_data, "meetingId")


@dataclass(frozen=True, slots=True)
class MeetingBlock(ApiModel):
    """A block of consecutive time slots."""

    FIELDS: ClassVar[Fields] = {"id": None, "timeslots": Timeslot}

    @property
    def id(self) -> int | None:
        """Return the ID of the block."""
        return _int(self.raw_data, "id")

    @property
    def timeslots(self) -> list[Timeslot]:
        """Return the time slots of the block."""
        return [Timeslot(item) for item in _objects(self.raw_data, "timeslots")]


@dataclass(frozen=True, slots=True)
class Meeting(ApiModel):
    """A meeting about a child, planned or still to plan."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "studentId": None,
        "parentIds": None,
        "meetingLocationType": None,
    }

    @property
    def id(self) -> int | None:
        """Return the ID of the meeting; its time slots refer to it."""
        return _int(self.raw_data, "id")

    @property
    def student_id(self) -> int | None:
        """Return the ID of the student the meeting is about."""
        return _int(self.raw_data, "studentId")

    @property
    def parent_ids(self) -> list[int]:
        """Return the IDs of the attending parents."""
        return _ints(self.raw_data, "parentIds")

    @property
    def meeting_location_type(self) -> int | None:
        """Return where the meeting takes place, a `MeetingLocationType`."""
        return _int(self.raw_data, "meetingLocationType")


@dataclass(frozen=True, slots=True)
class MeetingSet(ApiModel):
    """A round of parent-teacher meetings (`meetings/sets/parents`)."""

    FIELDS: ClassVar[Fields] = {
        "meetingLocationType": None,
        "id": None,
        "title": None,
        "description": None,
        "registerStart": None,
        "registerEnd": None,
        "duration": None,
        "blocks": MeetingBlock,
        "meetings": Meeting,
    }

    @property
    def meeting_location_type(self) -> int | None:
        """Return where the meetings take place, a `MeetingLocationType`.

        `PARENTS_CHOOSE` lets each parent choose when booking.
        """
        return _int(self.raw_data, "meetingLocationType")

    @property
    def id(self) -> int | None:
        """Return the ID of the round."""
        return _int(self.raw_data, "id")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def description(self) -> str | None:
        """Return the description."""
        return _str(self.raw_data, "description")

    @property
    def register_start(self) -> datetime | None:
        """Return when booking opens."""
        return parse_datetime(self.raw_data.get("registerStart"))

    @property
    def register_end(self) -> datetime | None:
        """Return when booking closes."""
        return parse_datetime(self.raw_data.get("registerEnd"))

    @property
    def duration(self) -> int | None:
        """Return the length of a meeting."""
        return _int(self.raw_data, "duration")

    @property
    def blocks(self) -> list[MeetingBlock]:
        """Return the blocks of time slots."""
        return [MeetingBlock(item) for item in _objects(self.raw_data, "blocks")]

    @property
    def meetings(self) -> list[Meeting]:
        """Return the meetings of the user's children in this round.

        A meeting is planned once a time slot refers to it; see `timeslots_of`.
        """
        return [Meeting(item) for item in _objects(self.raw_data, "meetings")]

    def timeslots_of(self, meeting: Meeting) -> list[Timeslot]:
        """Return the time slots of a meeting; empty if it has none in the app.

        An empty list only means Social Schools has no time for the meeting:
        the meeting may still take place, planned some other way.
        """
        if meeting.id is None:
            return []
        return [
            slot
            for block in self.blocks
            for slot in block.timeslots
            if slot.meeting_id == meeting.id
        ]
