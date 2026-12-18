"""Shared fixtures and mocks of the KOVnet app API."""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Awaitable, Callable
import json
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.kovnet import KOVnetAuth

API_HOST = "app.kovnet.nl"
API_PREFIX = "/api/v2/"

EMAIL = "parent@example.com"
PASSWORD = "test-password"  # noqa: S105
USER_ID = 501
EXPIRES = 1_900_000_000  # 2030-03-17


def make_token(name: str, exp: int = EXPIRES) -> str:
    """Return a token shaped like the JWTs of KOVnet."""

    def part(data: dict[str, Any]) -> str:
        raw = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
        return raw.rstrip("=")

    return f"{part({'alg': 'HS256'})}.{part({'sub': name, 'exp': exp})}.signature"


TOKEN = make_token("first")
NEW_TOKEN = make_token("second")

LOCATION = {
    "id": 31,
    "name": "Kinderopvang De Test",
    "logo": "https://example.com/logo.png",
}


def account(
    user_id: int = USER_ID, token: str | None = TOKEN, *, parent: bool = True
) -> dict[str, Any]:
    """Return a user of the login answer."""
    data: dict[str, Any] = {
        "user_id": user_id,
        "locations": [LOCATION],
        "organization": {"id": 4, "name": "Opvang Test", "logo": None},
        "admin_as_user": False,
        "test_user": False,
        "parent_user": parent,
    }
    if token is not None:
        data["token"] = token
    return data


def ok(body: Any) -> dict[str, Any]:
    """Return a successful answer."""
    return {"success": True, "code": None, "title": None, "body": body}


def failed(code: int, title: str = "Error") -> dict[str, Any]:
    """Return a refused answer, sent by KOVnet with HTTP 200."""
    return {"success": False, "code": code, "title": title, "body": None}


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
        return web.Response(status=status, text=text)

    return handler


def recorder(calls: Calls, handler: Handler) -> Handler:
    """Return a handler that records each request before responding."""

    async def record(request: web.Request) -> web.StreamResponse:
        calls.append(
            {
                "authorization": request.headers.get("Authorization"),
                "query": dict(request.query),
                "json": await request.json() if request.body_exists else None,
            }
        )
        return await handler(request)

    return record


def add_api(
    aresponses: ResponsesMockServer,
    path: str,
    handler: Handler,
    *,
    method: str = "GET",
    repeat: int = 1,
) -> Calls:
    """Mock an API endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(
        API_HOST,
        API_PREFIX + path,
        method,
        recorder(calls, handler),
        repeat=repeat,
        match_querystring=False,
    )
    return calls


def add_login(
    aresponses: ResponsesMockServer, answer: Any = None, status: int = 200
) -> Calls:
    """Mock the login endpoint; by default it returns one parent account."""
    return add_api(
        aresponses,
        "auth/get_tokens/",
        json_handler(answer or ok({"users": [account()]}), status),
        method="POST",
    )


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an aiohttp session."""
    async with ClientSession() as client_session:
        yield client_session


@pytest.fixture
def auth(session: ClientSession) -> KOVnetAuth:
    """Return an authentication with credentials and no token yet."""
    return KOVnetAuth(session, username=EMAIL, password=PASSWORD)


@pytest.fixture
def token_auth(session: ClientSession) -> KOVnetAuth:
    """Return an authentication with a stored token only."""
    return KOVnetAuth(session, token=TOKEN)
