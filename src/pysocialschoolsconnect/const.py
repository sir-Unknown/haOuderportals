"""Constants for the Social Schools API client."""

from __future__ import annotations

OAUTH_BASE = "https://login.socialschools.eu"
AUTHORIZATION_ENDPOINT = f"{OAUTH_BASE}/connect/authorize"
TOKEN_ENDPOINT = f"{OAUTH_BASE}/connect/token"

CLIENT_ID = "eu.socialschools.webapp"
REDIRECT_URI = "https://app.socialschools.eu/callback.html"
# OAuth scopes requested during login.
SCOPE = "openid SocsWebApi"

API_BASE = "https://api.socialschools.eu"
CURRENT_USER_PATH = "/api/v1/useraccounts/current"
COMMUNITY_POSTS_PATH = "/api/v1/communityposts"

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
