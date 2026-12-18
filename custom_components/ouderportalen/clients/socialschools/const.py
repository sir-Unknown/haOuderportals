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
COMMUNITY_POST_PATH = "/api/v1/communityposts/{post_id}"
COMMUNITIES_PATH = "/api/v1/communities"
ARCHIVED_COMMUNITIES_PATH = "/api/v1/communities/archived"
COMMUNITY_TIMELINE_PATH = "/api/v1/communities/{community_id}/posts"
COMMUNITY_MEDIA_PATH = "/api/v1/communities/{community_id}/media"
COMMUNITY_DOCUMENTS_PATH = "/api/v1/communities/{community_id}/documents"
NOTIFICATIONS_PATH = "/api/v1/notifications"
NOTIFICATION_STATS_PATH = "/api/v1/notifications/stats"
EVENTS_PATH = "/api/v1/events"
INBOXES_PATH = "/api/v1/inboxes"
INBOX_TOPICS_PATH = "/api/v1/inboxes/{inbox_id}/topics"
TOPIC_MESSAGES_PATH = "/api/v1/inboxes/{inbox_id}/topics/{topic_id}/messages"
CURRENT_ABSENCE_REPORTS_PATH = "/api/v1/absencereport/current"
STUDENT_ABSENCE_REPORTS_PATH = "/api/v1/absencereport/students/{student_id}"
STUDENT_LEAVE_REPORTS_PATH = "/api/v1/leavereports/student/{student_id}"
PARENT_MEETINGS_PATH = "/api/v1/meetings/sets/parents"
ABSENCE_REPORT_TYPES_PATH = "/api/v1/absencereporttype"
ABSENCE_REPORTS_PATH = "/api/v1/absencereport"
ABSENCE_REPORT_PATH = "/api/v1/absencereport/{report_id}"
ABSENCE_REPORT_CLOSE_PATH = "/api/v1/absencereport/{report_id}/close"
MEETING_LOCATION_TYPE_PATH = (
    "/api/v1/meetings/sets/{set_id}/meetings/{meeting_id}/meetingLocationType"
)
MEETING_TIMESLOT_PATH = "/api/v1/meetings/sets/{set_id}/timeslots/{timeslot_id}"
# The fields of a time slot the web app sends to book or free it.
TIMESLOT_FIELDS = (
    "id",
    "start",
    "end",
    "status",
    "blockId",
    "meetingId",
    "timestamp",
    "notes",
)
# The longest message the web app accepts.
MESSAGE_MAX_LENGTH = 5000

# Total timeout of a single HTTP request, in seconds.
REQUEST_TIMEOUT = 30
