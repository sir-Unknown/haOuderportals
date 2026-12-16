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

        # Store this and pass it as `refresh_token=` next time.
        print(auth.refresh_token)


asyncio.run(main())
```

### Authentication

`SocialSchoolsAuth` signs in, refreshes the access token when needed, and makes the authenticated requests (`auth.request(method, path)` returns the decoded JSON).

- Pass `refresh_token=` instead of, or together with, `username` and `password` to resume a session. When the refresh token is rejected and credentials are known, it signs in again.
- `auth.refresh_token` can change after any request. Store it.
- The sign-in uses cookies. Give it a session whose cookie jar is not shared with unrelated code. In Home Assistant, use `async_create_clientsession(hass)`, not the shared session.
- Every request times out after 30 seconds.

### Data models

`User`, `Role`, `School`, `CommunityPosts`, `CommunityPost`, `Community` and `Author` wrap the JSON of the API in `raw_data`. Their properties use the field names of the API in snake case (`displayName` → `display_name`). A missing or mistyped field reads as `None`, or as an empty list.

### Errors

| Exception | Meaning | What to do |
| --- | --- | --- |
| `SocialSchoolsAuthError` | Credentials or refresh token rejected, or the sign-in failed | Ask for the credentials again |
| `SocialSchoolsConnectionError` | Network error, timeout, server error or unexpected response | Retry later |

Both derive from `SocialSchoolsError`.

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
