"""Shared fixtures and mocks of the Social Schools endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from urllib.parse import quote, urlencode

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

LOGIN_HOST = "login.socialschools.eu"
API_HOST = "api.socialschools.eu"
APP_HOST = "app.socialschools.eu"
USER_PATH = "/api/v1/useraccounts/current"
POSTS_PATH = "/api/v1/communityposts"

USERNAME = "user"
PASSWORD = "test-password"  # noqa: S105
REFRESH_TOKEN = "refresh-1"  # noqa: S105
ROTATED_REFRESH_TOKEN = "refresh-2"  # noqa: S105

USER: dict[str, Any] = {
    "userProfileId": 42,
    "username": "user",
    "displayName": "Test User",
    "email": "user@example.com",
    "roles": [{"type": 3, "school": {"id": 7, "name": "Test School"}}],
}
POSTS: dict[str, Any] = {
    "totalCount": 1,
    "values": [
        {
            "id": 1,
            "title": "Hello",
            "created": "2026-12-01T08:00:00Z",
            "body": "Body",
            "communities": [{"id": 5, "name": "Group 1"}],
            "author": {"displayName": "Teacher"},
        }
    ],
}

LOGIN_PAGE = """
<html><head><title>Sign in</title></head><body>
<form method="post" action="/Account/Login?ReturnUrl={return_url}">
  <input type="hidden" name="__RequestVerificationToken" value="csrf-token">
  <input type="text" name="Input.Username">
  <input type="password" name="Input.Password">
  <button type="submit" name="Input.Button" value="login">Log in</button>
</form>
</body></html>
"""

type Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]
type Calls = list[dict[str, Any]]


def json_handler(payload: Any, status: int = 200) -> Handler:
    """Return a handler that responds with JSON."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.json_response(payload, status=status)

    return handler


def status_handler(status: int, text: str = "") -> Handler:
    """Return a handler that responds with a status and plain text."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(status=status, text=text)

    return handler


def html_handler(html: str) -> Handler:
    """Return a handler that responds with an HTML page."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(text=html, content_type="text/html")

    return handler


def redirect_handler(location: str) -> Handler:
    """Return a handler that redirects."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(status=302, headers={"Location": location})

    return handler


def recorder(calls: Calls, handler: Handler) -> Handler:
    """Return a handler that records each request before responding."""

    async def record(request: web.Request) -> web.StreamResponse:
        is_json = request.content_type == "application/json"
        calls.append(
            {
                "headers": dict(request.headers),
                "query": dict(request.query),
                "json": await request.json() if is_json else None,
                "form": dict(await request.post()),
            }
        )
        return await handler(request)

    return record


def token_payload(refresh_token: str | None = ROTATED_REFRESH_TOKEN) -> Any:
    """Return a token endpoint response."""
    payload: dict[str, Any] = {"access_token": "access-1", "expires_in": 3600}
    if refresh_token is not None:
        payload["refresh_token"] = refresh_token
    return payload


def add_token(
    aresponses: ResponsesMockServer, handler: Handler, repeat: int = 1
) -> Calls:
    """Mock the token endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(
        LOGIN_HOST, "/connect/token", "POST", recorder(calls, handler), repeat=repeat
    )
    return calls


def add_api(
    aresponses: ResponsesMockServer,
    path: str,
    handler: Handler,
    repeat: int = 1,
    method: str = "GET",
) -> Calls:
    """Mock an API endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(API_HOST, path, method, recorder(calls, handler), repeat=repeat)
    return calls


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an aiohttp session."""
    async with ClientSession() as client_session:
        yield client_session


class LoginFlow:
    """Mocked OAuth sign-in pages that record the requests of the client."""

    def __init__(self, aresponses: ResponsesMockServer) -> None:
        """Register the authorize endpoint."""
        self.aresponses = aresponses
        self.authorize_calls: Calls = []
        self.login_calls: Calls = []
        self.return_url = ""
        aresponses.add(
            LOGIN_HOST,
            "/connect/authorize",
            "GET",
            recorder(self.authorize_calls, self._authorize),
        )

    @property
    def state(self) -> str:
        """Return the state the client sent to the authorize endpoint."""
        return str(self.authorize_calls[0]["query"]["state"])

    def code_redirect(self, state: str | None = None) -> web.Response:
        """Return a redirect to the app callback with a code."""
        query = urlencode({"code": "auth-code", "state": state or self.state})
        location = f"https://{APP_HOST}/callback.html?{query}"
        return web.Response(status=302, headers={"Location": location})

    def add_login_page(self, html: str = LOGIN_PAGE) -> None:
        """Register the login page the authorize endpoint redirects to."""

        async def login_page(_request: web.Request) -> web.StreamResponse:
            body = html.format(return_url=quote(self.return_url, safe=""))
            return web.Response(text=body, content_type="text/html")

        self.aresponses.add(LOGIN_HOST, "/Account/Login", "GET", login_page)

    def add_submit(self, handler: Handler) -> None:
        """Register the login form POST handler."""
        self.aresponses.add(
            LOGIN_HOST, "/Account/Login", "POST", recorder(self.login_calls, handler)
        )

    def add_callback(self, handler: Handler) -> None:
        """Register the authorize callback that follows the login POST."""
        self.aresponses.add(LOGIN_HOST, "/connect/authorize/callback", "GET", handler)

    def add_app_callback(self) -> None:
        """Register the app page the code is delivered to."""
        self.aresponses.add(APP_HOST, "/callback.html", "GET", html_handler(""))

    def add_code_after_submit(self) -> None:
        """Register a login page whose POST redirects with a code."""

        async def submit(_request: web.Request) -> web.StreamResponse:
            return self.code_redirect()

        self.add_login_page()
        self.add_submit(submit)
        self.add_app_callback()

    async def _authorize(self, request: web.Request) -> web.StreamResponse:
        self.return_url = "/connect/authorize/callback?" + urlencode(request.query)
        location = f"https://{LOGIN_HOST}/Account/Login?ReturnUrl=" + quote(
            self.return_url, safe=""
        )
        return web.Response(status=302, headers={"Location": location})
