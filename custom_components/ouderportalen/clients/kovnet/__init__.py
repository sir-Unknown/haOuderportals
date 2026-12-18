"""Async client for the unofficial API of the KOVnet Ouderapp."""

from __future__ import annotations

from .auth import KOVnetAuth, token_expiry
from .client import KOVnetClient
from .models import (
    Account,
    Chat,
    ChatMessage,
    Child,
    Closing,
    ClosingDate,
    Group,
    Location,
    Message,
    Newsletter,
    Occupation,
    Organization,
    Period,
    Profile,
    Schedule,
    Workday,
)

__all__ = [
    "Account",
    "Chat",
    "ChatMessage",
    "Child",
    "Closing",
    "ClosingDate",
    "Group",
    "KOVnetAuth",
    "KOVnetClient",
    "Location",
    "Message",
    "Newsletter",
    "Occupation",
    "Organization",
    "Period",
    "Profile",
    "Schedule",
    "Workday",
    "token_expiry",
]
