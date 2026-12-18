"""Shared fixtures and mocks of the Spond API."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.spond import (
    SpondAuth,
    SpondClient,
)

API_HOST = "api.spond.com"
API_PREFIX = "/core/v1/"

EMAIL = "parent@example.com"
PASSWORD = "test-password"  # noqa: S105
TOKEN = "token-1"  # noqa: S105
NEW_TOKEN = "token-2"  # noqa: S105
REFRESH = "refresh-1"

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
type Calls = list[dict[str, Any]]


def json_handler(payload: Any, status: int = 200) -> Handler:
    """Return a handler that responds with JSON."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.json_response(payload, status=status)

    return handler


def text_handler(text: str, status: int = 200) -> Handler:
    """Return a handler that responds with plain text."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(text=text, status=status)

    return handler


def login_handler(
    token: Any = TOKEN, status: int = 200, refresh: Any = REFRESH
) -> Handler:
    """Return a handler for the sign-in, shaped like the captured answer."""
    payload = {
        "accessToken": token,
        "passwordToken": {"token": "pw", "expiration": "2027-01-01T00:00:00Z"},
    }
    if refresh is not None:
        payload["refreshToken"] = {
            "token": refresh,
            "expiration": "2027-01-01T00:00:00Z",
        }
    return json_handler(payload, status)


def add_refresh(
    aresponses: ResponsesMockServer, token: Any = TOKEN, refresh: Any = REFRESH
) -> Calls:
    """Mock renewing the access token with the refresh token."""
    return add(
        aresponses,
        "auth2/login/refresh",
        login_handler(token, refresh=refresh),
        method="POST",
    )


def add(
    aresponses: ResponsesMockServer,
    path: str,
    handler: Handler,
    *,
    method: str = "GET",
    repeat: int = 1,
) -> Calls:
    """Mock an endpoint and return its recorded calls."""
    calls: Calls = []

    async def record(request: web.Request) -> web.StreamResponse:
        calls.append(
            {
                "headers": dict(request.headers),
                "query": dict(request.query),
                "json": await request.json() if request.can_read_body else None,
            }
        )
        return await handler(request)

    aresponses.add(
        API_HOST,
        API_PREFIX + path,
        method,
        record,
        repeat=repeat,
        match_querystring=False,
    )
    return calls


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an aiohttp session."""
    async with ClientSession() as client_session:
        yield client_session


@pytest.fixture
async def auth(aresponses: ResponsesMockServer, session: ClientSession) -> SpondAuth:
    """Return the authentication of a test account, resumed with its token."""
    add_refresh(aresponses)
    auth = SpondAuth(session, username=EMAIL, password=PASSWORD, token=REFRESH)
    await auth.async_login()
    return auth


@pytest.fixture
def client(auth: SpondAuth) -> SpondClient:
    """Return a client of a test account."""
    return SpondClient(auth)
