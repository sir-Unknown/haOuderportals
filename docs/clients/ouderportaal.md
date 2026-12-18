# pyOuderportaal

Async Python client for the unofficial parent API of Konnect / KidsKonnect
childcare portals (`https://<tenant>.ouderportaal.nl`). Reads the parent's data
and makes the requests of the parent web app: report a child absent, request
extra days, send messages and sign up for parent meetings.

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
| `async_get_newsletter(id)` | `GET /newsletter/generated/{id}` | `Newsletter` with `full_source` (HTML) |
| `async_get_albums()` | `GET /v2/albums/overview` | `list[Album]` |
| `async_get_album(child_id, index=0, nr_of_photos=40)` | `GET /children/{child_id}/album?index=&nrOfPhotos=` | `AlbumDetails` with `photos` |
| `async_download_media(url)` | `GET <url>` | `bytes` of a photo or video |
| `async_open_media(url)` | `GET <url>` | async context manager with a `MediaStream`: `content_type`, `content_length` and `iter_chunks()`, for large files like videos |

`LogbookMessage.attachments` are the files of a message; download one with
`async_download_media(attachment.url)`. Like photo links, the links are signed
and expire.

A part of the portal the organisation did not enable for the account, like
parent meetings, answers 403: that raises `OuderportaalApiError`, not
`OuderportaalAuthError`, because signing in again does not help.

Opening a conversation with `async_get_logbook_details`, or a newsletter with
`async_get_newsletter`, may mark it as read on the portal.

`async_get_album` takes `Child.id` (also `Album.child.id`) and returns
`nr_of_photos` photos from photo number `index`. For the next page, add
`nr_of_photos` to `index`; a shorter page is the last one.

### Photos and videos

`Photo.thumb_url`, `medium_url` and `full_size_url` of timeline cards and
albums are signed links that expire. Download them soon after fetching the
card or album, and do not store them. The downloads send no token and keep the
URL as is, and time out after 30 seconds without progress, not 30 seconds in
total. `Photo.is_video` tells videos apart (`media_type` is `video`); of a
video, `full_size_url` is the video itself and `thumb_url` and `medium_url`
are still images.

```python
async with client.async_open_media(photo.full_size_url) as stream:
    with open("video.mp4", "wb") as file:
        async for chunk in stream.iter_chunks():
            file.write(chunk)
```

## Write actions

**Not yet verified against a live account.** The paths and payloads are taken
from the parent web app's JavaScript (and, where there is one, from a capture of
its responses); none was sent by this library. The docstrings say what is
inferred. A write is never retried after a network error, a timeout or a server
error, because the portal may have carried it out: `OuderportaalConnectionError`
then means "unknown, check first". A request the portal refuses raises
`OuderportaalApiError`, with `message_codes` and, for a booking, `validation`
(the problems per child and day).

| Method | Endpoint | Notes |
| --- | --- | --- |
| `async_get_absence_planning(child_ids, start, end)` | `GET /booking/parent/absent/children/{ids}/planning/{start}/{end}` | `list[AbsenceDay]`; `AbsenceDay.slots` are `AbsenceSlot`s, each with `can_report` |
| `async_report_absence(slots, reason, *, remarks)` | `POST /booking/parent/absent/multiple` | `reason` is an `AbsenceReason` (`illness`, `vacation`, `unknown`); returns `BookingResult` |
| `async_get_extra_day_slots(child_ids, start, end)` | `GET /booking/parent/extra/children/{ids}/planning/availableslots/{start}/{end}` | `list[ExtraDay]`; `ExtraDay.slots` are `ExtraDaySlot`s |
| `async_get_extra_day_costs(slots)` | `POST /booking/parent/calculate/costs` | Only calculates; one `ExtraDayCosts` per child and day |
| `async_get_extra_day_expiry_options(start)` | `GET /booking/parent/extra/expiryoptions/{start}` | Hold dates in epoch milliseconds, for an atomic request |
| `async_validate_extra_days(slots, ...)` | `POST /booking/parent/extra/validate` | Checks a request without making it; returns the problems in `BookingResult` |
| `async_request_extra_days(slots, *, remarks, atomic, on_hold_until)` | `POST /booking/parent/extra/process` | Billed on the invoice; no credit. `BookingResult.directly_approved` tells whether it is approved right away |
| `async_send_logbook_message(message, reply_to)` | `POST /logbook/logmessage` | Replies in a conversation; pass `LogbookDetails.summary` |
| `async_start_logbook_conversation(subject, message, children, *, included_parent_ids)` | `POST /logbook/logmessage` | `children` are `(child id, group id)` pairs |
| `async_get_parent_meetings()` | `GET /parentmeetings/cards` | `list[ParentMeeting]` |
| `async_get_parent_meeting(id)` | `GET /parentmeetings/{id}` | `ParentMeeting` with its appointments |
| `async_get_parent_meeting_slots(id)` | `GET /parentmeetings/{id}/relevantslots` | `list[MeetingTimeSlot]`: free ones have `schedule_slots` to book |
| `async_book_parent_meeting(schedule_slot_id, child_id)` | `PUT /parentmeetingscheduleslots/{id}/appointment` | Raises `OuderportaalApiError` for a slot that was taken |
| `async_cancel_parent_meeting(schedule_slot_id, child_id)` | `DELETE /parentmeetingscheduleslots/{id}/appointment?childId=` | `schedule_slot_id` is `MeetingAppointment.schedule_slot_id` |

```python
days = await client.async_get_absence_planning(
    [child.id for child in children], date(2026, 12, 21), date(2026, 12, 21)
)
slots = [slot for day in days for slot in day.slots if slot.can_report]
await client.async_report_absence(slots, AbsenceReason.ILLNESS, remarks="Koorts")
```

Not supported, because the captures and the app code do not show them:
activities (extras the organisation plans) and manual times in absences and
extra days, paying an extra day with credit, and attachments in messages.
`async_validate_extra_days` is the safe way to check against a live account that
the extra day payload is accepted.

## What is inferred

Checked against a signed-in account: the sign-in (`authToken`, `expiration`,
the `__Host-refresh_token` cookie); the parent, children, locations,
notifications, timeline, calendar, bookings and newsletter calls, with
`yyyyMMdd` dates; the logbook and its details, with the groups of the children
a reply needs and the attachments; `async_get_newsletter` with its full HTML;
`async_get_album`; a media download; and the planning to report absence and
to request extra days for. Not verified yet:

- Renewing the token with `PUT /auth-api/token` and the
  `secondFactorRequired` flag, taken from the login web app and prior art.
- The meaning of the timeline `offset` (card number) and the booking `index`
  (page number), the `video` media type, and whether opening a newsletter
  marks it as read.
- Extra day costs, expiry options and validation: the account had no bookable
  slots to try them with.
- The parent meeting calls and models: they come from the web app's adapters,
  and the checked account is not allowed to use them (403).
- Every write action (see above).

## License

GPL-3.0-or-later.
