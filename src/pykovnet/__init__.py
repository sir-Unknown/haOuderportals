"""Async client for the unofficial API of the KOVnet Ouderapp."""

from __future__ import annotations

from .auth import KOVnetAuth, token_expiry
from .client import KOVnetClient
from .exceptions import (
    KOVnetApiError,
    KOVnetAuthError,
    KOVnetConnectionError,
    KOVnetError,
    KOVnetTwoFactorRequiredError,
)
from .models import (
    Account,
    Chat,
    ChatMessage,
    Child,
    Closing,
    ClosingDate,
    Contract,
    Group,
    Location,
    Message,
    Newsletter,
    Occupation,
    Organization,
    Period,
    Profile,
    Schedule,
    User,
    Workday,
)

__all__ = [
    "Account",
    "Chat",
    "ChatMessage",
    "Child",
    "Closing",
    "ClosingDate",
    "Contract",
    "Group",
    "KOVnetApiError",
    "KOVnetAuth",
    "KOVnetAuthError",
    "KOVnetClient",
    "KOVnetConnectionError",
    "KOVnetError",
    "KOVnetTwoFactorRequiredError",
    "Location",
    "Message",
    "Newsletter",
    "Occupation",
    "Organization",
    "Period",
    "Profile",
    "Schedule",
    "User",
    "Workday",
    "token_expiry",
]
