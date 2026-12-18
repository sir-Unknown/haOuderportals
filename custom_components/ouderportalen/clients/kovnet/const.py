"""Constants for the KOVnet client."""

from __future__ import annotations

# JSON API of the KOVnet Ouderapp.
API_BASE = "https://app.kovnet.nl/api/v2/"

LOGIN_PATH = "auth/get_tokens/"
PROFILE_PATH = "user/profile/"
SCHEDULE_PATH = "contracts/{contract_id}/schedule"
MESSAGES_PATH = "messages/"
CHATS_PATH = "chats/"
CHAT_MESSAGES_PATH = "chats/messages"
NEWSLETTERS_PATH = "newsletters/"

# Codes in `{"success": false, "code": ...}` answers.
CODE_ACCESS_DENIED = 10
CODE_WRONG_CREDENTIALS = 13
CODE_TWO_FACTOR_REQUIRED = 15

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
