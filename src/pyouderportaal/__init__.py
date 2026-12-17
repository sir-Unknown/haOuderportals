"""Async Python client for the unofficial Konnect ouderportaal API."""

from __future__ import annotations

from .auth import OuderportaalAuth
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
