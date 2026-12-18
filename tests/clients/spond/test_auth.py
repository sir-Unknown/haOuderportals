"""Tests of signing in to Spond and authenticated requests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from aiohttp import ClientError, ClientSession
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from custom_components.ouderportals.clients.spond import SpondAuth

from .conftest import (
    EMAIL,
    NEW_TOKEN,
    PASSWORD,
    REFRESH,
    TOKEN,
    add,
    add_refresh,
    json_handler,
    login_handler,
    text_handler,
)

CHALLENGE = {"token": "challenge-1", "phoneNumber": "+31600000000"}


def _auth(session: ClientSession, **kwargs: Any) -> SpondAuth:
    return SpondAuth(session, username=EMAIL, password=PASSWORD, **kwargs)


async def _resumed(
    aresponses: ResponsesMockServer, session: ClientSession
) -> SpondAuth:
    """Return an authentication resumed with the stored refresh token."""
    add_refresh(aresponses)
    auth = _auth(session, token=REFRESH)
    await auth.async_login()
    return auth


@pytest.mark.parametrize(
    ("token", "expected", "expires"),
    [
        (TOKEN, TOKEN, None),
        (
            {"token": TOKEN, "expiration": "2027-01-01T00:00:00Z"},
            TOKEN,
            datetime(2027, 1, 1, tzinfo=UTC),
        ),
        ({"token": TOKEN, "expiration": "soon"}, TOKEN, None),
        ({"token": TOKEN}, TOKEN, None),
    ],
)
async def test_login(
    aresponses: ResponsesMockServer,
    session: ClientSession,
    token: Any,
    expected: str,
    expires: datetime | None,
) -> None:
    """The access token is taken as a string or as `{token, expiration}`.

    Without a refresh token, the access token is the one to store.
    """
    calls = add(
        aresponses, "auth2/login", login_handler(token, refresh=None), method="POST"
    )
    auth = _auth(session)

    await auth.async_login()

    assert calls[0]["json"] == {"email": EMAIL, "password": PASSWORD}
    assert auth.token == expected
    assert auth.token_expires_at == expires


async def test_login_stores_refresh_token(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """The token to store is the refresh token; requests use the access token."""
    add(aresponses, "auth2/login", login_handler(), method="POST")
    calls = add(aresponses, "sponds", json_handler([]))
    auth = _auth(session)

    await auth.async_login()
    await auth.request("GET", "sponds")

    assert auth.token == REFRESH
    assert calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize("token", [None, "", {"token": ""}, {"token": 5}, 5])
async def test_login_without_token(
    aresponses: ResponsesMockServer, session: ClientSession, token: Any
) -> None:
    """An answer without a usable token fails the sign-in."""
    add(aresponses, "auth2/login", login_handler(token), method="POST")

    with pytest.raises(PortalAuthError, match="no access token"):
        await _auth(session).async_login()


@pytest.mark.parametrize(
    ("handler", "error"),
    [
        (json_handler({"error": "Wrong"}, status=401), PortalAuthError),
        (json_handler({"error": "Wrong"}, status=400), PortalAuthError),
        (json_handler({}, status=503), PortalConnectionError),
        (text_handler("not json"), PortalConnectionError),
        (json_handler(["list"]), PortalAuthError),
    ],
)
async def test_login_errors(
    aresponses: ResponsesMockServer,
    session: ClientSession,
    handler: Any,
    error: type[Exception],
) -> None:
    """A refused sign-in is an auth error, other failures connection errors."""
    add(aresponses, "auth2/login", handler, method="POST")

    with pytest.raises(error):
        await _auth(session).async_login()


async def test_login_without_credentials(session: ClientSession) -> None:
    """Without credentials or token, there is nothing to sign in with."""
    with pytest.raises(PortalAuthError, match="no credentials"):
        await SpondAuth(session).async_login()


async def test_resume_with_stored_token(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A stored token is renewed, without the password and without a code."""
    calls = add_refresh(aresponses, NEW_TOKEN, refresh="refresh-2")
    auth = _auth(session, token=REFRESH)

    await auth.async_login()

    assert calls[0]["json"] == {"value": REFRESH}
    assert auth.token == "refresh-2"  # noqa: S105


async def test_refresh_keeps_token_without_new_one(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A refresh answer without a refresh token keeps the stored one."""
    add_refresh(aresponses, NEW_TOKEN, refresh=None)
    auth = SpondAuth(session, token=REFRESH)

    await auth.async_login()

    assert auth.token == REFRESH


async def test_refused_refresh_signs_in_again(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A refused refresh token falls back to the credentials."""
    add(aresponses, "auth2/login/refresh", json_handler({}, 401), method="POST")
    login = add(aresponses, "auth2/login", login_handler(NEW_TOKEN), method="POST")
    calls = add(aresponses, "sponds", json_handler([]))
    auth = _auth(session, token="expired")  # noqa: S106

    await auth.request("GET", "sponds")

    assert len(login) == 1
    assert calls[0]["headers"]["Authorization"] == f"Bearer {NEW_TOKEN}"
    assert auth.token == REFRESH


@pytest.mark.parametrize(
    ("status", "error", "match"),
    [
        (401, PortalAuthError, "no credentials"),
        (503, PortalConnectionError, "refresh returned 503"),
    ],
)
async def test_refresh_errors(
    aresponses: ResponsesMockServer,
    session: ClientSession,
    status: int,
    error: type[Exception],
    match: str,
) -> None:
    """A refused refresh without credentials is an auth error.

    A server error does not fall back to signing in.
    """
    add(aresponses, "auth2/login/refresh", json_handler({}, status), method="POST")

    with pytest.raises(error, match=match):
        await SpondAuth(session, token=REFRESH).request("GET", "sponds")


async def test_request_signs_in_first(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """Without a token, the first request signs in."""
    add(aresponses, "auth2/login", login_handler(), method="POST")
    calls = add(aresponses, "sponds", json_handler([]))

    assert await _auth(session).request("GET", "sponds") == []
    assert calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"


async def test_rejected_token_is_renewed(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A rejected access token is renewed once with the refresh token."""
    auth = await _resumed(aresponses, session)
    add(aresponses, "sponds", json_handler({}, status=401))
    refresh = add_refresh(aresponses, NEW_TOKEN)
    calls = add(aresponses, "sponds", json_handler([]))

    assert await auth.request("GET", "sponds") == []
    assert refresh[0]["json"] == {"value": REFRESH}
    assert calls[0]["headers"]["Authorization"] == f"Bearer {NEW_TOKEN}"


async def test_expired_token_is_renewed_first(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A token that expires within a minute is renewed before the request."""
    soon = (datetime.now(UTC) + timedelta(seconds=30)).isoformat()
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    add(
        aresponses,
        "auth2/login",
        login_handler({"token": TOKEN, "expiration": soon}),
        method="POST",
    )
    add_refresh(aresponses, {"token": NEW_TOKEN, "expiration": later})
    calls = add(aresponses, "sponds", json_handler([]), repeat=2)
    auth = _auth(session)
    await auth.async_login()

    await auth.request("GET", "sponds")
    await auth.request("GET", "sponds")

    assert [c["headers"]["Authorization"] for c in calls] == [
        f"Bearer {NEW_TOKEN}",
        f"Bearer {NEW_TOKEN}",
    ]


async def test_naive_expiry_is_utc(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """An expiry without a time zone is taken as UTC."""
    later = (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None)
    add(
        aresponses,
        "auth2/login",
        login_handler({"token": TOKEN, "expiration": later.isoformat()}),
        method="POST",
    )
    calls = add(aresponses, "sponds", json_handler([]))
    auth = _auth(session)
    await auth.async_login()

    await auth.request("GET", "sponds")

    assert calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"


async def test_token_rejected_after_renewal(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A token rejected again right after renewing is an auth error."""
    auth = await _resumed(aresponses, session)
    add(aresponses, "sponds", json_handler({}, status=401), repeat=2)
    add_refresh(aresponses, NEW_TOKEN)

    with pytest.raises(PortalAuthError, match="rejected the token"):
        await auth.request("GET", "sponds")


async def test_token_already_replaced(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A token replaced by another request is not replaced again."""
    auth = await _resumed(aresponses, session)

    assert await auth._async_replace_token("older") == TOKEN


async def test_two_factor(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A challenge asks for the code; the code signs in on the same instance."""
    add(aresponses, "auth2/login", json_handler(CHALLENGE), method="POST")
    verify = add(aresponses, "auth2/2fa/verify", login_handler(), method="POST")
    auth = _auth(session)

    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()
    await auth.async_login(code="1234")

    assert verify[0]["json"] == {"token": "challenge-1", "code": "1234"}
    assert auth.token == REFRESH


async def test_code_without_pending_challenge(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """Without a challenge, a code is not sent: the sign-in asks for a new one."""
    add(aresponses, "auth2/login", json_handler(CHALLENGE), method="POST")
    auth = _auth(session)

    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login(code="1234")


async def test_code_not_needed(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """When the sign-in returns tokens, a code is not sent."""
    add(aresponses, "auth2/login", login_handler(), method="POST")
    auth = _auth(session)

    await auth.async_login(code="1234")

    assert auth.token == REFRESH


async def test_wrong_code(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A refused code asks for the code again, for the same challenge."""
    add(aresponses, "auth2/login", json_handler(CHALLENGE), method="POST")
    add(aresponses, "auth2/2fa/verify", json_handler({}, 400), method="POST")
    verify = add(aresponses, "auth2/2fa/verify", login_handler(), method="POST")
    auth = _auth(session)
    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()

    with pytest.raises(PortalVerificationRequiredError, match="refused the code"):
        await auth.async_login(code="0000")
    await auth.async_login(code="1234")

    assert verify[0]["json"] == {"token": "challenge-1", "code": "1234"}


async def test_verify_server_error(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A server error while verifying is a connection error."""
    add(aresponses, "auth2/login", json_handler(CHALLENGE), method="POST")
    add(aresponses, "auth2/2fa/verify", json_handler({}, 502), method="POST")
    auth = _auth(session)
    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()

    with pytest.raises(PortalConnectionError):
        await auth.async_login(code="1234")


@pytest.mark.parametrize(
    ("status", "write", "error"),
    [
        (403, False, PortalApiError),
        (404, False, PortalConnectionError),
        (404, True, PortalApiError),
        (500, True, PortalConnectionError),
    ],
)
async def test_request_errors(
    aresponses: ResponsesMockServer,
    session: ClientSession,
    status: int,
    write: bool,
    error: type[Exception],
) -> None:
    """403 and refused writes are API errors; the rest connection errors."""
    auth = await _resumed(aresponses, session)
    add(aresponses, "sponds", json_handler({}, status=status), method="PUT")

    with pytest.raises(error):
        await auth.request("PUT", "sponds", json_body={}, write=write)


async def test_bad_request_identifies_the_resource(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A refused read identifies the API resource without leaking identifiers."""
    auth = await _resumed(aresponses, session)
    add(aresponses, "posts/private-id", json_handler({"text": "private text"}, 400))

    with pytest.raises(PortalConnectionError) as err:
        await auth.request(
            "GET", "posts/private-id", params={"groupId": "private-group"}
        )

    assert str(err.value) == "Spond returned 400 for GET posts"


async def test_request_invalid_json(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A malformed answer is a connection error."""
    auth = await _resumed(aresponses, session)
    add(aresponses, "sponds", text_handler("{broken"))

    with pytest.raises(PortalConnectionError, match="invalid JSON"):
        await auth.request("GET", "sponds")


@pytest.mark.parametrize("signed_in", [False, True])
async def test_network_errors(
    aresponses: ResponsesMockServer,
    monkeypatch: pytest.MonkeyPatch,
    session: ClientSession,
    signed_in: bool,
) -> None:
    """Network errors, signing in or in a request, are connection errors."""
    auth = await _resumed(aresponses, session) if signed_in else _auth(session)

    def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise ClientError("down")

    monkeypatch.setattr(session, "post", fail)
    monkeypatch.setattr(session, "request", fail)

    with pytest.raises(PortalConnectionError, match="down"):
        await auth.request("GET", "sponds")
