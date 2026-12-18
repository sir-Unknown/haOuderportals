"""Tests of the sign-in and the authenticated requests."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from aiohttp import ClientSession, ClientTimeout, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from custom_components.ouderportalen.clients.kovnet import (
    KOVnetAuth,
    token_expiry,
)

from .conftest import (
    EMAIL,
    EXPIRES,
    NEW_TOKEN,
    PASSWORD,
    TOKEN,
    USER_ID,
    account,
    add_api,
    add_login,
    failed,
    json_handler,
    ok,
    text_handler,
)


async def test_login(aresponses: ResponsesMockServer, auth: KOVnetAuth) -> None:
    calls = add_login(aresponses)

    await auth.async_login()

    assert calls[0]["json"] == {"email": EMAIL, "password": PASSWORD}
    assert auth.token == TOKEN
    assert auth.user_id == USER_ID
    [first] = auth.accounts
    assert (first.user_id, first.parent_user) == (USER_ID, True)
    assert first.organization is not None
    assert first.organization.name == "Opvang Test"
    assert [location.name for location in first.locations] == ["Kinderopvang De Test"]
    assert "token" not in first.raw_data
    assert auth.token_expires_at == datetime.fromtimestamp(EXPIRES, UTC)


async def test_login_picks_parent_account(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    users = [
        account(1, "staff-token", parent=False),
        account(2, None),
        account(3, NEW_TOKEN),
        account(4, TOKEN),
    ]
    add_login(aresponses, ok({"users": users}))
    add_login(aresponses, ok({"users": users}))

    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD)
    await auth.async_login()
    assert (auth.user_id, auth.token) == (3, NEW_TOKEN)
    assert len(auth.accounts) == 4

    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD, user_id=4)
    await auth.async_login()
    assert (auth.user_id, auth.token) == (4, TOKEN)


async def test_select_account(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """Another parent account of the sign-in is chosen without signing in."""
    users = [account(1, "staff-token", parent=False), account(3), account(4, "t4")]
    add_login(aresponses, ok({"users": users}))
    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD)
    await auth.async_login()

    auth.select(4)

    assert (auth.user_id, auth.token) == (4, "t4")
    for user_id in (1, 99):
        with pytest.raises(ValueError, match="No parent account"):
            auth.select(user_id)
    assert (auth.user_id, auth.token) == (4, "t4")


@pytest.mark.parametrize(
    ("user_id", "users", "message"),
    [
        (None, [account(parent=False)], "No parent account found"),
        (None, [], "No parent account found"),
        (9, [account()], "No parent account with user ID 9"),
    ],
)
async def test_login_without_parent_account(
    aresponses: ResponsesMockServer,
    session: ClientSession,
    user_id: int | None,
    users: list[dict[str, object]],
    message: str,
) -> None:
    add_login(aresponses, ok({"users": users}))
    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD, user_id=user_id)

    with pytest.raises(PortalAuthError, match=message):
        await auth.async_login()


async def test_login_without_users(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses, ok(None))

    with pytest.raises(PortalAuthError, match="No parent account"):
        await auth.async_login()


async def test_login_with_verification_code(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses, failed(15, "Code sent"))
    calls = add_login(aresponses)

    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()
    await auth.async_login("123456")

    assert calls[0]["json"] == {"email": EMAIL, "password": PASSWORD, "code": "123456"}
    assert auth.token == TOKEN


async def test_login_with_rejected_code(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses, failed(15, "Code sent"))

    with pytest.raises(PortalAuthError, match="code 15") as err:
        await auth.async_login("000000")
    assert not isinstance(err.value, PortalVerificationRequiredError)


async def test_login_with_wrong_password(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses, failed(13, "Wrong email or password."))

    with pytest.raises(PortalAuthError, match="Wrong e-mail or password"):
        await auth.async_login()


async def test_login_without_credentials(token_auth: KOVnetAuth) -> None:
    with pytest.raises(PortalAuthError, match="No credentials"):
        await token_auth.async_login()


async def test_login_server_error(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses, ok(None), status=500)

    with pytest.raises(PortalConnectionError, match="500 while signing in"):
        await auth.async_login()


@pytest.mark.parametrize("body", ["not json", "[1, 2]"])
async def test_login_invalid_answer(
    aresponses: ResponsesMockServer, auth: KOVnetAuth, body: str
) -> None:
    add_api(aresponses, "auth/get_tokens/", text_handler(body), method="POST")

    with pytest.raises(PortalConnectionError):
        await auth.async_login()


async def slow(_request: web.Request) -> web.StreamResponse:
    await asyncio.sleep(1)
    return web.json_response(ok(None))


async def test_login_timeout(aresponses: ResponsesMockServer, auth: KOVnetAuth) -> None:
    add_api(aresponses, "auth/get_tokens/", slow, method="POST")
    auth._timeout = ClientTimeout(total=0.01)

    with pytest.raises(PortalConnectionError, match="Error communicating"):
        await auth.async_login()


async def test_request_signs_in_first(
    aresponses: ResponsesMockServer, auth: KOVnetAuth
) -> None:
    add_login(aresponses)
    calls = add_api(aresponses, "user/profile/", json_handler(ok({"user": {}})))

    assert await auth.request("user/profile/", params={"a": "1"}) == {"user": {}}
    assert calls[0]["authorization"] == f"Bearer {TOKEN}"
    assert calls[0]["query"] == {"a": "1"}


async def test_request_with_stored_token(
    aresponses: ResponsesMockServer, token_auth: KOVnetAuth
) -> None:
    calls = add_api(aresponses, "chats/", json_handler(ok([])))

    assert await token_auth.request("chats/") == []
    assert calls[0]["authorization"] == f"Bearer {TOKEN}"


async def test_request_without_token_or_credentials(session: ClientSession) -> None:
    with pytest.raises(PortalAuthError, match="No token and no credentials"):
        await KOVnetAuth(session).request("chats/")


async def test_rejected_token_without_credentials(
    aresponses: ResponsesMockServer, token_auth: KOVnetAuth
) -> None:
    add_api(aresponses, "chats/", json_handler(failed(10, "Access denied")))

    with pytest.raises(PortalAuthError, match="rejected the token"):
        await token_auth.request("chats/")


async def test_rejected_token_signs_in_again(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD, token=TOKEN)
    add_login(aresponses, ok({"users": [account(token=NEW_TOKEN)]}))

    async def by_token(request: web.Request) -> web.StreamResponse:
        if request.headers["Authorization"] == f"Bearer {NEW_TOKEN}":
            return web.json_response(ok(["new"]))
        return web.json_response(failed(10, "Access denied"))

    calls = add_api(aresponses, "chats/", by_token, repeat=4)

    # Both requests are rejected; only one of them signs in again.
    results = await asyncio.gather(auth.request("chats/"), auth.request("chats/"))

    assert list(results) == [["new"], ["new"]]
    assert auth.token == NEW_TOKEN
    assert len(calls) == 4


async def test_rejected_again_after_signing_in(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD, token=TOKEN)
    add_login(aresponses, ok({"users": [account(token=NEW_TOKEN)]}))
    add_api(aresponses, "chats/", json_handler(failed(10, "Access denied")), repeat=2)

    with pytest.raises(PortalAuthError, match="rejected the token"):
        await auth.request("chats/")


async def test_two_factor_needed_when_signing_in_again(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    auth = KOVnetAuth(session, username=EMAIL, password=PASSWORD, token=TOKEN)
    add_api(aresponses, "chats/", json_handler(failed(10, "Access denied")))
    add_login(aresponses, failed(15, "Code sent"))

    with pytest.raises(PortalVerificationRequiredError):
        await auth.request("chats/")


async def test_api_error(
    aresponses: ResponsesMockServer, token_auth: KOVnetAuth
) -> None:
    add_api(aresponses, "chats/", json_handler(failed(9, "Not allowed")))

    with pytest.raises(PortalApiError) as err:
        await token_auth.request("chats/")
    assert err.value.codes == ["9"]
    assert str(err.value) == "KOVnet error 9: Not allowed"


async def test_api_error_without_code(
    aresponses: ResponsesMockServer, token_auth: KOVnetAuth
) -> None:
    add_api(aresponses, "chats/", json_handler({"success": False}))

    with pytest.raises(PortalApiError) as err:
        await token_auth.request("chats/")
    assert err.value.codes == []
    assert str(err.value) == "KOVnet error None: Unknown error"


@pytest.mark.parametrize(
    ("status", "error"),
    [(401, PortalAuthError), (403, PortalAuthError), (404, PortalConnectionError)],
)
async def test_request_http_error(
    aresponses: ResponsesMockServer,
    token_auth: KOVnetAuth,
    status: int,
    error: type[Exception],
) -> None:
    add_api(aresponses, "chats/", text_handler("", status))

    with pytest.raises(error, match=str(status)):
        await token_auth.request("chats/")


async def test_request_timeout(
    aresponses: ResponsesMockServer, token_auth: KOVnetAuth
) -> None:
    add_api(aresponses, "chats/", slow)
    token_auth._timeout = ClientTimeout(total=0.01)

    with pytest.raises(PortalConnectionError, match="Error communicating"):
        await token_auth.request("chats/")


def test_token_expiry() -> None:
    assert token_expiry(TOKEN) == datetime.fromtimestamp(EXPIRES, UTC)
    assert token_expiry("not-a-token") is None
    assert token_expiry("a.bm90IGpzb24.c") is None


def test_token_expires_without_token(session: ClientSession) -> None:
    assert KOVnetAuth(session).token_expires_at is None
