# pyKOVnet

Async Python client for the unofficial JSON API of the KOVnet Ouderapp
(`https://app.kovnet.nl/api/v2/`), the parent app of the
[KOVnet](https://kovnet.nl) childcare software. Read-only.

## Usage

```python
import asyncio

from aiohttp import ClientSession

from pykovnet import KOVnetAuth, KOVnetClient, KOVnetTwoFactorRequiredError


async def main() -> None:
    async with ClientSession() as session:
        auth = KOVnetAuth(session, email="parent@example.com", password="...")
        try:
            await auth.async_login()
        except KOVnetTwoFactorRequiredError:
            await auth.async_login(input("Code from the e-mail: "))

        client = KOVnetClient(auth)
        profile = await client.async_get_profile()
        for contract in profile.contracts:
            schedule = await client.async_get_schedule(contract.id, 2026, 12)
            for day in schedule.workdays:
                for block in day.occupations:
                    print(day.date, block.start_time, block.end_time, block.cancelled)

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
- With `email` and `password`, a missing or rejected token is replaced by
  signing in again. Without them, a rejected token raises `KOVnetAuthError`.
- Accounts with two-factor sign-in get a code by e-mail:
  `KOVnetTwoFactorRequiredError` asks for `async_login(code)`. Signing in
  again for a rejected token raises it too, so store the token.
- One e-mail address can have accounts at several organizations
  (`auth.accounts`). Pass `user_id=` to pick one; by default the first parent
  account is used.

Errors: `KOVnetError` (base), `KOVnetAuthError` (wrong credentials or a
rejected token), `KOVnetTwoFactorRequiredError` (a code was e-mailed),
`KOVnetConnectionError` (network errors, unexpected responses) and
`KOVnetApiError` (other refusals, with the KOVnet `code` and `title`).

## Data models

The models wrap the JSON of the API in `raw_data`, and their properties use
the field names of the API in snake case. `raw_data` keeps only the fields the
model exposes: the rest of an answer is dropped when it is read, like the
doctors, dentists and school classes of a location, its settings and tokens,
and the PDF links of contracts. A missing or mistyped field reads as `None`,
or as an empty list. Dates and timestamps are the strings sent by the API.

`Occupation.start_time` and `end_time` are `datetime.time`s; KOVnet's 24:00
(end of day) reads as `time.max`. `Occupation.authorized` is `False` while a
requested block waits for approval.

## API calls

| Method | Endpoint | Returns |
| --- | --- | --- |
| `async_get_profile()` | `user/profile/` | `Profile`: `user`, `children`, `locations` (with `groups`), `contracts` |
| `async_get_schedule(contract_id, year, month)` | `contracts/{id}/schedule` | `Schedule`: `workdays` with `occupations`, `closings`, `closed_weeks`, `timeblocks` |
| `async_get_messages()` | `messages/` | `list[Message]`, the message list of the app |
| `async_get_chats()` | `chats/` | `list[Chat]`, with the `last_message` and unread count per group |
| `async_get_newsletters()` | `newsletters/` | `list[Newsletter]` |

The fields were checked against the answers of a live account. The meaning of
`Message.type` values and of the `Schedule.timeblocks` keys is not documented
by KOVnet.

The API also has a `children/` endpoint with the full child record (citizen
service number, medical notes, insurance, bank details of the parents). This
library does not call it.

## License

GPL-3.0-or-later
