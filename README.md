# pyOuderportaal

Async Python client for the unofficial parent API of Konnect / KidsKonnect
childcare portals (`https://<tenant>.ouderportaal.nl`). Read-only.

## Usage

```python
import asyncio
from datetime import date

from aiohttp import ClientSession

from pyouderportaal import OuderportaalAuth, OuderportaalClient


async def main() -> None:
    async with ClientSession() as session:
        auth = OuderportaalAuth(session, "mytenant", "parent@example.com", "secret")
        client = OuderportaalClient(auth)
        for child in await client.async_get_children():
            print(child.first_name)
        for day in await client.async_get_calendar(
            date(2026, 12, 1), date(2026, 12, 7)
        ):
            print(day.date, [c.child.first_name for c in day.children])


asyncio.run(main())
```

Each model wraps the JSON object in `raw_data` and exposes snake-case
properties; missing fields read as `None` or `[]`. Dates and times are epoch
milliseconds, as sent by the API.

## Authentication

- `PUT /auth-api/login` with username and password returns a short-lived token
  and sets a `__Host-refresh_token` cookie. Requests send the token as
  `Authorization: Bearer`.
- Before the token expires, `PUT /auth-api/token` renews it with the cookie.
  When renewing fails, or the API rejects the token, the library signs in again.
- `OuderportaalAuth.async_logout()` ends the session (`PUT /auth-api/logout`).
- A second factor (code by email), a captcha after failed logins, or a forced
  password reset raise `OuderportaalVerificationRequiredError`; complete that
  step on the website. Rejected credentials raise `OuderportaalAuthError`
  with the portal's message code; network and server errors raise
  `OuderportaalConnectionError`. All derive from `OuderportaalError`.

## Calls

All paths are under `/restservices-parent`.

| Method | Endpoint | Returns |
| --- | --- | --- |
| `async_get_parent()` | `GET /parent` | `Parent` |
| `async_get_children()` | `GET /children` | `list[Child]` (active children) |
| `async_get_locations()` | `GET /location/locations` | `list[Location]` |
| `async_get_notifications()` | `GET /notification/notifications` | `Notifications` |
| `async_get_timeline(offset=0)` | `GET /timeline/cards/v2/{offset}` | `list[TimelineCard]` |
| `async_get_logbook(start, end)` | `GET /logbook/overview?from=&to=` | `list[LogbookConversation]` |
| `async_get_logbook_details(hash)` | `GET /logbook/details/{hash}/summary/true` | `LogbookDetails` |
| `async_get_calendar(start, end)` | `GET /calendar/{start}/until/{end}` | `list[CalendarDay]` |
| `async_get_bookings(index=0)` | `GET /booking/parent/overview?index=` | `list[Booking]` |
| `async_get_newsletters(start, end)` | `GET /newsletter?from=&to=` | `Newsletters` |
| `async_get_albums()` | `GET /v2/albums/overview` | `list[Album]` |

Opening a conversation with `async_get_logbook_details` may mark it as read on
the portal.

## What is inferred

The sign-in (`authToken`, `expiration`, the `__Host-refresh_token` cookie) and
the answers of the parent, children, locations, notifications, timeline,
logbook, calendar, bookings, albums and newsletter calls were checked against
a signed-in account, with `yyyyMMdd` dates for the calendar and logbook. Not
verified yet:

- Renewing the token with `PUT /auth-api/token` and the
  `secondFactorRequired` flag, taken from the login web app and prior art.
- The `from`/`to` dates of the newsletters (`yyyyMMdd`, from prior art), the
  meaning of the timeline `offset` (card number) and the booking `index`
  (page number), and the answer of `async_get_logbook_details`.

## License

GPL-3.0-or-later.
