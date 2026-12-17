"""Async Python client for the unofficial Konnect ouderportaal API."""

from __future__ import annotations

from .auth import MediaStream, OuderportaalAuth
from .client import OuderportaalClient
from .exceptions import (
    OuderportaalAuthError,
    OuderportaalConnectionError,
    OuderportaalError,
    OuderportaalVerificationRequiredError,
)
from .models import (
    Address,
    Album,
    AlbumDetails,
    Booking,
    CalendarChild,
    CalendarDay,
    Child,
    ChildSummary,
    Group,
    Journal,
    Location,
    LogbookConversation,
    LogbookDetails,
    LogbookMessage,
    Newsletter,
    Newsletters,
    Notifications,
    OtherParent,
    Parent,
    Photo,
    PlanningPart,
    TimelineCard,
)

__all__ = [
    "Address",
    "Album",
    "AlbumDetails",
    "Booking",
    "CalendarChild",
    "CalendarDay",
    "Child",
    "ChildSummary",
    "Group",
    "Journal",
    "Location",
    "LogbookConversation",
    "LogbookDetails",
    "LogbookMessage",
    "MediaStream",
    "Newsletter",
    "Newsletters",
    "Notifications",
    "OtherParent",
    "OuderportaalAuth",
    "OuderportaalAuthError",
    "OuderportaalClient",
    "OuderportaalConnectionError",
    "OuderportaalError",
    "OuderportaalVerificationRequiredError",
    "Parent",
    "Photo",
    "PlanningPart",
    "TimelineCard",
]
