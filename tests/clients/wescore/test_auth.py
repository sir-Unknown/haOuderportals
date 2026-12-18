"""Tests for signing in, token handling and GraphQL requests."""

from __future__ import annotations

from aiohttp import ClientSession, web
import pytest

from custom_components.ouderportalen.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
)
from custom_components.ouderportalen.clients.wescore import WeScoreAuth
from custom_components.ouderportalen.clients.wescore.const import ME

from .conftest import (
    EMAIL,
    NEW_TOKEN,
    PASSWORD,
    SCHOOL,
    TOKEN,
    TOKEN_HEADER,
    USER,
    GraphQL,
    data,
    error,
    json_handler,
    login_ok,
)

ME_DATA = {"me": USER}


def _credentials_auth(session: ClientSession) -> WeScoreAuth:
    return WeScoreAuth(session, SCHOOL, email=EMAIL, password=PASSWORD)


def _token_auth(session: ClientSession) -> WeScoreAuth:
    return WeScoreAuth(session, SCHOOL, access_token=TOKEN)


async def test_login_with_credentials(session: ClientSession, graphql: GraphQL) -> None:
    """Signing in sends the credentials and then the token with each request."""
    graphql.add(login_ok())
    graphql.add(data(ME_DATA))

    auth = _credentials_auth(session)

    assert await auth.request(ME) == ME_DATA
    assert auth.access_token == TOKEN
    assert graphql.operations() == ["LoginUser", "Me"]
    login, me = graphql.calls
    assert login["token"] is None
    assert login["variables"] == {"email": EMAIL, "password": PASSWORD}
    assert me["token"] == TOKEN
    assert me["variables"] == {}


async def test_login_token_from_header(
    session: ClientSession, graphql: GraphQL
) -> None:
    """Without a token in the body, the token of the response header is used."""
    graphql.add(login_ok(token=None, header=NEW_TOKEN))

    auth = _credentials_auth(session)

    assert await auth.async_get_access_token() == NEW_TOKEN


async def test_resume_with_token(session: ClientSession, graphql: GraphQL) -> None:
    """A stored token is used without signing in."""
    graphql.add(data(ME_DATA))

    auth = _token_auth(session)

    assert await auth.request(ME) == ME_DATA
    assert graphql.calls[0]["token"] == TOKEN


async def test_token_renewed_by_header(
    session: ClientSession, graphql: GraphQL
) -> None:
    """A new token in a response header replaces the stored token."""
    graphql.add(data(ME_DATA, headers={TOKEN_HEADER: NEW_TOKEN}))
    graphql.add(data(ME_DATA, headers={TOKEN_HEADER: NEW_TOKEN}))

    auth = _token_auth(session)
    await auth.request(ME)
    await auth.request(ME)

    assert auth.access_token == NEW_TOKEN
    assert [call["token"] for call in graphql.calls] == [TOKEN, NEW_TOKEN]


@pytest.mark.parametrize("category", ["authentication", "authorization"])
async def test_rejected_token_signs_in_again(
    session: ClientSession, graphql: GraphQL, category: str
) -> None:
    """A rejected token that also fails for `me` is replaced by a new sign-in."""
    graphql.add(error(category))
    graphql.add(error(category))
    graphql.add(login_ok(token=NEW_TOKEN))
    graphql.add(data(ME_DATA))

    auth = WeScoreAuth(
        session, SCHOOL, email=EMAIL, password=PASSWORD, access_token=TOKEN
    )

    assert await auth.request(ME) == ME_DATA
    assert auth.access_token == NEW_TOKEN
    assert graphql.operations() == ["Me", "Me", "LoginUser", "Me"]
    assert graphql.calls[-1]["token"] == NEW_TOKEN


async def test_http_401_signs_in_again(
    session: ClientSession, graphql: GraphQL
) -> None:
    """An HTTP 401 counts as a rejected token."""
    graphql.add(json_handler({}, status=401), repeat=2)
    graphql.add(login_ok(token=NEW_TOKEN))
    graphql.add(data(ME_DATA))

    auth = WeScoreAuth(
        session, SCHOOL, email=EMAIL, password=PASSWORD, access_token=TOKEN
    )

    assert await auth.request(ME) == ME_DATA


async def test_rejected_token_without_credentials(
    session: ClientSession, graphql: GraphQL
) -> None:
    """Without credentials, a rejected token is an auth error and dropped."""
    graphql.add(error("authorization"), repeat=2)

    auth = _token_auth(session)

    with pytest.raises(PortalAuthError, match="no credentials"):
        await auth.request(ME)
    assert auth.access_token is None


async def test_missing_ability_is_api_error(
    session: ClientSession, graphql: GraphQL
) -> None:
    """A token that works for `me` but not for the query lacks an ability."""
    graphql.add(error("authorization", "Not allowed"))
    graphql.add(data(ME_DATA))

    auth = _token_auth(session)

    with pytest.raises(PortalApiError, match="Not allowed") as err:
        await auth.request("query Other { other }")
    assert err.value.codes == ["authorization"]
    assert auth.access_token == TOKEN


async def test_fresh_token_refused_is_api_error(
    session: ClientSession, graphql: GraphQL
) -> None:
    """A query refused right after signing in is not retried."""
    graphql.add(login_ok())
    graphql.add(error("authorization"))

    with pytest.raises(PortalApiError):
        await _credentials_auth(session).request(ME)
    assert graphql.operations() == ["LoginUser", "Me"]


async def test_refused_after_new_sign_in_is_api_error(
    session: ClientSession, graphql: GraphQL
) -> None:
    """A query refused again with a new token is not retried twice."""
    graphql.add(error("authentication"), repeat=2)
    graphql.add(login_ok(token=NEW_TOKEN))
    graphql.add(error("authentication"))

    auth = WeScoreAuth(
        session, SCHOOL, email=EMAIL, password=PASSWORD, access_token=TOKEN
    )

    with pytest.raises(PortalApiError):
        await auth.request(ME)


async def test_renew_keeps_token_of_other_request(session: ClientSession) -> None:
    """A token replaced by a concurrent request is not replaced again."""
    auth = _token_auth(session)

    assert await auth._async_renew("older-token") == TOKEN


@pytest.mark.parametrize(
    ("handler", "exception", "match"),
    [
        (error("validation", "Bad input"), PortalApiError, "Bad input"),
        (error(None, "Cannot query field"), PortalApiError, "Cannot query"),
        (error("internal", "Server error"), PortalConnectionError, "Server"),
        (json_handler({"errors": "x", "data": []}), PortalConnectionError, "data"),
        (json_handler({"errors": [{}]}), PortalApiError, "Unknown GraphQL error"),
        (json_handler([]), PortalConnectionError, "JSON object"),
        (json_handler({}, status=500), PortalConnectionError, "500"),
    ],
)
async def test_request_errors(
    session: ClientSession,
    graphql: GraphQL,
    handler: object,
    exception: type[Exception],
    match: str,
) -> None:
    """GraphQL and HTTP errors map to the library exceptions."""
    graphql.add(handler)  # type: ignore[arg-type]

    with pytest.raises(exception, match=match):
        await _token_auth(session).request(ME)


async def test_invalid_json(session: ClientSession, graphql: GraphQL) -> None:
    """A body that is not JSON is a connection error."""

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(text="{", content_type="application/json")

    graphql.add(handler)

    with pytest.raises(PortalConnectionError, match="communicating"):
        await _token_auth(session).request(ME)


@pytest.mark.parametrize(
    ("handler", "exception", "match"),
    [
        (error("authentication", "Wrong password"), PortalAuthError, "Wrong"),
        (error(None, "Too many attempts"), PortalAuthError, "Too many"),
        (error("internal"), PortalConnectionError, "Sign-in failed"),
        (json_handler({}, status=401), PortalAuthError, "401"),
        (data({"loginUser": None}), PortalConnectionError, "sign-in"),
        (
            data({"loginUser": {"next_step": "MFA_CODE"}}),
            PortalAuthError,
            "MFA_CODE",
        ),
        (
            data({"loginUser": {"user": {"permissions": ["access-admin"]}}}),
            PortalAuthError,
            "no access",
        ),
        (data({"loginUser": {"user": USER}}), PortalConnectionError, "token"),
    ],
)
async def test_login_errors(
    session: ClientSession,
    graphql: GraphQL,
    handler: object,
    exception: type[Exception],
    match: str,
) -> None:
    """Failed sign-ins map to the library exceptions."""
    graphql.add(handler)  # type: ignore[arg-type]

    auth = _credentials_auth(session)

    with pytest.raises(exception, match=match):
        await auth.async_get_access_token()
    assert auth.access_token is None


async def test_no_token_and_no_credentials(session: ClientSession) -> None:
    """Without a token or credentials nothing can be requested."""
    auth = WeScoreAuth(session, SCHOOL)

    with pytest.raises(PortalAuthError, match="No access token"):
        await auth.request(ME)
    with pytest.raises(PortalAuthError, match="No credentials"):
        await auth.async_login()


async def test_async_login_replaces_token(
    session: ClientSession, graphql: GraphQL
) -> None:
    """An explicit sign-in replaces a stored token."""
    graphql.add(login_ok(token=NEW_TOKEN))

    auth = WeScoreAuth(
        session, SCHOOL, email=EMAIL, password=PASSWORD, access_token=TOKEN
    )
    await auth.async_login()

    assert auth.access_token == NEW_TOKEN


async def test_logout(session: ClientSession, graphql: GraphQL) -> None:
    """Signing out sends the token and forgets it."""
    graphql.add(data({"logoutUser": {"message": "ok"}}))

    auth = _token_auth(session)
    await auth.async_logout()
    await auth.async_logout()

    assert auth.access_token is None
    assert graphql.operations() == ["LogoutUser"]
    assert graphql.calls[0]["token"] == TOKEN


async def test_logout_with_expired_token(
    session: ClientSession, graphql: GraphQL
) -> None:
    """Signing out with an expired token is not an error."""
    graphql.add(error("authentication"))

    auth = _token_auth(session)
    await auth.async_logout()

    assert auth.access_token is None


async def test_school(session: ClientSession) -> None:
    """The school is normalized, and a school that is no subdomain refused."""
    assert WeScoreAuth(session, " TestSchool ").school == SCHOOL
    with pytest.raises(ValueError, match="Invalid school"):
        WeScoreAuth(session, "evil.example.com/x")
