# pySocialSchoolsConnect

Async Python client for the unofficial Social Schools (`socialschools.eu`) API. It performs the OAuth2 + PKCE login and exposes the API calls used by the Home Assistant integration [haSocialSchoolsConnect](https://github.com/sir-Unknown/haSocialSchoolsConnect).

## Usage

```python
import asyncio

from aiohttp import ClientSession
from pysocialschoolsconnect import SocialSchoolsAuth, SocialSchoolsClient


async def main() -> None:
    async with ClientSession() as session:
        auth = SocialSchoolsAuth(session, username="me", password="secret")
        client = SocialSchoolsClient(auth)

        user = await client.async_get_current_user()
        role = user.roles[0]
        assert role.type is not None and role.school and role.school.id
        posts = await client.async_get_community_posts(
            role.type, role.school.id, limit=10
        )

        print(user.display_name, posts.total_count)
        for post in posts.values:
            print(post.created, post.title)

        # Store this and pass it as `token=` next time.
        print(auth.token)


asyncio.run(main())
```

### Authentication

`SocialSchoolsAuth` signs in, refreshes the access token when needed, and makes the authenticated requests (`auth.request(method, path)` returns the decoded JSON).

- Pass the refresh token as `token=` instead of, or together with, `username` and `password` to resume a session. When the refresh token is rejected and credentials are known, it signs in again.
- `auth.token` (the refresh token) can change after any request. Store it.
- The sign-in uses cookies. Give it a session whose cookie jar is not shared with unrelated code. In Home Assistant, use `async_create_clientsession(hass)`, not the shared session.
- Every request times out after 30 seconds.

### Data models

The models wrap the JSON of the API in `raw_data`. Their properties use the field names of the API in snake case (`displayName` → `display_name`). `raw_data` keeps only the fields the model reads; the rest of an answer is dropped when it is read. A missing or mistyped field reads as `None`, or as an empty list. Moments are time-zone aware `datetime`s (see `clients/times.py`); the ISO 8601 strings in UTC the API sends stay in `raw_data`. An all-day event or absence starts at midnight UTC of its first day; see its `all_day`.

Numeric codes stay plain integers, so an unknown code still reads. `RoleType`, `CommunityType`, `EventType`, `MediaType`, `TopicType`, `LeaveReportStatus` and `TimeslotStatus` give their meaning, taken from the Social Schools web app and live responses: `report.status == LeaveReportStatus.APPROVED`. `LeaveReport.report_type` is not an enum: it is the ID of a leave type, and those differ per school.

### API calls

All calls except `async_get_current_user` and the media downloads act for one role of the user at a school: pass `role.type` and `role.school.id`. The API refuses these calls (403) without them. Student IDs are the IDs in `role.connections`. Timestamps you pass are `datetime`s; naive ones are local time.

| Method | Returns |
| --- | --- |
| `async_get_current_user()` | `User` |
| `async_get_community_posts(role_type_id, school_id, *, community_id, offset, limit, filter_type)` | `CommunityPosts`, of all communities or of `community_id` |
| `async_get_community_post(role_type_id, school_id, post_id)` | `CommunityPost`: the media of an album, or fresh media URLs |
| `async_get_communities(role_type_id, school_id, *, show_all)` | `Communities` |
| `async_get_archived_communities(role_type_id, school_id)` | `Communities` |
| `async_get_community_media(role_type_id, school_id, community_id, *, offset, limit)` | `MediaAlbums`: posts with images or videos; get the post for the media |
| `async_get_community_documents(role_type_id, school_id, community_id, *, offset, limit)` | `Documents` |
| `async_get_notifications(role_type_id, school_id, *, offset, limit)` | `Notifications` |
| `async_get_notification_stats(role_type_id, school_id)` | `NotificationStats`: unseen notifications, new posts, unseen topics per inbox |
| `async_get_events(role_type_id, school_id, start, end)` | `list[Event]` |
| `async_get_inboxes(role_type_id, school_id)` | `Inboxes` |
| `async_get_topics(role_type_id, school_id, inbox_id, *, offset, limit)` | `Topics`, each with its latest `Message` |
| `async_get_topic_messages(role_type_id, school_id, inbox_id, topic_id, *, offset, limit)` | `Messages` of a topic (`topic.id`), newest first, with their attachments |
| `async_get_current_absence_reports(role_type_id, school_id, *, include_all, offset, limit)` | `AbsenceReports` |
| `async_get_student_absence_reports(role_type_id, school_id, student_id, start, end, *, offset, limit)` | `AbsenceReports` |
| `async_get_student_leave_reports(role_type_id, school_id, student_id)` | `list[LeaveReport]` |
| `async_get_parent_meetings(role_type_id, school_id)` | `list[MeetingSet]`; `meeting_set.timeslots_of(meeting)` gives the time of a meeting, and is empty while it is not planned |
| `async_download_media(url)` | `bytes` of an attachment or thumbnail (`Media.full_path`, `thumb_md`, …) |
| `async_open_media(url)` | async context manager with a `MediaStream` (`clients/media.py`): `content_type`, `content_length` and `iter_chunks()`, for large files like videos |

Downloads time out after 30 seconds without progress, not 30 seconds in total. Media URLs are signed and expire. Download them soon after fetching the post or message, and do not store them. Store the post ID instead and get the post again with `async_get_community_post`. `Media.is_image`, `is_video` and `is_document` tell the kinds of files apart; `file_name` gives the name to save a download under.

### Write actions

**Not yet verified against a live account.** The paths and payloads are taken from the web app's JavaScript (`app.socialschools.eu`); none was sent by this library, and the captures hold no examples. The docstrings say what is inferred, like the response of a new report. A write is never retried after a network error, a timeout or a server error, because Social Schools may have carried it out: `PortalConnectionError` then means "unknown, check first".

| Method | What it does |
| --- | --- |
| `async_get_absence_report_types(role_type_id, school_id)` | `list[AbsenceReportType]`: the reasons, like sick; `require_end_date` tells whether a report needs an end |
| `async_report_absence(role_type_id, school_id, student_ids, report_type, start, *, end)` | Reports students absent (`POST /api/v1/absencereport`). Dates mean whole days, with `end` the last day; datetimes part of a day. Without `end` the absence lasts until it is ended |
| `async_end_absence(role_type_id, school_id, report, end)` | Ends an absence (`POST /api/v1/absencereport/{id}/close`) |
| `async_delete_absence(role_type_id, school_id, report_id)` | Deletes a report that has not started (`DELETE /api/v1/absencereport/{id}`) |
| `async_book_parent_meeting(role_type_id, school_id, meeting_set, timeslot, meeting, *, location_type)` | Books an `available` time slot for a meeting (`PUT /api/v1/meetings/sets/{set}/timeslots/{slot}`), or moves the meeting to it. When the round's `meeting_location_type` is `PARENTS_CHOOSE`, pass `location_type` (`ON_PREMISES` or `VIDEO`) |
| `async_cancel_parent_meeting(role_type_id, school_id, meeting_set, timeslot)` | Frees the booked time slot of a meeting |

Not supported: sending messages (left out on purpose) and requests for leave of absence (`leavereports/requests`, with documents and company details).

### Errors

| Exception | Meaning | What to do |
| --- | --- | --- |
| `PortalAuthError` | Credentials or refresh token rejected, or the sign-in failed | Ask for the credentials again |
| `PortalConnectionError` | Network error, timeout, server error or unexpected response | Retry later. After a write: check first, it may have been carried out |
| `PortalApiError` | Not allowed for the role (`status` 403), or a write refused with a 4xx status, like 409 or 410 for a time slot another family took | Do not retry or sign in again; skip that data, or read again and choose again |

All derive from `PortalError`; the errors are shared by all clients, in
`clients/errors.py`.

## Installation

The package is not published on PyPI, and for now there are no releases. Install the latest commit of `main` from GitHub:

```bash
pip install "pysocialschoolsconnect @ git+https://github.com/sir-Unknown/pySocialSchoolsConnect.git@main"
```

The Home Assistant integration uses the same requirement in its `manifest.json`. Home Assistant cannot check the version of a git requirement, so it reinstalls the package from `main` on every start. That keeps it on the latest commit, but GitHub must be reachable when Home Assistant starts, otherwise the integration does not load.

To develop against a local checkout, install it in editable mode and stop Home Assistant from replacing it:

```bash
uv pip install -e ../pySocialSchoolsConnect
hass --skip-pip-packages pysocialschoolsconnect
```

## Development

```bash
uv sync --group dev
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest --cov
```

CI requires at least 95% test coverage.

## Releases

The integration follows `main` for now. When releases start:

1. Bump `version` in `pyproject.toml`.
2. Tag the commit as `v<version>` and push the tag.
3. The release workflow checks that the tag matches the version, runs the checks, builds the sdist and wheel, and attaches them to a GitHub release.
4. Pin the integration's `manifest.json` to the tag, as `git+https://github.com/sir-Unknown/pySocialSchoolsConnect@v<version>#pysocialschoolsconnect==<version>`. The `#…==<version>` suffix lets Home Assistant see that the version is installed, so it does not reinstall on every start.

## Disclaimer

Not affiliated with Social Schools. Changes to the website/API can break this library.

## License

MIT (see `LICENSE`).
