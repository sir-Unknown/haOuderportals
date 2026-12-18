"""Data models of the ouderportaal API.

Each model wraps the JSON object of the API in `raw_data` and exposes its
fields as typed properties, with the API's field names in snake case. `raw_data`
keeps only the fields a model reads (see `ApiModel.from_api`). A field that is
missing or has an unexpected type reads as `None` (or an empty list).
Moments are aware `datetime`s and days `date`s; the portal sends epoch
milliseconds, which stay in `raw_data`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, ClassVar

from ..model import ApiModel, Fields
from ..times import date_from_millis, from_millis, parse_date


def _str(data: dict[str, Any], key: str) -> str | None:
    value = data.get(key)
    return value if isinstance(value, str) else None


def _int(data: dict[str, Any], key: str) -> int | None:
    value = data.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _bool(data: dict[str, Any], key: str) -> bool | None:
    value = data.get(key)
    return value if isinstance(value, bool) else None


def _object(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def _objects(data: dict[str, Any], key: str) -> list[dict[str, Any]]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _strs(data: dict[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _local_day(data: dict[str, Any]) -> date | None:
    """Return the day of a planning: `localDateString`, else the local `date`."""
    return parse_date(data.get("localDateString")) or date_from_millis(data.get("date"))


class _Named(ApiModel):
    FIELDS: ClassVar[Fields] = {"id": None, "name": None}

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def name(self) -> str | None:
        """Return the name."""
        return _str(self.raw_data, "name")


class OtherParent(ApiModel):
    """Another parent of the children of the account."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "fullName": None,
        "hasActiveAccount": None,
        "childIds": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def full_name(self) -> str | None:
        """Return the full name."""
        return _str(self.raw_data, "fullName")

    @property
    def has_active_account(self) -> bool | None:
        """Return whether the parent has an active account."""
        return _bool(self.raw_data, "hasActiveAccount")

    @property
    def child_ids(self) -> list[str]:
        """Return the IDs of the children of the parent."""
        return _strs(self.raw_data, "childIds")


class Parent(ApiModel):
    """The signed-in parent."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "fullname": None,
        "firstName": None,
        "username": None,
        "emailAddress": None,
        "language": None,
        "timeZoneId": None,
        "otherParents": OtherParent,
    }

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def fullname(self) -> str | None:
        """Return the full name."""
        return _str(self.raw_data, "fullname")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "firstName")

    @property
    def username(self) -> str | None:
        """Return the username."""
        return _str(self.raw_data, "username")

    @property
    def email_address(self) -> str | None:
        """Return the email address."""
        return _str(self.raw_data, "emailAddress")

    @property
    def language(self) -> str | None:
        """Return the language."""
        return _str(self.raw_data, "language")

    @property
    def time_zone_id(self) -> str | None:
        """Return the time zone, such as `Europe/Amsterdam`."""
        return _str(self.raw_data, "timeZoneId")

    @property
    def other_parents(self) -> list[OtherParent]:
        """Return the other parents."""
        return [OtherParent(item) for item in _objects(self.raw_data, "otherParents")]


class Group(_Named):
    """A child group at a location."""

    FIELDS: ClassVar[Fields] = {
        **_Named.FIELDS,
        "phoneNumber": None,
        "childGroupType": None,
        "location": {"id": None, "name": None},
    }

    @property
    def phone_number(self) -> str | None:
        """Return the phone number."""
        return _str(self.raw_data, "phoneNumber")

    @property
    def child_group_type(self) -> str | None:
        """Return the type of the group."""
        return _str(self.raw_data, "childGroupType")

    @property
    def location(self) -> Location:
        """Return the location of the group; only `id` and `name` are set."""
        return Location(_object(self.raw_data, "location"))


class Child(ApiModel):
    """A child of the signed-in parent."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "fullname": None,
        "firstName": None,
        "lastName": None,
        "birthDate": None,
        "schoolId": None,
        "canReadJournal": None,
        "groups": Group,
        "activeGroups": Group,
        "avatars": {"thumbUrl": None},
    }

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def fullname(self) -> str | None:
        """Return the full name."""
        return _str(self.raw_data, "fullname")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "firstName")

    @property
    def last_name(self) -> str | None:
        """Return the last name."""
        return _str(self.raw_data, "lastName")

    @property
    def birth_date(self) -> date | None:
        """Return the date of birth."""
        return date_from_millis(self.raw_data.get("birthDate"))

    @property
    def school_id(self) -> str | None:
        """Return the ID of the school."""
        return _str(self.raw_data, "schoolId")

    @property
    def can_read_journal(self) -> bool | None:
        """Return whether the parent can read the journal of the child."""
        return _bool(self.raw_data, "canReadJournal")

    @property
    def thumb_url(self) -> str | None:
        """Return the URL of the avatar thumbnail."""
        return _str(_object(self.raw_data, "avatars"), "thumbUrl")

    @property
    def groups(self) -> list[Group]:
        """Return the groups of the child."""
        return [Group(item) for item in _objects(self.raw_data, "groups")]

    @property
    def active_groups(self) -> list[Group]:
        """Return the groups the child currently attends."""
        return [Group(item) for item in _objects(self.raw_data, "activeGroups")]


class Address(ApiModel):
    """A postal address."""

    FIELDS: ClassVar[Fields] = {
        "street": None,
        "housenumber": None,
        "postalCode": None,
        "city": None,
    }

    @property
    def street(self) -> str | None:
        """Return the street."""
        return _str(self.raw_data, "street")

    @property
    def housenumber(self) -> str | None:
        """Return the house number."""
        return _str(self.raw_data, "housenumber")

    @property
    def postal_code(self) -> str | None:
        """Return the postal code."""
        return _str(self.raw_data, "postalCode")

    @property
    def city(self) -> str | None:
        """Return the city."""
        return _str(self.raw_data, "city")


class Location(_Named):
    """A childcare location."""

    FIELDS: ClassVar[Fields] = {
        **_Named.FIELDS,
        "tel": None,
        "address": Address,
        "childGroups": Group,
    }

    @property
    def tel(self) -> str | None:
        """Return the phone number."""
        return _str(self.raw_data, "tel")

    @property
    def address(self) -> Address:
        """Return the address."""
        return Address(_object(self.raw_data, "address"))

    @property
    def child_groups(self) -> list[Group]:
        """Return the groups at the location."""
        return [Group(item) for item in _objects(self.raw_data, "childGroups")]


class Notifications(ApiModel):
    """Counts of unread items."""

    FIELDS: ClassVar[Fields] = {
        "nrOfNewMessages": None,
        "nrOfNewNewsItems": None,
        "nrOfNewNewsletters": None,
    }

    @property
    def nr_of_new_messages(self) -> int | None:
        """Return the number of new messages."""
        return _int(self.raw_data, "nrOfNewMessages")

    @property
    def nr_of_new_news_items(self) -> int | None:
        """Return the number of new news items."""
        return _int(self.raw_data, "nrOfNewNewsItems")

    @property
    def nr_of_new_newsletters(self) -> int | None:
        """Return the number of new newsletters."""
        return _int(self.raw_data, "nrOfNewNewsletters")


class Newsletter(ApiModel):
    """A newsletter or service message of the organization."""

    FIELDS: ClassVar[Fields] = {
        "generatedHtmlNewsLetterId": None,
        "sendDate": None,
        "mailSubject": None,
        "contentSnippet": None,
        "newsLetterType": None,
        "unread": None,
        "fullSource": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID (`generatedHtmlNewsLetterId`)."""
        return _str(self.raw_data, "generatedHtmlNewsLetterId")

    @property
    def send_date(self) -> datetime | None:
        """Return when the newsletter was sent."""
        return from_millis(self.raw_data.get("sendDate"))

    @property
    def mail_subject(self) -> str | None:
        """Return the subject."""
        return _str(self.raw_data, "mailSubject")

    @property
    def content_snippet(self) -> str | None:
        """Return the start of the text."""
        return _str(self.raw_data, "contentSnippet")

    @property
    def news_letter_type(self) -> str | None:
        """Return the type: `newsletter` or `servicemessage`."""
        return _str(self.raw_data, "newsLetterType")

    @property
    def unread(self) -> bool | None:
        """Return whether the newsletter is unread."""
        return _bool(self.raw_data, "unread")

    @property
    def full_source(self) -> str | None:
        """Return the full newsletter as HTML.

        Only `async_get_newsletter` returns it; the list of newsletters does not.
        """
        return _str(self.raw_data, "fullSource")


class Newsletters(ApiModel):
    """The newsletters sent in a period."""

    FIELDS: ClassVar[Fields] = {"moreItems": None, "newsletterItems": Newsletter}

    @property
    def more_items(self) -> bool | None:
        """Return whether the portal has more newsletters than returned."""
        return _bool(self.raw_data, "moreItems")

    @property
    def items(self) -> list[Newsletter]:
        """Return the newsletters."""
        return [Newsletter(item) for item in _objects(self.raw_data, "newsletterItems")]


class ChildSummary(ApiModel):
    """A child as referenced by timeline cards, messages and albums."""

    FIELDS: ClassVar[Fields] = {"id": None, "firstName": None, "lastName": None}

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def first_name(self) -> str | None:
        """Return the first name."""
        return _str(self.raw_data, "firstName")

    @property
    def last_name(self) -> str | None:
        """Return the last name."""
        return _str(self.raw_data, "lastName")


class Photo(ApiModel):
    """A photo or video."""

    FIELDS: ClassVar[Fields] = {
        "id": None,
        "description": None,
        "date": None,
        "mediaType": None,
        "thumbUrl": None,
        "mediumUrl": None,
        "fullSizeUrl": None,
    }

    @property
    def id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "id")

    @property
    def description(self) -> str | None:
        """Return the description."""
        return _str(self.raw_data, "description")

    @property
    def date(self) -> datetime | None:
        """Return the date."""
        return from_millis(self.raw_data.get("date"))

    @property
    def media_type(self) -> str | None:
        """Return the media type: `photo`, `video` or `image`."""
        return _str(self.raw_data, "mediaType")

    @property
    def is_video(self) -> bool:
        """Return whether this is a video rather than a photo."""
        return self.media_type == "video"

    @property
    def thumb_url(self) -> str | None:
        """Return the URL of the thumbnail; of a video, a still image."""
        return _str(self.raw_data, "thumbUrl")

    @property
    def medium_url(self) -> str | None:
        """Return the URL of the medium size; of a video, a still image."""
        return _str(self.raw_data, "mediumUrl")

    @property
    def full_size_url(self) -> str | None:
        """Return the URL of the full size; of a video, the video itself."""
        return _str(self.raw_data, "fullSizeUrl")


class Journal(ApiModel):
    """A journal entry of a timeline card."""

    FIELDS: ClassVar[Fields] = {
        "journalId": None,
        "date": None,
        "childId": None,
        "writtenByName": None,
        "content": None,
        "isNew": None,
    }

    @property
    def journal_id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "journalId")

    @property
    def date(self) -> datetime | None:
        """Return the date."""
        return from_millis(self.raw_data.get("date"))

    @property
    def child_id(self) -> str | None:
        """Return the ID of the child."""
        return _str(self.raw_data, "childId")

    @property
    def written_by_name(self) -> str | None:
        """Return the name of the author."""
        return _str(self.raw_data, "writtenByName")

    @property
    def content(self) -> str | None:
        """Return the content as HTML."""
        return _str(self.raw_data, "content")

    @property
    def is_new(self) -> bool | None:
        """Return whether the entry is new."""
        return _bool(self.raw_data, "isNew")


class TimelineCard(ApiModel):
    """A timeline card: photos or a journal entry of a day."""

    FIELDS: ClassVar[Fields] = {
        "type": None,
        "date": None,
        "children": ChildSummary,
        "photos": Photo,
        "journal": Journal,
    }

    @property
    def type(self) -> str | None:
        """Return the type, `photo` or `journal`."""
        return _str(self.raw_data, "type")

    @property
    def date(self) -> datetime | None:
        """Return the date."""
        return from_millis(self.raw_data.get("date"))

    @property
    def children(self) -> list[ChildSummary]:
        """Return the children of the card."""
        return [ChildSummary(item) for item in _objects(self.raw_data, "children")]

    @property
    def photos(self) -> list[Photo]:
        """Return the photos."""
        return [Photo(item) for item in _objects(self.raw_data, "photos")]

    @property
    def journal(self) -> Journal | None:
        """Return the journal entry, if any."""
        journal = _object(self.raw_data, "journal")
        return Journal(journal) if journal else None


class LogbookConversation(ApiModel):
    """A conversation of the mailbox."""

    FIELDS: ClassVar[Fields] = {
        "logMessageMessageId": None,
        "subject": None,
        "message": None,
        "type": None,
        "date": None,
        "lastWritten": None,
        "childFirstName": None,
        "unread": None,
        "logMessageIds": None,
        "children": ChildSummary,
    }

    @property
    def hash(self) -> str | None:
        """Return the ID to pass to `async_get_logbook_details`."""
        return _str(self.raw_data, "logMessageMessageId")

    @property
    def subject(self) -> str | None:
        """Return the subject."""
        return _str(self.raw_data, "subject")

    @property
    def message(self) -> str | None:
        """Return the latest message."""
        return _str(self.raw_data, "message")

    @property
    def type(self) -> str | None:
        """Return the type."""
        return _str(self.raw_data, "type")

    @property
    def date(self) -> datetime | None:
        """Return the date of the latest message."""
        return from_millis(self.raw_data.get("date"))

    @property
    def last_written(self) -> str | None:
        """Return who wrote the latest message."""
        return _str(self.raw_data, "lastWritten")

    @property
    def child_first_name(self) -> str | None:
        """Return the first name of the child."""
        return _str(self.raw_data, "childFirstName")

    @property
    def unread(self) -> bool | None:
        """Return whether the conversation has unread messages."""
        return _bool(self.raw_data, "unread")

    @property
    def log_message_ids(self) -> list[str]:
        """Return the IDs of the messages."""
        return _strs(self.raw_data, "logMessageIds")

    @property
    def children(self) -> list[ChildSummary]:
        """Return the children of the conversation."""
        return [ChildSummary(item) for item in _objects(self.raw_data, "children")]


class LogbookMessage(ApiModel):
    """A message of a conversation."""

    FIELDS: ClassVar[Fields] = {
        "logMessageId": None,
        "subject": None,
        "message": None,
        "writtenBy": None,
        "type": None,
        "status": None,
        "date": None,
        "childId": None,
        "attachmentContentItems": {
            "resourceItemId": None,
            "fileName": None,
            "size": None,
            "contentType": None,
            "awsUrl": None,
        },
        "photos": Photo,
    }

    @property
    def log_message_id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "logMessageId")

    @property
    def subject(self) -> str | None:
        """Return the subject."""
        return _str(self.raw_data, "subject")

    @property
    def message(self) -> str | None:
        """Return the message."""
        return _str(self.raw_data, "message")

    @property
    def written_by(self) -> str | None:
        """Return the author."""
        return _str(self.raw_data, "writtenBy")

    @property
    def type(self) -> str | None:
        """Return the type, such as `to_parent_message`."""
        return _str(self.raw_data, "type")

    @property
    def status(self) -> str | None:
        """Return the status, such as `read`."""
        return _str(self.raw_data, "status")

    @property
    def date(self) -> datetime | None:
        """Return the date."""
        return from_millis(self.raw_data.get("date"))

    @property
    def child_id(self) -> str | None:
        """Return the ID of the child."""
        return _str(self.raw_data, "childId")

    @property
    def attachments(self) -> list[LogbookAttachment]:
        """Return the files attached to the message."""
        return [
            LogbookAttachment(item)
            for item in _objects(self.raw_data, "attachmentContentItems")
        ]

    @property
    def photos(self) -> list[Photo]:
        """Return the photos of the message."""
        return [Photo(item) for item in _objects(self.raw_data, "photos")]


class LogbookAttachment(ApiModel):
    """A file attached to a message of a conversation."""

    FIELDS: ClassVar[Fields] = {
        "resourceItemId": None,
        "fileName": None,
        "size": None,
        "contentType": None,
        "awsUrl": None,
    }

    @property
    def resource_item_id(self) -> str | None:
        """Return the ID of the file."""
        return _str(self.raw_data, "resourceItemId")

    @property
    def file_name(self) -> str | None:
        """Return the file name."""
        return _str(self.raw_data, "fileName")

    @property
    def size(self) -> str | None:
        """Return the size, as the portal sends it: text."""
        return _str(self.raw_data, "size")

    @property
    def content_type(self) -> str | None:
        """Return the MIME type, like `application/pdf`."""
        return _str(self.raw_data, "contentType")

    @property
    def url(self) -> str | None:
        """Return the link to download it with `async_download_media`.

        Like photo links, it is signed and expires: get the conversation again
        for a fresh one.
        """
        return _str(self.raw_data, "awsUrl")


class LogbookDetails(ApiModel):
    """A conversation with its messages."""

    FIELDS: ClassVar[Fields] = {
        "summary": LogbookConversation,
        "messages": LogbookMessage,
    }

    @property
    def summary(self) -> LogbookConversation:
        """Return the conversation."""
        return LogbookConversation(_object(self.raw_data, "summary"))

    @property
    def messages(self) -> list[LogbookMessage]:
        """Return the messages."""
        return [LogbookMessage(item) for item in _objects(self.raw_data, "messages")]


class PlanningPart(ApiModel):
    """A planned part of a day of a child."""

    FIELDS: ClassVar[Fields] = {
        "startTime": None,
        "endTime": None,
        "attend": None,
        "bookingType": None,
        "bookingStatus": None,
        "absentType": None,
        "extraInfo": None,
    }

    @property
    def start_time(self) -> datetime | None:
        """Return the start time."""
        return from_millis(self.raw_data.get("startTime"))

    @property
    def end_time(self) -> datetime | None:
        """Return the end time."""
        return from_millis(self.raw_data.get("endTime"))

    @property
    def attend(self) -> bool | None:
        """Return whether the child attends."""
        return _bool(self.raw_data, "attend")

    @property
    def booking_type(self) -> str | None:
        """Return the booking type."""
        return _str(self.raw_data, "bookingType")

    @property
    def booking_status(self) -> str | None:
        """Return the booking status."""
        return _str(self.raw_data, "bookingStatus")

    @property
    def absent_type(self) -> str | None:
        """Return the type of absence."""
        return _str(self.raw_data, "absentType")

    @property
    def extra_info(self) -> str | None:
        """Return extra information."""
        return _str(self.raw_data, "extraInfo")


class CalendarChild(ApiModel):
    """The planning of a child on a calendar day."""

    FIELDS: ClassVar[Fields] = {
        "child": ChildSummary,
        "combinedPlanningParts": {"planningParts": PlanningPart},
    }

    @property
    def child(self) -> ChildSummary:
        """Return the child."""
        return ChildSummary(_object(self.raw_data, "child"))

    @property
    def planning_parts(self) -> list[PlanningPart]:
        """Return the planned parts of the day, of all combined plannings."""
        return [
            PlanningPart(part)
            for combined in _objects(self.raw_data, "combinedPlanningParts")
            for part in _objects(combined, "planningParts")
        ]


class CalendarDay(ApiModel):
    """A day of the calendar."""

    FIELDS: ClassVar[Fields] = {
        "date": None,
        "dayOfMonth": None,
        "dayType": None,
        "title": None,
        "children": CalendarChild,
    }

    @property
    def date(self) -> date | None:
        """Return the date."""
        return date_from_millis(self.raw_data.get("date"))

    @property
    def day_of_month(self) -> int | None:
        """Return the day of the month."""
        return _int(self.raw_data, "dayOfMonth")

    @property
    def day_type(self) -> str | None:
        """Return the type of the day."""
        return _str(self.raw_data, "dayType")

    @property
    def title(self) -> str | None:
        """Return the title."""
        return _str(self.raw_data, "title")

    @property
    def children(self) -> list[CalendarChild]:
        """Return the planning of the children."""
        return [CalendarChild(item) for item in _objects(self.raw_data, "children")]


class Booking(ApiModel):
    """A booking request, such as an extra day, a swap or an absence."""

    FIELDS: ClassVar[Fields] = {
        "bookingId": None,
        "requestType": None,
        "bookingType": None,
        "status": None,
        "absentType": None,
        "requestDateTime": None,
        "startDate": None,
        "endDate": None,
        "description": None,
        "child": ChildSummary,
    }

    @property
    def booking_id(self) -> str | None:
        """Return the ID."""
        return _str(self.raw_data, "bookingId")

    @property
    def request_type(self) -> str | None:
        """Return the request type."""
        return _str(self.raw_data, "requestType")

    @property
    def booking_type(self) -> str | None:
        """Return the booking type."""
        return _str(self.raw_data, "bookingType")

    @property
    def status(self) -> str | None:
        """Return the status."""
        return _str(self.raw_data, "status")

    @property
    def absent_type(self) -> str | None:
        """Return the type of absence."""
        return _str(self.raw_data, "absentType")

    @property
    def request_date_time(self) -> datetime | None:
        """Return when the booking was requested."""
        return from_millis(self.raw_data.get("requestDateTime"))

    @property
    def start_date(self) -> datetime | None:
        """Return the start date."""
        return from_millis(self.raw_data.get("startDate"))

    @property
    def end_date(self) -> datetime | None:
        """Return the end date."""
        return from_millis(self.raw_data.get("endDate"))

    @property
    def description(self) -> str | None:
        """Return the description."""
        return _str(self.raw_data, "description")

    @property
    def child(self) -> ChildSummary:
        """Return the child."""
        return ChildSummary(_object(self.raw_data, "child"))


class Album(_Named):
    """A photo album of a child."""

    FIELDS: ClassVar[Fields] = {
        **_Named.FIELDS,
        "type": None,
        "child": ChildSummary,
        "coverPhoto": Photo,
    }

    @property
    def type(self) -> str | None:
        """Return the type."""
        return _str(self.raw_data, "type")

    @property
    def child(self) -> ChildSummary:
        """Return the child."""
        return ChildSummary(_object(self.raw_data, "child"))

    @property
    def cover_photo(self) -> Photo | None:
        """Return the cover photo, if any."""
        cover = _object(self.raw_data, "coverPhoto")
        return Photo(cover) if cover else None


class AlbumDetails(Album):
    """A photo album of a child with a page of its photos and videos."""

    FIELDS: ClassVar[Fields] = {**Album.FIELDS, "photos": Photo}

    @property
    def photos(self) -> list[Photo]:
        """Return the photos and videos of the page."""
        return [Photo(item) for item in _objects(self.raw_data, "photos")]


@dataclass(frozen=True, slots=True)
class AbsenceSlot(ApiModel):
    """A planned part of a day that a child can be reported absent for.

    `child_id` is the child it belongs to; the portal nests it above the slot.
    """

    FIELDS: ClassVar[Fields] = {
        "plannedDate": None,
        "startTime": None,
        "endTime": None,
        "externalId": None,
        "attendanceCode": None,
        "attendanceSubCode": None,
        "metadata": None,
        "toConfirmDay": None,
        "childGroup": {"childGroupId": None, "name": None, "location": {"name": None}},
        "bookingDetail": {"booking": {"status": None}},
    }

    child_id: str | None

    @property
    def planned_date(self) -> date | None:
        """Return the day."""
        return date_from_millis(self.raw_data.get("plannedDate"))

    @property
    def start_time(self) -> datetime | None:
        """Return the start."""
        return from_millis(self.raw_data.get("startTime"))

    @property
    def end_time(self) -> datetime | None:
        """Return the end."""
        return from_millis(self.raw_data.get("endTime"))

    @property
    def child_group_id(self) -> str | None:
        """Return the ID of the group."""
        return _str(_object(self.raw_data, "childGroup"), "childGroupId")

    @property
    def child_group_name(self) -> str | None:
        """Return the name of the group."""
        return _str(_object(self.raw_data, "childGroup"), "name")

    @property
    def location_name(self) -> str | None:
        """Return the name of the location."""
        group = _object(self.raw_data, "childGroup")
        return _str(_object(group, "location"), "name")

    @property
    def external_id(self) -> str | None:
        """Return the ID of the planned attendance in the planning system."""
        return _str(self.raw_data, "externalId")

    @property
    def attendance_code(self) -> str | None:
        """Return the attendance code."""
        return _str(self.raw_data, "attendanceCode")

    @property
    def attendance_sub_code(self) -> str | None:
        """Return the attendance sub code."""
        return _str(self.raw_data, "attendanceSubCode")

    @property
    def metadata(self) -> str | None:
        """Return the opaque metadata of the slot, if any."""
        return _str(self.raw_data, "metadata")

    @property
    def booking_status(self) -> str | None:
        """Return the status of the booking the slot comes from, if any."""
        booking = _object(_object(self.raw_data, "bookingDetail"), "booking")
        return _str(booking, "status")

    @property
    def can_report(self) -> bool:
        """Return whether the portal lets the parent report this slot.

        Like the app: a slot with a day still to confirm that has not expired
        is disabled.
        """
        to_confirm = self.raw_data.get("toConfirmDay")
        expired = isinstance(to_confirm, dict) and bool(to_confirm.get("expired"))
        return not to_confirm or expired


class AbsenceDay(ApiModel):
    """A day with the planning of the children, to report absence for."""

    FIELDS: ClassVar[Fields] = {
        "localDateString": None,
        "date": None,
        "childPlanning": {
            "childGroupPlanning": {"childPlanning": AbsenceSlot},
            "child": {"childId": None},
        },
    }

    @property
    def date(self) -> date | None:
        """Return the day."""
        return _local_day(self.raw_data)

    @property
    def slots(self) -> list[AbsenceSlot]:
        """Return the slots of all children on the day."""
        return [
            AbsenceSlot(item, _str(_object(entry, "child"), "childId"))
            for entry in _objects(self.raw_data, "childPlanning")
            for group in _objects(entry, "childGroupPlanning")
            for item in _objects(group, "childPlanning")
        ]


@dataclass(frozen=True, slots=True)
class ExtraDaySlot(ApiModel):
    """A slot of a day that an extra day can be requested for.

    `child_id` and `day_millis` are of the child and the day the portal nests
    it under, the day as the portal sends it for requests; `day_type` is of
    the group it is offered for.
    """

    FIELDS: ClassVar[Fields] = {
        "startTime": None,
        "endTime": None,
        "label": None,
        "description": None,
        "metadata": None,
        "childGroup": {"childGroupId": None, "name": None, "location": {"name": None}},
    }

    child_id: str | None
    day_millis: int | None
    day_type: str | None

    @property
    def day(self) -> date | None:
        """Return the day of the slot."""
        return date_from_millis(self.day_millis)

    @property
    def start_time(self) -> datetime | None:
        """Return the start."""
        return from_millis(self.raw_data.get("startTime"))

    @property
    def end_time(self) -> datetime | None:
        """Return the end."""
        return from_millis(self.raw_data.get("endTime"))

    @property
    def label(self) -> str | None:
        """Return the name of the slot, like `Hele dag`."""
        return _str(self.raw_data, "label")

    @property
    def description(self) -> str | None:
        """Return the explanation of the slot, if any."""
        return _str(self.raw_data, "description")

    @property
    def metadata(self) -> str | None:
        """Return the opaque metadata of the slot."""
        return _str(self.raw_data, "metadata")

    @property
    def child_group_id(self) -> str | None:
        """Return the ID of the group."""
        return _str(_object(self.raw_data, "childGroup"), "childGroupId")

    @property
    def child_group_name(self) -> str | None:
        """Return the name of the group."""
        return _str(_object(self.raw_data, "childGroup"), "name")

    @property
    def location_name(self) -> str | None:
        """Return the name of the location."""
        group = _object(self.raw_data, "childGroup")
        return _str(_object(group, "location"), "name")


class ExtraDay(ApiModel):
    """A day with the slots an extra day can be requested for."""

    FIELDS: ClassVar[Fields] = {
        "localDateString": None,
        "date": None,
        "childPlanningAndAvailableSlots": {
            "child": {"childId": None},
            "childGroupPlanningAndAvailableSlots": {
                "dayType": None,
                "availableSlotsInfo": {"bookableSlots": ExtraDaySlot},
            },
        },
    }

    @property
    def date(self) -> date | None:
        """Return the day."""
        return _local_day(self.raw_data)

    @property
    def slots(self) -> list[ExtraDaySlot]:
        """Return the bookable slots of all children on the day.

        Slots with manual times are not included: they are not in the
        captured responses.
        """
        day = _int(self.raw_data, "date")
        return [
            ExtraDaySlot(item, _str(_object(entry, "child"), "childId"), day, day_type)
            for entry in _objects(self.raw_data, "childPlanningAndAvailableSlots")
            for group in _objects(entry, "childGroupPlanningAndAvailableSlots")
            for day_type in (_str(group, "dayType"),)
            for item in _objects(_object(group, "availableSlotsInfo"), "bookableSlots")
        ]


class DayTypeCost(ApiModel):
    """The cost of the slots of a day of one type."""

    FIELDS: ClassVar[Fields] = {
        "dayType": None,
        "cost": None,
        "creditUnit": None,
        "canPayWithCredit": None,
        "canPayRemainingOnInvoice": None,
    }

    @property
    def day_type(self) -> str | None:
        """Return the type of day."""
        return _str(self.raw_data, "dayType")

    @property
    def cost(self) -> float | None:
        """Return the cost."""
        value = self.raw_data.get("cost")
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        return float(value)

    @property
    def credit_unit(self) -> str | None:
        """Return the unit of credit the cost is in, like `hours`."""
        return _str(self.raw_data, "creditUnit")

    @property
    def can_pay_with_credit(self) -> bool | None:
        """Return whether credit can pay for it."""
        return _bool(self.raw_data, "canPayWithCredit")

    @property
    def can_pay_remaining_on_invoice(self) -> bool | None:
        """Return whether what credit does not cover can go on the invoice."""
        return _bool(self.raw_data, "canPayRemainingOnInvoice")


@dataclass(frozen=True, slots=True)
class ExtraDayCosts(ApiModel):
    """What the slots a child selects for a day cost.

    `day_millis` is the day, as the portal sends it.
    """

    FIELDS: ClassVar[Fields] = {
        "costsPerDayType": DayTypeCost,
        "child": {"childId": None},
    }

    day_millis: int | None

    @property
    def day(self) -> date | None:
        """Return the day."""
        return date_from_millis(self.day_millis)

    @property
    def child_id(self) -> str | None:
        """Return the ID of the child."""
        return _str(_object(self.raw_data, "child"), "childId")

    @property
    def costs(self) -> list[DayTypeCost]:
        """Return the cost per type of day."""
        return [
            DayTypeCost(item) for item in _objects(self.raw_data, "costsPerDayType")
        ]


class BookingResult(ApiModel):
    """The outcome of an absence report or an extra day request."""

    FIELDS: ClassVar[Fields] = {
        "hasValidationMessages": None,
        "childValidationMessages": None,
        "partiallyProcessed": None,
        "directlyApproved": None,
    }

    @property
    def has_validation_messages(self) -> bool:
        """Return whether the portal found problems per child and day."""
        return _bool(self.raw_data, "hasValidationMessages") is True

    @property
    def child_validation_messages(self) -> list[dict[str, Any]]:
        """Return the problems, each with `childId`, `date` and messages."""
        return _objects(self.raw_data, "childValidationMessages")

    @property
    def partially_processed(self) -> bool | None:
        """Return whether only part of the request was processed."""
        return _bool(self.raw_data, "partiallyProcessed")

    @property
    def directly_approved(self) -> bool | None:
        """Return whether the request was approved right away.

        Otherwise the organisation has to approve it.
        """
        return _bool(self.raw_data, "directlyApproved")
