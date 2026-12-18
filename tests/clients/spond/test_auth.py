"""Tests of signing in to Spond and authenticated requests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from aiohttp import ClientError, ClientSession
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from custom_components.ouderportalen.clients.spond import SpondAuth

from .conftest import (
    EMAIL,
    NEW_TOKEN,
    PASSWORD,
    TOKEN,
    add,
    json_handler,
    login_handler,
    text_handler,
)


def _auth(session: ClientSession, **kwargs: Any) -> SpondAuth:
    return SpondAuth(session, email=EMAIL, password=PASSWORD, **kwargs)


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
    """The access token is taken as a string or as `{token, expiration}`."""
    calls = add(aresponses, "auth2/login", login_handler(token), method="POST")
    auth = _auth(session)

    await auth.async_login()

    assert calls[0]["json"] == {"email": EMAIL, "password": PASSWORD}
    assert auth.access_token == expected
    assert auth.token_expires_at == expires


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
    """Without credentials, there is nothing to sign in with."""
    with pytest.raises(PortalAuthError, match="No credentials"):
        await SpondAuth(session).async_login()


async def test_request_signs_in_first(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """Without a token, the first request signs in."""
    add(aresponses, "auth2/login", login_handler(), method="POST")
    calls = add(aresponses, "sponds", json_handler([]))

    assert await _auth(session).request("GET", "sponds") == []
    assert calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"


async def test_rejected_token_signs_in_again(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A rejected token is replaced once by signing in again."""
    add(aresponses, "sponds", json_handler({}, status=401))
    add(aresponses, "auth2/login", login_handler(NEW_TOKEN), method="POST")
    calls = add(aresponses, "sponds", json_handler([]))
    auth = _auth(session, access_token=TOKEN)

    assert await auth.request("GET", "sponds") == []
    assert calls[0]["headers"]["Authorization"] == f"Bearer {NEW_TOKEN}"
    assert auth.access_token == NEW_TOKEN


async def test_expired_token_signs_in_first(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A token that expires within a minute is replaced before the request."""
    soon = (datetime.now(UTC) + timedelta(seconds=30)).isoformat()
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    add(
        aresponses,
        "auth2/login",
        login_handler({"token": TOKEN, "expiration": soon}),
        method="POST",
    )
    add(
        aresponses,
        "auth2/login",
        login_handler({"token": NEW_TOKEN, "expiration": later}),
        method="POST",
    )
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


async def test_rejected_token_without_credentials(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """Without credentials, a rejected token is an auth error."""
    add(aresponses, "sponds", json_handler({}, status=401))

    with pytest.raises(PortalAuthError, match="rejected"):
        await SpondAuth(session, access_token=TOKEN).request("GET", "sponds")


async def test_token_already_replaced(session: ClientSession) -> None:
    """A token replaced by another request is not replaced again."""
    auth = _auth(session, access_token=NEW_TOKEN)

    assert await auth._async_replace_token(TOKEN) == NEW_TOKEN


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
    add(aresponses, "sponds", json_handler({}, status=status), method="PUT")

    with pytest.raises(error):
        await _auth(session, access_token=TOKEN).request(
            "PUT", "sponds", json_body={}, write=write
        )


async def test_request_invalid_json(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A malformed answer is a connection error."""
    add(aresponses, "sponds", text_handler("{broken"))

    with pytest.raises(PortalConnectionError, match="invalid JSON"):
        await _auth(session, access_token=TOKEN).request("GET", "sponds")


@pytest.mark.parametrize("path", ["auth2/login", "sponds"])
async def test_network_errors(
    monkeypatch: pytest.MonkeyPatch, session: ClientSession, path: str
) -> None:
    """Network errors are connection errors."""

    def fail(*_args: Any, **_kwargs: Any) -> Any:
        raise ClientError("down")

    monkeypatch.setattr(session, "post", fail)
    monkeypatch.setattr(session, "request", fail)
    token = None if path == "auth2/login" else TOKEN

    with pytest.raises(PortalConnectionError, match="down"):
        await _auth(session, access_token=token).request("GET", "sponds")
