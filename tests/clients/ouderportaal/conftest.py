"""Shared fixtures and mocks of the ouderportaal endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.ouderportaal import (
    OuderportaalAuth,
    OuderportaalClient,
)
from custom_components.ouderportalen.clients.ouderportaal.auth import REFRESH_COOKIE

TENANT = "example"
HOST = "example.ouderportaal.nl"
API = "/restservices-parent"
USERNAME = "parent@example.com"
PASSWORD = "test-password"  # noqa: S105
# Far in the future, in epoch milliseconds.
VALID_UNTIL = 4_102_444_800_000

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
type Calls = list[dict[str, Any]]


def envelope(payload: Any, result: bool = True) -> dict[str, Any]:
    """Return a `{result, payload, messages}` envelope."""
    return {"result": result, "payload": payload, "messages": None}


def error_body(code: str) -> dict[str, Any]:
    """Return an auth-api error response."""
    return {
        "result": False,
        "payload": None,
        "messages": [{"severity": "ERROR", "messageCode": code, "parameters": []}],
    }


def json_handler(payload: Any, status: int = 200) -> Handler:
    """Return a handler that responds with JSON."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.json_response(payload, status=status)

    return handler


def token_handler(
    token: str = "jwt-1",  # noqa: S107
    expiration: Any = VALID_UNTIL,
    refresh_cookie: str | None = "refresh-1",
) -> Handler:
    """Return a handler that issues a token and a refresh cookie."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        resp = web.json_response({"authToken": token, "expiration": expiration})
        if refresh_cookie is not None:
            resp.set_cookie(REFRESH_COOKIE, refresh_cookie, secure=True, httponly=True)
        return resp

    return handler


def recorder(calls: Calls, handler: Handler) -> Handler:
    """Return a handler that records each request before responding."""

    async def record(request: web.Request) -> web.StreamResponse:
        calls.append(
            {
                "headers": dict(request.headers),
                "query": dict(request.query),
                "cookies": dict(request.cookies),
                "body": await request.json() if request.can_read_body else None,
            }
        )
        return await handler(request)

    return record


def add_auth(
    aresponses: ResponsesMockServer, endpoint: str, handler: Handler, repeat: int = 1
) -> Calls:
    """Mock an auth-api endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(
        HOST, f"/auth-api/{endpoint}", "PUT", recorder(calls, handler), repeat=repeat
    )
    return calls


def add_api(
    aresponses: ResponsesMockServer,
    path: str,
    handler: Handler,
    repeat: int = 1,
    method: str = "GET",
) -> Calls:
    """Mock a parent API endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(
        HOST,
        f"{API}{path}",
        method,
        recorder(calls, handler),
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
def auth(session: ClientSession) -> OuderportaalAuth:
    """Return the authentication of a test account."""
    return OuderportaalAuth(session, TENANT, username=USERNAME, password=PASSWORD)


@pytest.fixture
def client(auth: OuderportaalAuth) -> OuderportaalClient:
    """Return a client of a test account."""
    return OuderportaalClient(auth)
