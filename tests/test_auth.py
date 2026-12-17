"""Tests for signing in, re-signing in and authenticated requests."""

from __future__ import annotations

import asyncio

from aiohttp import ClientSession, ClientTimeout, web
from aresponses import ResponsesMockServer
import pytest

from pykovnet import KOVnetAuth, KOVnetAuthError, KOVnetConnectionError

from .conftest import (
    APP_HOST,
    AUTH_HOST,
    CSRF_TOKEN,
    LOCATION_ID,
    PASSWORD,
    SIGNIN_PAGE,
    USERNAME,
    Handler,
    SignInFlow,
    add_app,
    check_users_result,
    json_handler,
    redirect_handler,
    text_handler,
)

CHILDREN_PATH = f"/parents/locations/{LOCATION_ID}/children"
LOCATIONS = [{"id": 3, "name": "Location A"}, {"id": "4", "name": "Location B"}]


async def test_sign_in_one_location(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """Signing in posts the form and finds the location in the redirect."""
    flow.add()
    calls = add_app(aresponses, CHILDREN_PATH, json_handler([]))

    assert await auth.request(CHILDREN_PATH) == []

    assert auth.location_id == LOCATION_ID
    assert auth.locations == [{"id": LOCATION_ID}]
    check = flow.check_calls[0]
    assert check["headers"]["X-CSRF-Token"] == CSRF_TOKEN
    assert check["form"] == {
        "session[email]": USERNAME,
        "session[password]": PASSWORD,
        "code": "",
    }
    assert flow.signin_calls[0]["form"] == {
        "utf8": "\u2713",
        "authenticity_token": CSRF_TOKEN,
        "session[email]": USERNAME,
        "session[password]": PASSWORD,
        "location_id": "",
        "code": "",
    }
    assert calls[0]["headers"]["Accept"] == "application/json"
    aresponses.assert_plan_strictly_followed()


async def test_sign_in_token_from_meta_tag(auth: KOVnetAuth, flow: SignInFlow) -> None:
    """The token of the meta tag is used when the form has none."""
    flow.add(page='<meta content="meta-token" name="csrf-token" />')

    await auth.async_login()

    assert flow.check_calls[0]["headers"]["X-CSRF-Token"] == "meta-token"
    form = flow.signin_calls[0]["form"]
    assert form["authenticity_token"] == "meta-token"  # noqa: S105


async def test_sign_in_location_not_found(auth: KOVnetAuth, flow: SignInFlow) -> None:
    """Without a location in the app, the location stays unknown."""
    flow.add(signin=redirect_handler(f"https://{APP_HOST}/home"))
    flow.add_home("/home")

    await auth.async_login()

    assert auth.location_id is None
    assert auth.locations == []


@pytest.mark.parametrize(
    ("location_id", "expected"), [(None, 3), (4, 4)], ids=["first", "chosen"]
)
async def test_sign_in_many_locations(
    session: ClientSession,
    flow: SignInFlow,
    location_id: int | None,
    expected: int,
) -> None:
    """An account with several locations signs in to the chosen one."""
    flow.add(check=check_users_result("many", locations=LOCATIONS))
    auth = KOVnetAuth(
        session, username=USERNAME, password=PASSWORD, location_id=location_id
    )

    await auth.async_login()

    assert auth.location_id == expected
    assert auth.locations == LOCATIONS
    assert flow.signin_calls[0]["form"]["location_id"] == str(expected)


@pytest.mark.parametrize(
    "check",
    [
        check_users_result("none"),
        check_users_result("2fa", attempt=0, out_of=3),
        check_users_result("2fa_blocked"),
        check_users_result("many", locations=[{"name": "No ID"}]),
        check_users_result("many", locations=LOCATIONS[:1]),
    ],
    ids=["wrong-credentials", "2fa", "2fa-blocked", "no-locations", "other-location"],
)
async def test_sign_in_rejected_by_check(
    session: ClientSession, flow: SignInFlow, check: Handler
) -> None:
    """Credentials or locations that cannot sign in raise an auth error."""
    flow.add(check=check, submit=False)
    auth = KOVnetAuth(session, username=USERNAME, password=PASSWORD, location_id=4)

    with pytest.raises(KOVnetAuthError):
        await auth.async_login()


@pytest.mark.parametrize(
    "check",
    [
        check_users_result("unknown"),
        text_handler("[]"),
        text_handler('{"result": 1}'),
        text_handler("<html></html>"),
    ],
    ids=["unknown-result", "list", "no-result", "not-json"],
)
async def test_sign_in_unexpected_check(
    auth: KOVnetAuth, flow: SignInFlow, check: Handler
) -> None:
    """An unexpected `check_users` response raises a connection error."""
    flow.add(check=check, submit=False)

    with pytest.raises(KOVnetConnectionError):
        await auth.async_login()


async def test_sign_in_rejected_by_form(auth: KOVnetAuth, flow: SignInFlow) -> None:
    """A form POST that stays on the sign-in service raises an auth error."""
    flow.add(signin=text_handler(SIGNIN_PAGE))

    with pytest.raises(KOVnetAuthError):
        await auth.async_login()


async def test_sign_in_without_token(auth: KOVnetAuth, flow: SignInFlow) -> None:
    """A sign-in page without a token raises a connection error."""
    flow.add(page="<html></html>", submit=False)

    with pytest.raises(KOVnetConnectionError, match="authenticity token"):
        await auth.async_login()


async def test_sign_in_page_error(
    auth: KOVnetAuth, aresponses: ResponsesMockServer
) -> None:
    """An error status of the sign-in service raises a connection error."""
    aresponses.add(AUTH_HOST, "/signin", "GET", text_handler("", status=500))

    with pytest.raises(KOVnetConnectionError, match="500"):
        await auth.async_login()


async def _slow(_request: web.Request) -> web.StreamResponse:
    await asyncio.sleep(1)
    return web.Response()


async def test_sign_in_timeout(
    auth: KOVnetAuth, aresponses: ResponsesMockServer
) -> None:
    """A timeout of the sign-in service raises a connection error."""
    aresponses.add(AUTH_HOST, "/signin", "GET", _slow)
    auth._timeout = ClientTimeout(total=0.01)

    with pytest.raises(KOVnetConnectionError):
        await auth.async_login()


async def test_request_timeout(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """A timeout of the app raises a connection error."""
    flow.add()
    await auth.async_login()
    add_app(aresponses, CHILDREN_PATH, _slow)
    auth._timeout = ClientTimeout(total=0.01)

    with pytest.raises(KOVnetConnectionError):
        await auth.request(CHILDREN_PATH)


async def test_concurrent_sign_in_once(auth: KOVnetAuth, flow: SignInFlow) -> None:
    """Concurrent requests share one sign-in."""
    flow.add()

    await asyncio.gather(auth.async_ensure_login(), auth.async_ensure_login())

    assert len(flow.signin_calls) == 1


async def test_expired_session_signs_in_again(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """A redirect to the sign-in page signs in again and retries."""
    flow.add()
    add_app(aresponses, CHILDREN_PATH, redirect_handler("/session/new"))
    flow.add()
    add_app(aresponses, CHILDREN_PATH, json_handler([{"id": 1}]))

    assert await auth.request(CHILDREN_PATH) == [{"id": 1}]

    assert len(flow.signin_calls) == 2
    aresponses.assert_plan_strictly_followed()


async def test_session_rejected_after_sign_in(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """A session that is rejected right after signing in raises an auth error."""
    flow.add()
    add_app(aresponses, CHILDREN_PATH, text_handler("", status=401))
    flow.add()
    add_app(aresponses, CHILDREN_PATH, redirect_handler("/session/new"))

    with pytest.raises(KOVnetAuthError, match="302"):
        await auth.request(CHILDREN_PATH)


@pytest.mark.parametrize(
    ("status", "error"),
    [(403, KOVnetAuthError), (500, KOVnetConnectionError)],
)
async def test_request_error_status(
    auth: KOVnetAuth,
    flow: SignInFlow,
    aresponses: ResponsesMockServer,
    status: int,
    error: type[Exception],
) -> None:
    """Error statuses of the app raise errors."""
    flow.add()
    add_app(aresponses, CHILDREN_PATH, text_handler("", status=status))

    with pytest.raises(error, match=str(status)):
        await auth.request(CHILDREN_PATH)


async def test_request_invalid_json(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """A response that is not JSON raises a connection error."""
    flow.add()
    add_app(aresponses, CHILDREN_PATH, text_handler("<html></html>"))

    with pytest.raises(KOVnetConnectionError, match="JSON"):
        await auth.request(CHILDREN_PATH)


async def test_request_html(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """HTML pages are requested as HTML."""
    flow.add()
    calls = add_app(aresponses, "/chats", text_handler("<p>chats</p>"))

    assert await auth.request_html("/chats") == "<p>chats</p>"
    assert calls[0]["headers"]["Accept"] == "text/html"
