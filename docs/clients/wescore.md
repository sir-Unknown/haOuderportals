# pyWeScore

Async Python client for the unofficial API of the WeScore parent app (`<school>.we-score.nl`), the pupil tracking system of Dutch swim schools. It signs in like the parent web app and exposes calls for a Home Assistant integration: the children with their swimming level and progress, the planned lessons, course scores, the credits and available lessons to reschedule ("inhalen") a missed lesson, and the actions of the web app: send a message, sign a child off ("afmelden") or up again, and book a lesson.

## Usage

```python
import asyncio

from aiohttp import ClientSession
from pywescore import WeScoreAuth, WeScoreClient


async def main() -> None:
    async with ClientSession() as session:
        # `school` is the subdomain of the parent app: example.we-score.nl
        auth = WeScoreAuth(
            session, "example", email="ouder@example.com", password="secret"
        )
        client = WeScoreClient(auth)

        for pupil in await client.async_get_pupils():
            course = pupil.active_course
            print(pupil.first_name, course and course.course and course.course.name)

        lesson = await client.async_get_next_lesson()
        if lesson is not None:
            print(lesson.starts_at, lesson.is_cancelled)

        # Store this and pass it as `access_token=` next time.
        print(auth.access_token)


asyncio.run(main())
```

### Authentication

`WeScoreAuth` signs in with the `LoginUser` mutation and sends the access token in the `X-We-Score-Access-Token` header, like the web app. `auth.request(query, variables)` runs a GraphQL document and returns its `data`.

- Every swim school has its own API at `https://<school>.we-score-api.nl/graphql`. Pass the subdomain of the parent app as `school`.
- Pass `access_token=` instead of, or together with, `email` and `password` to resume a session. When the token is rejected and credentials are known, it signs in again.
- The API can send a renewed token in any response. `auth.access_token` follows it, so store it after requests.
- `auth.async_login()` signs in explicitly, for example to check credentials. `auth.async_logout()` invalidates the token.
- Two-factor sign-in (`next_step` of the login) is not supported, and raises `WeScoreAuthError`.
- Accounts without the `access-guardian` permission are refused, like the web app does.
- Every request times out after 30 seconds.

### Data models

The models wrap the JSON of the API in `raw_data`. Their properties use the field names of the API in snake case (`planningStatus` → `planning_status`). A missing or mistyped field reads as `None`, or as an empty list. IDs are strings, as GraphQL sends them. Dates and timestamps are strings as sent by the API; lesson times look like `2026-12-19 09:00:00`, in the local time of the swim school.

Codes stay plain values, so an unknown code still reads. `PlannedLessonState` gives the meaning of `PlannedLesson.state`, taken from the web app: `0` is cancelled by the swim school. A `LessonRegistration` with a negative `state` means the child was signed off (`is_cancelled`). The meaning of `PupilCourse.state` is not known.

### API calls

| Method | Returns |
| --- | --- |
| `async_get_me()` | `User`, with `permissions` and `has_customer_access` |
| `async_get_pupils()` | `list[Pupil]`: the children, with `pupil_courses`, `planning_status` (lesson counts and progress), `active_course`, and the reschedule credits: `subscriptions`, `lesson_credits` and `reschedule_providers` |
| `async_get_planned_lessons(*, page, per_page, pupil_ids, weeks, confirmed, include_staff)` | `PlannedLessons`: a page of upcoming lessons with the registrations of the children; `include_staff` adds the instructors |
| `async_get_next_lesson(*, weeks)` | `PlannedLesson` or `None`: the first lesson with a confirmed registration |
| `async_get_pupil_course_scores(pupil_id, course_id)` | `PupilCourseScores`: competencies, the latest score (0–3) per competency and the progress |
| `async_get_available_lesson_slots(pupil_uuid, provider_selector, *, include_staff)` | `list[LessonSlot]`: the lessons a child can be rescheduled to with a provider of credits; `include_staff` adds the instructors |

Paginated results have `data`, `current_page`, `last_page` and `total`.

### Write actions

:warning: **Not yet verified against a live account.** The mutations are taken from the parent web app and validated against the GraphQL schema of the API, but never sent. What each docstring marks as inferred (the fields of the returned lesson, the credit a sign-off uses or earns) is unconfirmed. All of them need `User.has_customer_access`.

| Method | What it does |
| --- | --- |
| `async_get_message_subjects()` | `list[MessageSubject]`: the subjects to choose from |
| `async_send_message(message, *, subject_id)` | Sends a message to the swim school (max. 4000 characters). The web app has no replies: every message starts a new one |
| `async_get_parent_app_config()` | `ParentAppConfig`: the swim school's rules for signing off (minutes before, days ahead) and the offered reasons |
| `async_report_absence(lesson_id, pupil_uuid, reason)` | Signs a child off for a planned lesson. A `reason` is required: one of `ParentAppConfig.cancellation_reasons`, or a text of your own |
| `async_get_reassign_info(lesson_id, pupil_uuid)` | `LessonReassignInfo`: whether the child can be signed up again, and with which `provider_selector` |
| `async_reassign_lesson(lesson_id, pupil_uuid, provider_selector)` | Signs a signed-off child up again |
| `async_reschedule_lesson(pupil_uuid, provider_selector, slot)` | Books a child into a `LessonSlot` with a credit |

`PlannedLesson.can_report_absence(config, now)` and `can_reassign(config, now)` tell whether the web app offers the action, like the web app. Pass the local time of the swim school as `now`.

A write is **never retried** after a network error, timeout or server error, because the API may have carried it out: `WeScoreConnectionError` then means "unknown, check first". Only a refused token is renewed and sent again. A refusal raises `WeScoreApiError`, with the explanation of the API in `reason` and `validation` (the messages per input field).

### Rescheduling

A missed lesson is rescheduled with credit of a subscription (`PupilSubscription.reschedule_credit`, which can be a fraction) or with lesson credits like a swim card (`LessonCredits.available_credits`). `Pupil.reschedule_providers` lists them as the web app offers them: the subscriptions that allow rescheduling or have credit, then the lesson credits. One with `can_reschedule` has at least one credit left. Its `provider_selector`, like `pupil_subscription:151` or `lesson_credit_type:171`, selects the lessons it can book:

```python
for pupil in await client.async_get_pupils():
    for provider in pupil.reschedule_providers:
        if provider.can_reschedule and pupil.uuid and provider.provider_selector:
            slots = await client.async_get_available_lesson_slots(
                pupil.uuid, provider.provider_selector
            )
```

Book a slot with `async_reschedule_lesson()`. The web app offers rescheduling only to users with the `access-customer` permission (`User.has_customer_access`); a guardian added by the customer may lack it.

### Errors

| Exception | Meaning | What to do |
| --- | --- | --- |
| `WeScoreAuthError` | Credentials or access token rejected, or the sign-in failed | Ask for the credentials again |
| `WeScoreConnectionError` | Network error, timeout, server error or unexpected response | Retry later. After a write: check first, it may have been carried out |
| `WeScoreApiError` | The API refused a query or write of a signed-in user, like data the account has no permission for or a lesson that cannot be signed off anymore; `category` holds the GraphQL error category, `reason` and `validation` the explanation | Do not retry; skip that data |

All derive from `WeScoreError`. A token that the API refuses for a query is checked with the `me` query first: when `me` still works, the account lacks the permission (`WeScoreApiError`); otherwise the token expired, and the client signs in again.

## Installation

The package is not published on PyPI, and for now there are no releases. Install the latest commit of `main` from GitHub:

```bash
pip install "pywescore @ git+https://github.com/sir-Unknown/pyWeScore.git@main"
```

To develop against a local checkout, install it in editable mode and stop Home Assistant from replacing it:

```bash
uv pip install -e ../pyWeScore
hass --skip-pip-packages pywescore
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

1. Bump `version` in `pyproject.toml`.
2. Tag the commit as `v<version>` and push the tag.
3. The release workflow checks that the tag matches the version, runs the checks, builds the sdist and wheel, and attaches them to a GitHub release.
4. Pin the integration's `manifest.json` to the tag, as `git+https://github.com/sir-Unknown/pyWeScore@v<version>#pywescore==<version>`.

## Disclaimer

Not affiliated with WeScore. Changes to the website/API can break this library.

## License

GPL-3.0-or-later (see `LICENSE`).
