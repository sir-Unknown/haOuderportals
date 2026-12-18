# Spond client

Async client for the unofficial Spond API (`https://api.spond.com/core/v1/`),
the app of sports clubs and teams. It reads the events ("sponds": trainings,
matches, activities) of the user's groups, the responses of the members the
user answers for (like a child), their tasks, and the notifications about
cancelled or changed events, and it accepts or declines an invitation.

Built from a capture of the Spond web app only.

## Usage

```python
from aiohttp import ClientSession

from custom_components.ouderportals.clients.spond import SpondAuth, SpondClient


async with ClientSession() as session:
    auth = SpondAuth(session, username="parent@example.com", password="secret")
    client = SpondClient(auth)
    for spond in await client.async_get_sponds():
        for member_id in spond.behalf_of_ids:
            print(spond.heading, spond.start_timestamp, spond.response_of(member_id))
```

## Authentication

`POST auth2/login` with the e-mail address and password returns an
`accessToken` (`{token, expiration}`, valid for less than a day), sent as
`Authorization: Bearer`, and a `refreshToken`. `auth.token` is the refresh
token: store it after requests and pass it as `token=` to resume a session.

- An access token that is about to expire is renewed before a request, one
  Spond rejects (401) after it: `POST auth2/login/refresh` with
  `{"value": <refresh token>}`. When Spond refuses the refresh token, the
  client signs in again with the credentials.
- With two-factor authentication, the sign-in returns a challenge (`token`,
  and `phoneNumber` or `channel`) instead of tokens, and `async_login()`
  raises `PortalVerificationRequiredError`. `async_login(code=...)` on the same
  `SpondAuth` sends `POST auth2/2fa/verify` with `{token, code}`. Renewing
  with the refresh token needs no code, so the code is asked only once.

Inferred: the refresh and two-factor requests come from the Android app
(4.68.1, static analysis), not from a live account.

## Calls

| Method | Endpoint | Returns |
| --- | --- | --- |
| `async_get_sponds(*, min_end, max_start, max_events, include_scheduled)` | `GET sponds` | `list[Spond]`, earliest first, from now on unless `min_end` is given |
| `async_get_spond(spond_id)` | `GET sponds/{id}` | `Spond` |
| `async_get_groups()` | `GET groups` | `list[SpondGroup]`: the groups of the user with their `name` and `club_name`; members are not kept |
| `async_get_updates(lang="nl")` | `GET activities/summary` | `list[SpondUpdate]`: `cancelled_spond`, `update_spond`, … |
| `async_get_posts(max_posts=20)` | `GET posts` | `list[SpondPost]`: posts in the user's groups, with `title`, `body`, `media` and `unread`; comments, reactions, polls and who wrote them are not kept |
| `async_open_media(url)` | `GET <url>` | async context manager with a `MediaStream`, for a photo or video of a post |
| `async_respond(spond, member_id, *, accepted)` | `PUT sponds/{id}/responses/{member}` | the new `ResponseStatus` of the member |

`GET posts` requests `type=PLAIN`, as the web app does for its group post feed.
The fields of a post (`ApiPost`, `ApiPostMedia`) come from the Android app
4.68.1. The group post feed has not been confirmed with a live account that
has posts.

A `Spond` has its title, description, start and end, location (with
`location_text` for a calendar and `coordinates`), whether it is
cancelled (and why), match details (`HOME`/`AWAY`, team and opponent), the
group, `behalf_of_ids` (the members the user answers for) with
`response_of(member_id)`, and its `tasks` (like driving) with
`assigned_to(member_ids)`.

### Privacy

The models keep only their own fields. An event never keeps the member list of
its group (names, e-mail addresses and phone numbers of other members and
their guardians), its comments, or the responses and tasks of other members.
Comments and profile details are not requested.

### Responding

`async_respond` sends `{accepted: true|false}` for one of `behalf_of_ids`.
It is not retried after a network error, a timeout or a server error, because
Spond may have saved it: `PortalConnectionError` then means "unknown, check
first". A refusal raises `PortalApiError`. Paid events and a reason to decline
are not supported. Not yet sent by this library to a live account.

## Errors

| Exception | Meaning |
| --- | --- |
| `PortalAuthError` | Sign-in refused or token rejected without credentials |
| `PortalConnectionError` | Network error, timeout, server error or unexpected response |
| `PortalApiError` | Not allowed for the account (403), or a refused response; `status` is the HTTP status |

## What is inferred

Checked against a live account: the sign-in, the shape and 24-hour lifetime of
`accessToken`, the time filters (ISO 8601 in UTC), reading events and one
event with the responses of the user's member, tasks and location fields, and
the notifications. From the capture: the response request with its
answer.
