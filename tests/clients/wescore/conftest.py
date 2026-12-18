"""Shared fixtures and mocks of the WeScore GraphQL endpoint."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

SCHOOL = "testschool"
API_HOST = f"{SCHOOL}.we-score-api.nl"
TOKEN_HEADER = "X-We-Score-Access-Token"  # noqa: S105

EMAIL = "ouder@example.com"
PASSWORD = "test-password"  # noqa: S105
TOKEN = "token-1"  # noqa: S105
NEW_TOKEN = "token-2"  # noqa: S105

USER: dict[str, Any] = {
    "id": "11",
    "name": "Ouder Een",
    "email": EMAIL,
    "permissions": ["access-guardian", "access-customer"],
    "language": "nl",
}

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
type Calls = list[dict[str, Any]]


def json_handler(
    payload: Any, status: int = 200, headers: dict[str, str] | None = None
) -> Handler:
    """Return a handler that responds with JSON."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.json_response(payload, status=status, headers=headers)

    return handler


def data(payload: dict[str, Any], headers: dict[str, str] | None = None) -> Handler:
    """Return a handler that responds with GraphQL data."""
    return json_handler({"data": payload}, headers=headers)


def error(category: str | None, message: str = "Refused") -> Handler:
    """Return a handler that responds with a GraphQL error."""
    entry: dict[str, Any] = {"message": message}
    if category is not None:
        entry["extensions"] = {"category": category}
    return json_handler({"errors": [entry], "data": None})


def login_ok(token: str | None = TOKEN, header: str | None = None) -> Handler:
    """Return a handler for a successful sign-in."""
    login = {"access_token": token, "next_step": None, "user": USER}
    return data(
        {"loginUser": login}, headers={TOKEN_HEADER: header} if header else None
    )


class GraphQL:
    """Mocked GraphQL endpoint that answers requests in the order added."""

    def __init__(self, aresponses: ResponsesMockServer) -> None:
        """Initialize the mock."""
        self.aresponses = aresponses
        self.calls: Calls = []

    def add(self, handler: Handler, repeat: int = 1) -> None:
        """Answer the next request(s) with a handler."""

        async def record(request: web.Request) -> web.StreamResponse:
            body = await request.json()
            self.calls.append(
                {
                    "token": request.headers.get(TOKEN_HEADER),
                    "query": body["query"],
                    "variables": body["variables"],
                }
            )
            return await handler(request)

        self.aresponses.add(API_HOST, "/graphql", "POST", record, repeat=repeat)

    def operations(self) -> list[str]:
        """Return the operation names of the requests, in order."""
        return [
            call["query"].split("(")[0].split("{")[0].split()[1] for call in self.calls
        ]


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an aiohttp session."""
    async with ClientSession() as client_session:
        yield client_session


@pytest.fixture
def graphql(aresponses: ResponsesMockServer) -> GraphQL:
    """Return the mocked GraphQL endpoint."""
    return GraphQL(aresponses)
