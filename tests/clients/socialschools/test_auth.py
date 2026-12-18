"""Tests for signing in, token handling and authenticated requests."""

from __future__ import annotations

import asyncio
import base64
import hashlib
from urllib.parse import urlencode

from aiohttp import ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.socialschools import (
    SocialSchoolsApiError,
    SocialSchoolsAuth,
    SocialSchoolsAuthError,
    SocialSchoolsConnectionError,
    auth as auth_module,
)

from .conftest import (
    APP_HOST,
    LOGIN_HOST,
    PASSWORD,
    REFRESH_TOKEN,
    ROTATED_REFRESH_TOKEN,
    USER,
    USER_PATH,
    USERNAME,
    Handler,
    LoginFlow,
    add_api,
    add_token,
    html_handler,
    json_handler,
    redirect_handler,
    status_handler,
    token_payload,
)


def _credentials_auth(session: ClientSession) -> SocialSchoolsAuth:
    return SocialSchoolsAuth(session, username=USERNAME, password=PASSWORD)


def _refresh_auth(session: ClientSession) -> SocialSchoolsAuth:
    return SocialSchoolsAuth(session, refresh_token=REFRESH_TOKEN)


async def test_login_with_credentials(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A credential login follows the OAuth flow and exposes the refresh token."""
    flow = LoginFlow(aresponses)
    flow.add_code_after_submit()
    token_calls = add_token(aresponses, json_handler(token_payload()))
    user_calls = add_api(aresponses, USER_PATH, json_handler(USER))

    auth = _credentials_auth(session)

    assert await auth.request("GET", USER_PATH) == USER
    assert auth.refresh_token == ROTATED_REFRESH_TOKEN

    (login_call,) = flow.login_calls
    assert login_call["form"] == {
        "ReturnUrl": flow.return_url,
        "__RequestVerificationToken": "csrf-token",
        "Input.Username": USERNAME,
        "Input.Password": PASSWORD,
        "Input.Button": "login",
        # Fallback fields for older markup are always sent.
        "Username": USERNAME,
        "Password": PASSWORD,
        "button": "login",
    }
    # The ReturnUrl is in the form action, so it is not sent twice.
    assert list(login_call["query"]) == ["ReturnUrl"]

    (token_call,) = token_calls
    token_form = token_call["form"]
    assert token_form["grant_type"] == "authorization_code"
    assert token_form["code"] == "auth-code"
    digest = hashlib.sha256(token_form["code_verifier"].encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    assert challenge == flow.authorize_calls[0]["query"]["code_challenge"]

    (user_call,) = user_calls
    assert user_call["headers"]["Authorization"] == "Bearer access-1"


async def test_login_form_fallback_fields(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """Without a recognizable form, the historic field names are posted."""
    flow = LoginFlow(aresponses)
    flow.add_login_page("<html><body>Sign in</body></html>")

    async def submit(_request: web.Request) -> web.StreamResponse:
        return flow.code_redirect()

    flow.add_submit(submit)
    flow.add_app_callback()
    add_token(aresponses, json_handler(token_payload()))

    await _credentials_auth(session).async_get_access_token()

    (login_call,) = flow.login_calls
    assert login_call["query"] == {"ReturnUrl": flow.return_url}
    assert login_call["form"] == {
        "ReturnUrl": flow.return_url,
        "Username": USERNAME,
        "Password": PASSWORD,
        "button": "login",
    }


async def test_login_form_with_submit_input(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A submit input and a relative action without ReturnUrl are handled."""
    flow = LoginFlow(aresponses)
    flow.add_login_page(
        '<form action="Account/Login">'
        '<input type="email" name="username">'
        '<input type="password" name="password">'
        '<input type="hidden" name="returnUrl" value="stale">'
        '<input type="submit" name="action" value="go">'
        "</form>"
    )

    async def submit(_request: web.Request) -> web.StreamResponse:
        return flow.code_redirect()

    flow.add_submit(submit)
    flow.add_app_callback()
    add_token(aresponses, json_handler(token_payload()))

    await _credentials_auth(session).async_get_access_token()

    (login_call,) = flow.login_calls
    assert login_call["query"] == {"ReturnUrl": flow.return_url}
    assert login_call["form"]["returnUrl"] == flow.return_url
    assert login_call["form"]["username"] == USERNAME
    assert login_call["form"]["password"] == PASSWORD
    assert login_call["form"]["action"] == "go"


async def test_login_code_from_authorize_callback(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """The code is taken from the authorize callback if the POST has none."""
    flow = LoginFlow(aresponses)
    flow.add_login_page()
    flow.add_submit(html_handler("<html>Signed in</html>"))

    async def callback(_request: web.Request) -> web.StreamResponse:
        return flow.code_redirect()

    flow.add_callback(callback)
    flow.add_app_callback()
    token_calls = add_token(aresponses, json_handler(token_payload()))

    await _credentials_auth(session).async_get_access_token()

    (token_call,) = token_calls
    assert token_call["form"]["code"] == "auth-code"


@pytest.mark.parametrize(
    ("page", "message"),
    [
        ('<div class="validation-summary-errors">Invalid password</div>', "Invalid"),
        ('<div class="alert alert-danger">Account locked</div>', "Account locked"),
        ("<html><head><title>Try again</title></head></html>", "Try again"),
        ("<html><body><h1>Blocked</h1></body></html>", "Blocked"),
        ("<html><body></body></html>", "check the username and password"),
    ],
)
async def test_login_rejected(
    session: ClientSession,
    aresponses: ResponsesMockServer,
    page: str,
    message: str,
) -> None:
    """A rejected login raises an auth error with the message of the page."""
    flow = LoginFlow(aresponses)
    flow.add_login_page()
    flow.add_submit(html_handler(page))
    flow.add_callback(html_handler("<html></html>"))

    with pytest.raises(SocialSchoolsAuthError, match=message):
        await _credentials_auth(session).async_get_access_token()


async def test_login_error_page(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """An OAuth error page raises an auth error with its message."""
    aresponses.add(
        LOGIN_HOST,
        "/connect/authorize",
        "GET",
        redirect_handler(f"https://{LOGIN_HOST}/home/error?errorId=1"),
    )
    aresponses.add(
        LOGIN_HOST,
        "/home/error",
        "GET",
        html_handler('<div class="alert alert-danger">invalid_scope</div>'),
    )

    with pytest.raises(SocialSchoolsAuthError, match="invalid_scope"):
        await _credentials_auth(session).async_get_access_token()


async def test_login_error_page_without_message(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """An OAuth error page without text still raises an auth error."""
    aresponses.add(
        LOGIN_HOST,
        "/connect/authorize",
        "GET",
        redirect_handler(f"https://{LOGIN_HOST}/home/error"),
    )
    aresponses.add(LOGIN_HOST, "/home/error", "GET", html_handler(""))

    with pytest.raises(SocialSchoolsAuthError, match="error page"):
        await _credentials_auth(session).async_get_access_token()


@pytest.mark.parametrize(
    ("state", "error"),
    [(None, None), ("forged", SocialSchoolsConnectionError)],
)
async def test_login_already_authorized(
    session: ClientSession,
    aresponses: ResponsesMockServer,
    state: str | None,
    error: type[Exception] | None,
) -> None:
    """An authorize request that returns a code directly skips the login form."""

    async def authorize(request: web.Request) -> web.StreamResponse:
        returned_state = state or request.query["state"]
        query = urlencode({"code": "auth-code", "state": returned_state})
        return web.Response(
            status=302,
            headers={"Location": f"https://{APP_HOST}/callback.html?{query}"},
        )

    aresponses.add(LOGIN_HOST, "/connect/authorize", "GET", authorize)
    aresponses.add(APP_HOST, "/callback.html", "GET", html_handler(""))
    token_calls = add_token(aresponses, json_handler(token_payload()))

    auth = _credentials_auth(session)
    if error is None:
        assert await auth.async_get_access_token() == "access-1"
        assert len(token_calls) == 1
    else:
        with pytest.raises(error, match="State mismatch"):
            await auth.async_get_access_token()
        assert token_calls == []


async def test_login_page_without_return_url(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A login page without ReturnUrl is an unexpected response."""
    aresponses.add(
        LOGIN_HOST,
        "/connect/authorize",
        "GET",
        redirect_handler(f"https://{LOGIN_HOST}/Account/Login"),
    )
    aresponses.add(LOGIN_HOST, "/Account/Login", "GET", html_handler("login"))

    with pytest.raises(SocialSchoolsConnectionError, match="ReturnUrl"):
        await _credentials_auth(session).async_get_access_token()


async def test_login_network_error(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A transport failure during sign-in is a connection error."""
    # A redirect loop makes aiohttp raise TooManyRedirects, a ClientError.
    aresponses.add(
        LOGIN_HOST,
        "/connect/authorize",
        "GET",
        redirect_handler(f"https://{LOGIN_HOST}/connect/authorize"),
        repeat=20,
    )

    with pytest.raises(SocialSchoolsConnectionError, match="authorize"):
        await _credentials_auth(session).async_get_access_token()


async def test_no_credentials(session: ClientSession) -> None:
    """Without refresh token or credentials, signing in is an auth error."""
    with pytest.raises(SocialSchoolsAuthError):
        await SocialSchoolsAuth(session).async_get_access_token()


async def test_refresh_token(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A stored refresh token is used and rotated."""
    token_calls = add_token(aresponses, json_handler(token_payload()))

    auth = _refresh_auth(session)

    assert await auth.async_get_access_token() == "access-1"
    assert auth.refresh_token == ROTATED_REFRESH_TOKEN
    (token_call,) = token_calls
    assert token_call["form"]["grant_type"] == "refresh_token"
    assert token_call["form"]["refresh_token"] == REFRESH_TOKEN


async def test_refresh_keeps_token_when_not_rotated(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """The existing refresh token is kept when the server does not rotate it."""
    add_token(aresponses, json_handler(token_payload(refresh_token=None)))

    auth = _refresh_auth(session)
    await auth.async_get_access_token()

    assert auth.refresh_token == REFRESH_TOKEN


async def test_access_token_is_reused(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """Concurrent and later requests share one token until it expires."""
    token_calls = add_token(aresponses, json_handler(token_payload()))
    add_api(aresponses, USER_PATH, json_handler(USER), repeat=3)

    auth = _refresh_auth(session)
    await asyncio.gather(auth.request("GET", USER_PATH), auth.request("GET", USER_PATH))
    await auth.request("GET", USER_PATH)

    assert len(token_calls) == 1


async def test_expired_access_token_is_refreshed(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """An access token that is about to expire is refreshed before use."""
    payload = token_payload()
    payload["expires_in"] = 10  # Within the refresh margin.
    token_calls = add_token(aresponses, json_handler(payload), repeat=2)

    auth = _refresh_auth(session)
    await auth.async_get_access_token()
    await auth.async_get_access_token()

    assert len(token_calls) == 2


async def test_rejected_refresh_token_without_credentials(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A rejected refresh token without credentials raises an auth error."""
    add_token(aresponses, json_handler({"error": "invalid_grant"}, status=400))

    auth = _refresh_auth(session)

    with pytest.raises(SocialSchoolsAuthError):
        await auth.async_get_access_token()
    assert auth.refresh_token is None


async def test_rejected_refresh_token_falls_back_to_login(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A rejected refresh token triggers a login when credentials are known."""
    add_token(aresponses, json_handler({"error": "invalid_grant"}, status=400))
    flow = LoginFlow(aresponses)
    flow.add_code_after_submit()
    add_token(aresponses, json_handler(token_payload()))

    auth = SocialSchoolsAuth(
        session, username=USERNAME, password=PASSWORD, refresh_token=REFRESH_TOKEN
    )

    assert await auth.async_get_access_token() == "access-1"
    assert auth.refresh_token == ROTATED_REFRESH_TOKEN


@pytest.mark.parametrize(
    ("handler", "error", "message"),
    [
        (
            json_handler({"error_description": "bad client"}, status=401),
            SocialSchoolsAuthError,
            "401: bad client",
        ),
        (status_handler(500, "oops"), SocialSchoolsConnectionError, "500$"),
        (json_handler([], status=503), SocialSchoolsConnectionError, "503$"),
        (json_handler([]), SocialSchoolsConnectionError, "JSON object"),
        (json_handler({}), SocialSchoolsConnectionError, "access token"),
        (
            json_handler({"access_token": "a", "expires_in": "soon"}),
            SocialSchoolsConnectionError,
            "expires_in",
        ),
    ],
)
async def test_token_endpoint_errors(
    session: ClientSession,
    aresponses: ResponsesMockServer,
    handler: Handler,
    error: type[Exception],
    message: str,
) -> None:
    """Token endpoint failures map to auth or connection errors."""
    add_token(aresponses, handler)

    with pytest.raises(error, match=message):
        await _refresh_auth(session).async_get_access_token()


async def test_api_rejected_token_is_renewed_once(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A 401 renews the access token and retries the request once."""
    token_calls = add_token(aresponses, json_handler(token_payload()), repeat=2)
    add_api(aresponses, USER_PATH, status_handler(401))
    user_calls = add_api(aresponses, USER_PATH, json_handler(USER))

    assert await _refresh_auth(session).request("GET", USER_PATH) == USER
    assert len(token_calls) == 2
    assert len(user_calls) == 1


@pytest.mark.parametrize(
    ("statuses", "error"),
    [
        ([401, 401], SocialSchoolsAuthError),
        ([403], SocialSchoolsApiError),
        ([500], SocialSchoolsConnectionError),
    ],
)
async def test_api_errors(
    session: ClientSession,
    aresponses: ResponsesMockServer,
    statuses: list[int],
    error: type[Exception],
) -> None:
    """401 is an auth error, 403 an API error, and other failures connection errors."""
    add_token(aresponses, json_handler(token_payload()), repeat=len(statuses))
    for status in statuses:
        add_api(aresponses, USER_PATH, status_handler(status))

    with pytest.raises(error) as exc_info:
        await _refresh_auth(session).request("GET", USER_PATH)
    assert isinstance(exc_info.value, SocialSchoolsAuthError) == (
        error is SocialSchoolsAuthError
    )


async def test_api_invalid_json(
    session: ClientSession, aresponses: ResponsesMockServer
) -> None:
    """A malformed JSON body is a connection error."""
    add_token(aresponses, json_handler(token_payload()))

    async def broken(_request: web.Request) -> web.StreamResponse:
        return web.Response(text="{not json", content_type="application/json")

    add_api(aresponses, USER_PATH, broken)

    with pytest.raises(SocialSchoolsConnectionError):
        await _refresh_auth(session).request("GET", USER_PATH)


async def test_api_timeout(
    session: ClientSession,
    aresponses: ResponsesMockServer,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A request that exceeds the timeout is a connection error."""
    monkeypatch.setattr(auth_module, "REQUEST_TIMEOUT", 0.05)
    add_token(aresponses, json_handler(token_payload()))

    async def slow(_request: web.Request) -> web.StreamResponse:
        await asyncio.sleep(1)
        return web.json_response(USER)

    add_api(aresponses, USER_PATH, slow)

    with pytest.raises(SocialSchoolsConnectionError):
        await _refresh_auth(session).request("GET", USER_PATH)
