"""Async clients of the portals: WeScore, KOVnet, ouderportaal, Social Schools, Spond.

Each client only needs aiohttp (Social Schools also BeautifulSoup) and does
not depend on Home Assistant. They share one shape:

- `XAuth(session, [school | tenant,] *, username=None, password=None,
  token=None)` signs in. `auth.token` is what to store to resume a session
  without the password, passed back as `token=`; a portal renews or replaces
  it, so store it again after requests. `await auth.async_login()` signs in
  explicitly; KOVnet takes `code=` for the code it e-mails.
- `XClient(auth)` makes the calls, named `async_get_*` for reads and
  `async_<verb>` for writes. A write is never retried after a network error.
- The models wrap the JSON of a portal in `raw_data`, trimmed to the fields
  they read (`model.ApiModel.from_api`).
- Every client raises the errors of `errors`.
"""
