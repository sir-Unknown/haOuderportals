"""Tests of the authentication."""

from __future__ import annotations

from aiohttp import ClientError, ClientSession, web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalAuthError,
    PortalConnectionError,
    PortalVerificationRequiredError,
)
from custom_components.ouderportals.clients.ouderportaal import OuderportaalAuth

from .conftest import (
    HOST,
    PASSWORD,
    USERNAME,
    add_api,
    add_auth,
    envelope,
    error_body,
    json_handler,
    token_handler,
)


async def test_login_and_request(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    login = add_auth(aresponses, "login", token_handler())
    api = add_api(aresponses, "/parent", json_handler(envelope({"id": "p1"})), 2)

    assert await auth.request("GET", "/parent") == {"id": "p1"}
    assert await auth.request("GET", "/parent") == {"id": "p1"}

    assert len(login) == 1
    assert login[0]["body"] == {
        "username": USERNAME,
        "password": PASSWORD,
        "childMinder": False,
        "secondFactorSupported": False,
    }
    assert [call["headers"]["Authorization"] for call in api] == ["Bearer jwt-1"] * 2


async def test_expired_token_is_renewed_with_cookie(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler(expiration=0))
    renew = add_auth(aresponses, "token", token_handler("jwt-2", None, "refresh-2"))
    api = add_api(aresponses, "/parent", json_handler(envelope({})), 2)

    await auth.request("GET", "/parent")
    await auth.request("GET", "/parent")

    assert renew[0]["headers"]["Authorization"] == "Bearer jwt-1"
    assert renew[0]["cookies"]["__Host-refresh_token"] == "refresh-1"  # noqa: S105
    assert api[1]["headers"]["Authorization"] == "Bearer jwt-2"
    assert auth.token == "refresh-2"  # noqa: S105


async def test_resume_with_stored_cookie(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A stored refresh cookie renews the session without signing in."""
    renew = add_auth(aresponses, "token", token_handler("jwt-2", None, "refresh-2"))
    api = add_api(aresponses, "/parent", json_handler(envelope({})))
    auth = OuderportaalAuth(session, "example", token="refresh-1")  # noqa: S106

    await auth.request("GET", "/parent")

    assert "Authorization" not in renew[0]["headers"]
    assert renew[0]["cookies"]["__Host-refresh_token"] == "refresh-1"  # noqa: S105
    assert api[0]["headers"]["Authorization"] == "Bearer jwt-2"
    assert auth.token == "refresh-2"  # noqa: S105


async def test_stored_cookie_refused_without_credentials(
    aresponses: ResponsesMockServer, session: ClientSession
) -> None:
    """A refused cookie needs the credentials to sign in again."""
    add_auth(aresponses, "token", json_handler({}, 401))
    auth = OuderportaalAuth(session, "example", token="refresh-1")  # noqa: S106

    with pytest.raises(PortalAuthError, match="No credentials"):
        await auth.request("GET", "/parent")


async def test_enveloped_renewal(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler(expiration=0))
    add_auth(aresponses, "token", json_handler(envelope({"authToken": "jwt-2"})))
    api = add_api(aresponses, "/parent", json_handler(envelope({})), 2)

    await auth.request("GET", "/parent")
    await auth.request("GET", "/parent")

    assert api[1]["headers"]["Authorization"] == "Bearer jwt-2"


async def test_failed_renewal_signs_in_again(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    login = add_auth(aresponses, "login", token_handler(expiration=0), 2)
    add_auth(aresponses, "token", json_handler(error_body("x"), 401))
    add_api(aresponses, "/parent", json_handler(envelope({})), 2)

    await auth.request("GET", "/parent")
    await auth.request("GET", "/parent")

    assert len(login) == 2


async def test_no_renewal_without_cookie(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    login = add_auth(
        aresponses, "login", token_handler(expiration=0, refresh_cookie=None), 2
    )
    add_api(aresponses, "/parent", json_handler(envelope({})), 2)

    await auth.request("GET", "/parent")
    await auth.request("GET", "/parent")

    assert len(login) == 2


async def test_renewal_server_error(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler(expiration=0))
    add_auth(aresponses, "token", json_handler({}, 500))
    add_api(aresponses, "/parent", json_handler(envelope({})))

    await auth.request("GET", "/parent")
    with pytest.raises(PortalConnectionError):
        await auth.request("GET", "/parent")


async def test_rejected_token_is_renewed_once(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler())
    add_auth(aresponses, "token", token_handler("jwt-2"))
    add_api(aresponses, "/parent", json_handler({}, 401))
    api = add_api(aresponses, "/parent", json_handler(envelope({"id": "p1"})))

    assert await auth.request("GET", "/parent") == {"id": "p1"}
    assert api[0]["headers"]["Authorization"] == "Bearer jwt-2"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (401, PortalAuthError),
        (403, PortalApiError),
        (500, PortalConnectionError),
    ],
)
async def test_request_errors(
    aresponses: ResponsesMockServer,
    auth: OuderportaalAuth,
    status: int,
    error: type[Exception],
) -> None:
    add_auth(aresponses, "login", token_handler())
    add_auth(aresponses, "token", token_handler("jwt-2"))
    add_api(aresponses, "/parent", json_handler({}, status), 2)

    with pytest.raises(error):
        await auth.request("GET", "/parent")


@pytest.mark.parametrize("with_codes", [True, False])
async def test_bad_request_keeps_status_and_portal_codes(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth, with_codes: bool
) -> None:
    code = "booking.test.not_allowed"

    async def refusal(_request: web.Request) -> web.StreamResponse:
        if with_codes:
            return web.json_response(error_body(code), status=400)
        return web.Response(status=400, text="<p>Bad request</p>")

    add_auth(aresponses, "login", token_handler())
    path = "/booking/parent/extra/children/c1/planning/availableslots/20270104/20270108"
    add_api(aresponses, path, refusal)

    with pytest.raises(PortalApiError, match="400") as err:
        await auth.request("GET", path)

    assert err.value.status == 400
    assert err.value.codes == ([code] if with_codes else [])
    assert (code in str(err.value)) is with_codes
    assert "<p>" not in str(err.value)


async def test_envelope_with_failed_result(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler())
    add_api(aresponses, "/parent", json_handler(envelope(None, result=False)))

    with pytest.raises(PortalConnectionError):
        await auth.request("GET", "/parent")


async def test_unwrapped_response_is_returned_as_is(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler())
    add_api(aresponses, "/v2/albums/overview", json_handler([{"id": "a1"}]))

    assert await auth.request("GET", "/v2/albums/overview") == [{"id": "a1"}]


async def test_login_rejected(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", json_handler(error_body("login.result.failed"), 401))

    with pytest.raises(PortalAuthError, match=r"login\.result\.failed") as err:
        await auth.async_login()
    assert not isinstance(err.value, PortalVerificationRequiredError)


@pytest.mark.parametrize(
    "code",
    ["login.result.blocked", "login.result.second_factor_update_app"],
)
async def test_login_needs_verification_code(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth, code: str
) -> None:
    add_auth(aresponses, "login", json_handler(error_body(code), 400))

    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()


@pytest.mark.parametrize("flag", ["secondFactorRequired", "mustResetPassword"])
async def test_login_needs_verification_flag(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth, flag: str
) -> None:
    add_auth(aresponses, "login", json_handler({flag: True, "authToken": "jwt-1"}))

    with pytest.raises(PortalVerificationRequiredError):
        await auth.async_login()


@pytest.mark.parametrize(
    "response",
    [
        web.Response(status=500, text="oops"),
        web.Response(status=200, text="not json"),
        web.json_response({"authToken": ""}),
        web.json_response([]),
    ],
)
async def test_login_unexpected_response(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth, response: web.Response
) -> None:
    async def handler(_request: web.Request) -> web.StreamResponse:
        return response

    add_auth(aresponses, "login", handler)

    with pytest.raises(PortalConnectionError):
        await auth.async_login()


async def test_login_without_expiration(
    aresponses: ResponsesMockServer, auth: OuderportaalAuth
) -> None:
    add_auth(aresponses, "login", token_handler(expiration=None))
    add_api(aresponses, "/parent", json_handler(envelope({})), 2)

    await auth.request("GET", "/parent")
    await auth.request("GET", "/parent")


async def test_logout(aresponses: ResponsesMockServer, auth: OuderportaalAuth) -> None:
    add_auth(aresponses, "login", token_handler())
    logout = add_auth(aresponses, "logout", json_handler(None))

    await auth.async_logout()
    await auth.async_login()
    await auth.async_logout()

    assert len(logout) == 1
    assert logout[0]["headers"]["Authorization"] == "Bearer jwt-1"
    assert auth._token is None


async def test_transport_errors(session: ClientSession) -> None:
    auth = OuderportaalAuth(session, "example", username=USERNAME, password=PASSWORD)

    def fail(*_args: object, **_kwargs: object) -> None:
        raise ClientError

    auth._session = type("Broken", (), {"put": fail, "request": fail, "get": fail})()
    with pytest.raises(PortalConnectionError):
        await auth.async_login()
    with pytest.raises(PortalConnectionError, match="Error downloading"):
        await auth.download("https://media.example.com/photo.jpg")
    auth._token = "jwt-1"  # noqa: S105
    auth._expires_at = float("inf")
    with pytest.raises(PortalConnectionError):
        await auth.request("GET", "/parent")


def test_tenant(session: ClientSession) -> None:
    auth = OuderportaalAuth(session, " Example ", username=USERNAME, password=PASSWORD)
    assert auth.base_url == f"https://{HOST}"
    with pytest.raises(ValueError, match="tenant"):
        OuderportaalAuth(
            session, "evil.example.com/", username=USERNAME, password=PASSWORD
        )
