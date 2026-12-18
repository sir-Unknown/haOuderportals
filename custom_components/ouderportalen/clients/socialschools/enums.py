"""Meaning of the numeric codes in the Social Schools API.

The values come from the Social Schools web app and from live responses.
Models return the plain numbers, so a code that is not listed here still
reads; compare them with these enums, like
`report.status == LeaveReportStatus.APPROVED`.
"""

from __future__ import annotations

from enum import IntEnum


class RoleType(IntEnum):
    """The kind of a role (`Role.type`, `Person.role_type`)."""

    PARENT = 1
    EMPLOYEE = 2
    STUDENT = 3
    # An external service that posts for the school; it has no user profile.
    INTEGRATION = 4
    # A shared inbox, like the inbox of the school office.
    INBOX = 10


class EventType(IntEnum):
    """The kind of a calendar event (`Event.type`)."""

    EVENT = 1
    # A booked parent-teacher meeting; its ID is the ID of the time slot.
    PARENT_MEETING = 2


class CommunityType(IntEnum):
    """The kind of a community (`Community.type`)."""

    GENERAL = 1
    CLASS = 2
    SCHOOL = 3
    FOUNDATION = 4


class MediaType(IntEnum):
    """The kind of a file (`Media.type`)."""

    IMAGE = 1
    VIDEO = 2
    DOCUMENT = 3


class TopicType(IntEnum):
    """The kind of a conversation (`Topic.topic_type`)."""

    GROUP = 1
    # Sent to several people as separate conversations, the sub-topics.
    INDIVIDUAL = 2


class LeaveReportStatus(IntEnum):
    """The status of a request for leave (`LeaveReport.status`)."""

    DRAFT = 1
    SUBMITTED = 2
    REJECTED = 3
    APPROVED = 4
    DELETED = 5
    REVOKED = 6


class TimeslotStatus(IntEnum):
    """The status of a time slot of parent-teacher meetings (`Timeslot.status`)."""

    OPEN = 0
    BREAK = 1
    BLOCKED = 2
    # Taken by a meeting, of the user or of another family.
    ASSIGNED = 3


class MeetingLocationType(IntEnum):
    """Where a parent-teacher meeting takes place (`meeting_location_type`)."""

    ON_PREMISES = 1
    VIDEO = 2
    # Set on a round: each parent chooses on premises or video when booking.
    PARENTS_CHOOSE = 3
