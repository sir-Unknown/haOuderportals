# pyKOVnet

Async Python client for the unofficial API of the [KOVnet](https://app.kovnet.nl)
parent app. Read-only.

## Usage

```python
import asyncio

from aiohttp import ClientSession

from pykovnet import KOVnetAuth, KOVnetClient


async def main() -> None:
    async with ClientSession() as session:
        auth = KOVnetAuth(session, username="parent@example.com", password="...")
        client = KOVnetClient(auth)
        for child in await client.async_get_children():
            print(child.name, child.date_of_birth)
            for report in await client.async_get_daily_reports(child.id):
                print(report.date, report.raw_data)
        for chat in await client.async_get_chats():
            print(chat.group, chat.child, chat.unread_count)


asyncio.run(main())
```

Every model keeps the original data in `raw_data`; its properties read as
`None` when a field is missing or has an unexpected type.

## Authentication

KOVnet uses a cookie session. `KOVnetAuth` signs in on the first request with
the flow of `https://auth.kovnet.nl/signin` (sign-in page, `check_users`, form
POST) and signs in again when the app redirects a request to its sign-in page.
Use a `ClientSession` whose cookie jar is not shared with unrelated code.

- Accounts with several locations sign in to `location_id` if given, otherwise
  to the first location. `auth.locations` lists them after sign-in.
- For accounts with one location, the location ID is taken from the page the
  sign-in lands on. If it is not found, pass `location_id` to the calls.
- Two-factor authentication is not supported and raises `KOVnetAuthError`.

Errors: `KOVnetError` (base), `KOVnetAuthError` (rejected credentials or
session), `KOVnetConnectionError` (network errors, unexpected responses).

## Calls

| Method | Endpoint | Returns | Status |
| --- | --- | --- | --- |
| `async_get_locations()` | `POST auth.kovnet.nl/check_users` | `list[Location]` | verified (sign-in page) |
| `async_get_children(location_id=None)` | `GET /parents/locations/{id}/children` | `list[Child]` | prior art |
| `async_get_contracts(location_id=None)` | `GET /parents/locations/{id}/contracts.json` | `list[Contract]` | prior art |
| `async_get_contract_roster(roster_id)` | `GET /parents/contract_rostars/{id}` | `ContractRoster` | inferred |
| `async_get_daily_reports(child_id, location_id=None)` | `GET /parents/locations/{id}/children/{child_id}/daily_reports` | `list[DailyReport]` | inferred |
| `async_get_chats()` | `GET /chats` (HTML) | `list[Chat]` | prior art |

"Prior art" means the response format follows existing open-source KOVnet
clients; "inferred" means the endpoint was seen in the app, but its JSON
response format and field names (`id`, `contract_id`, `start_date`,
`end_date`, `date`) are guesses: use `raw_data` for everything else. The
contracts endpoint may not include contract IDs.

## License

GPL-3.0-or-later
