"""Constants of the Spond API client."""

from __future__ import annotations

API_BASE = "https://api.spond.com/core/v1/"
LOGIN_PATH = "auth2/login"
REFRESH_PATH = "auth2/login/refresh"
VERIFY_PATH = "auth2/2fa/verify"
SPONDS_PATH = "sponds"
SPOND_PATH = "sponds/{spond_id}"
RESPONSE_PATH = "sponds/{spond_id}/responses/{member_id}"
UPDATES_PATH = "activities/summary"
GROUPS_PATH = "groups"
POSTS_PATH = "posts"

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
