"""Shared fixtures and mocks of the KOVnet endpoints."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
import json
from typing import Any

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from pykovnet import KOVnetAuth

AUTH_HOST = "auth.kovnet.nl"
APP_HOST = "app.kovnet.nl"

USERNAME = "parent@example.com"
PASSWORD = "test-password"  # noqa: S105
CSRF_TOKEN = "csrf-token-1"  # noqa: S105
LOCATION_ID = 7

SIGNIN_PAGE = """
<html><head>
<meta content="authenticity_token" name="csrf-param" />
<meta content="csrf-token-1" name="csrf-token" />
</head><body>
<form accept-charset="UTF-8" action="/signin" id="login_form" method="post">
  <input name="utf8" type="hidden" value="&#x2713;" />
  <input name="authenticity_token" type="hidden" value="csrf-token-1" />
  <input id="session_email" name="session[email]" type="hidden">
  <input id="session_password" name="session[password]" type="hidden">
  <input id="location_id" name="location_id" type="hidden">
  <input id="form-code" name="code" type="hidden">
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


def text_handler(text: str, status: int = 200) -> Handler:
    """Return a handler that responds with HTML content."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(status=status, text=text, content_type="text/html")

    return handler


def redirect_handler(location: str) -> Handler:
    """Return a handler that redirects."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(status=302, headers={"Location": location})

    return handler


def recorder(calls: Calls, handler: Handler) -> Handler:
    """Return a handler that records each request before responding."""

    async def record(request: web.Request) -> web.StreamResponse:
        calls.append(
            {
                "headers": dict(request.headers),
                "query": dict(request.query),
                "form": dict(await request.post()),
            }
        )
        return await handler(request)

    return record


def check_users_result(result: str, **extra: Any) -> Handler:
    """Return a `check_users` response, which KOVnet sends as HTML."""
    return text_handler(json.dumps({"result": result, **extra}))


class SignInFlow:
    """Mocked sign-in endpoints that record the requests of the client."""

    def __init__(self, aresponses: ResponsesMockServer) -> None:
        """Store the mock server."""
        self.aresponses = aresponses
        self.check_calls: Calls = []
        self.signin_calls: Calls = []

    def add(
        self,
        check: Handler | None = None,
        signin: Handler | None = None,
        page: str = SIGNIN_PAGE,
        *,
        submit: bool = True,
    ) -> None:
        """Register one sign-in: the page, `check_users` and the form POST.

        Without `signin`, the form POST redirects to the home page of the app.
        """
        self.aresponses.add(AUTH_HOST, "/signin", "GET", text_handler(page))
        self.aresponses.add(
            AUTH_HOST,
            "/check_users",
            "POST",
            recorder(self.check_calls, check or check_users_result("one")),
        )
        if not submit:
            return
        self.aresponses.add(
            AUTH_HOST,
            "/signin",
            "POST",
            recorder(
                self.signin_calls,
                signin
                or redirect_handler(f"https://{APP_HOST}/parents/locations/7/home"),
            ),
        )
        if signin is None:
            self.add_home()

    def add_home(self, path: str = "/parents/locations/7/home") -> None:
        """Register the app page the sign-in redirects to."""
        self.aresponses.add(APP_HOST, path, "GET", text_handler("<html></html>"))


def add_app(
    aresponses: ResponsesMockServer, path: str, handler: Handler, repeat: int = 1
) -> Calls:
    """Mock an app endpoint and return its recorded calls."""
    calls: Calls = []
    aresponses.add(APP_HOST, path, "GET", recorder(calls, handler), repeat=repeat)
    return calls


@pytest.fixture
async def session() -> AsyncIterator[ClientSession]:
    """Return an aiohttp session."""
    async with ClientSession() as client_session:
        yield client_session


@pytest.fixture
def auth(session: ClientSession) -> KOVnetAuth:
    """Return an authentication for an account with one location."""
    return KOVnetAuth(session, username=USERNAME, password=PASSWORD)


@pytest.fixture
def flow(aresponses: ResponsesMockServer) -> SignInFlow:
    """Return the mocked sign-in endpoints."""
    return SignInFlow(aresponses)
