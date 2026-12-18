"""Constants of the Spond API client."""

from __future__ import annotations

API_BASE = "https://api.spond.com/core/v1/"
LOGIN_PATH = "auth2/login"
SPONDS_PATH = "sponds"
SPOND_PATH = "sponds/{spond_id}"
RESPONSE_PATH = "sponds/{spond_id}/responses/{member_id}"
UPDATES_PATH = "activities/summary"

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
