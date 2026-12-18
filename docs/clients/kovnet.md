# pyKOVnet

Async Python client for the unofficial JSON API of the KOVnet Ouderapp
(`https://app.kovnet.nl/api/v2/`), the parent app of the
[KOVnet](https://kovnet.nl) childcare software. Read-only.

## Usage

```python
import asyncio

from aiohttp import ClientSession

from pykovnet import KOVnetAuth, KOVnetClient, PortalVerificationRequiredError


async def main() -> None:
    async with ClientSession() as session:
        auth = KOVnetAuth(session, username="parent@example.com", password="...")
        try:
            await auth.async_login()
        except PortalVerificationRequiredError:
            await auth.async_login(input("Code from the e-mail: "))

        client = KOVnetClient(auth)
        profile = await client.async_get_profile()
        for child in profile.children:
            for contract_id in child.contract_ids:
                schedule = await client.async_get_schedule(contract_id, 2026, 12)
                for day in schedule.workdays:
                    for block in day.occupations:
                        print(
                            child.firstname, day.date, block.start_time, block.cancelled
                        )

        for chat in await client.async_get_chats():
            print(chat.group_name, chat.new_messages)

        # Store this and pass it as `token=` next time.
        print(auth.token, auth.token_expires_at)


asyncio.run(main())
```

## Authentication

`KOVnetAuth` signs in with `POST auth/get_tokens/` and sends the token as a
bearer token.

- The token is valid for about a year (`auth.token_expires_at`). Store
  `auth.token` and pass it as `token=` next time.
- With `username` (the e-mail address) and `password`, a missing or rejected token is replaced by
  signing in again. Without them, a rejected token raises `PortalAuthError`.
- Accounts with two-factor sign-in get a code by e-mail:
  `PortalVerificationRequiredError` asks for `async_login(code)`. Signing in
  again for a rejected token raises it too, so store the token.
- One e-mail address can have accounts at several organizations
  (`auth.accounts`). Pass `user_id=` to pick one; by default the first parent
  account is used.

Errors: `PortalError` (base), `PortalAuthError` (wrong credentials or a
rejected token), `PortalVerificationRequiredError` (a code was e-mailed),
`PortalConnectionError` (network errors, unexpected responses) and
`PortalApiError` (other refusals; `codes` holds the KOVnet code). The errors
are shared by all clients, in `clients/errors.py`.

## Data models

The models wrap the JSON of the API in `raw_data`, and their properties use
the field names of the API in snake case. `raw_data` keeps only the fields the
model exposes; the rest of an answer is dropped when it is read. A missing or
mistyped field reads as `None`, or as an empty list. Moments are time-zone
aware `datetime`s, days `date`s and times of day `time`s (see
`clients/times.py`); the strings the API sent stay in `raw_data`. A closing
that ends at `24:00` ends at `time.max`.

The profile is limited to what the schedule and chats need:

- No `user`: the user ID is `auth.user_id`; no name or e-mail address.
- `children`: `id`, `location_id`, `firstname`, `normal_name` and
  `contracts`, the child's contracts that are not archived, with only `id`,
  `location_id` and `parents_id` (`contract_ids` lists their IDs). No date of
  birth, gender or photo.
- `locations`: `id`, `name` and `groups` (`id`, `name`).

Contracts themselves (number, dates, state, signing date) are not kept: only
the IDs that reading the schedule and signing off need. The schedule keeps the
planned blocks, the closing days and `absent_request_allowed`, not the other
settings for requests (time blocks, hours buckets, flexible contract).

`Occupation.start_time` and `end_time` are `datetime.time`s; KOVnet's 24:00
(end of day) reads as `time.max`. `Occupation.authorized` is `False` while a
requested block waits for approval.

## API calls

| Method | Endpoint | Returns |
| --- | --- | --- |
| `async_get_profile()` | `user/profile/` | `Profile`: `children` (with their `contracts`), `locations` (with `groups`) |
| `async_get_schedule(contract_id, year, month)` | `contracts/{id}/schedule` | `Schedule`: `workdays` with `occupations`, `closings` (per group of the location), `absent_request_allowed` |
| `async_report_absence(contract, day, occupation, reason=None)` | `POST contracts/{id}/schedule` | signs a child off for one block of care, like "Afmelden" in the app; `reason` is free text |
| `async_get_messages()` | `messages/` | `list[Message]`, the message list of the app |
| `async_get_chats()` | `chats/` | `list[Chat]`, with the `last_message` and unread count per group |
| `async_get_chat_messages(group_id, contract_id)` | `chats/messages?group_id=&contract_id=` | `list[ChatMessage]` of a chat; may mark them as read |
| `async_get_newsletters()` | `newsletters/` | `list[Newsletter]` |
| `async_download_media(url)` | `GET <url>` | `bytes` of a file, like `Newsletter.attachment_url`; a URL of the KOVnet app gets the token (inferred: that it needs it) |
| `async_open_media(url)` | `GET <url>` | async context manager with a `MediaStream` (`clients/media.py`), for large files |

The fields were checked against the answers of a live account, except those of
`async_get_chat_messages`: the checked chat had no messages, so the message
shape is taken from `Chat.last_message`, and whether the list covers only
today is not known yet. The meaning of
the `Message.type` values is not documented by KOVnet.

`async_report_absence` follows the KOVnet Ouderapp 2.7.7 (Android): it sends
the block as an occupation of choice `free`, with the day, the times of the
block, the group, location, contract and parent account, as text where the
app sends text. It is not yet confirmed with a live account. A network error
is not retried, as the request may have been carried out. The same request
with choice `new`, `change` or `switch` asks for extra care, other times or
another day in the app; this library does not send those.

The API also has a `children/` endpoint with the full child record (citizen
service number, medical notes, insurance, bank details of the parents). This
library does not call it.

## License

GPL-3.0-or-later
