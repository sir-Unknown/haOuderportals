"""Constants for the KOVnet client."""

from __future__ import annotations

AUTH_BASE = "https://auth.kovnet.nl"
SIGNIN_PATH = "/signin"
CHECK_USERS_PATH = "/check_users"

APP_BASE = "https://app.kovnet.nl"
CHILDREN_PATH = "/parents/locations/{location_id}/children"
CONTRACTS_PATH = "/parents/locations/{location_id}/contracts.json"
DAILY_REPORTS_PATH = (
    "/parents/locations/{location_id}/children/{child_id}/daily_reports"
)
CONTRACT_ROSTER_PATH = "/parents/contract_rostars/{roster_id}"
CHATS_PATH = "/chats"

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
