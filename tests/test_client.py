"""Tests for the client."""

from __future__ import annotations

from aresponses import ResponsesMockServer
import pytest

from pykovnet import KOVnetAuth, KOVnetClient, KOVnetConnectionError, KOVnetError

from .conftest import (
    APP_HOST,
    LOCATION_ID,
    SignInFlow,
    add_app,
    check_users_result,
    json_handler,
    redirect_handler,
    text_handler,
)

CHILD = {
    "id": 11,
    "name": "Test Child",
    "nickname": "Tess",
    "date_of_birth": "2022-03-04",
}
CONTRACT = {
    "id": 21,
    "child_id": 11,
    "start_date": "2026-01-01",
    "end_date": None,
    "calculation_date": "2026-01-01",
}
ROSTER = {"id": 31, "contract_id": 21, "start_date": "2026-01-01"}
REPORT = {"id": 41, "date": "2026-12-01"}
CHATS_PAGE = """
<div class="chats">
  [ 2 ] <a href='/chats/key1'> Location A / <strong>Group 1</strong> :
  <strong class='today'> Test Child (groep van vandaag) </strong> </a><br/>
  <a href='/chats/key2'>Location A / <strong>Group 2</strong> :
  <strong>Other Child</strong></a>
  <a href='/chats/key3'><strong>Malformed</strong></a>
  <a href='/chats/key4'><strong>Group 3</strong> : <strong>No Location</strong></a>
</div>
"""


@pytest.fixture
def client(auth: KOVnetAuth, flow: SignInFlow) -> KOVnetClient:
    """Return a client that signs in to location 7."""
    flow.add()
    return KOVnetClient(auth)


async def test_get_locations(client: KOVnetClient) -> None:
    """The locations found during sign-in are returned."""
    locations = await client.async_get_locations()

    assert [location.id for location in locations] == [LOCATION_ID]


async def test_get_children(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """Children of the signed-in location are returned."""
    add_app(
        aresponses,
        f"/parents/locations/{LOCATION_ID}/children",
        json_handler([CHILD, "ignored"]),
    )

    children = await client.async_get_children()

    assert [child.raw_data for child in children] == [CHILD]


async def test_get_contracts(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """Contracts of a given location are returned."""
    add_app(aresponses, "/parents/locations/9/contracts.json", json_handler([CONTRACT]))

    contracts = await client.async_get_contracts(location_id=9)

    assert contracts[0].id == 21
    assert contracts[0].child_id == 11


async def test_get_contract_roster(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """A contract roster is returned."""
    add_app(aresponses, "/parents/contract_rostars/31", json_handler(ROSTER))

    roster = await client.async_get_contract_roster(31)

    assert roster.contract_id == 21


async def test_get_daily_reports(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """Daily reports of a child are returned."""
    add_app(
        aresponses,
        f"/parents/locations/{LOCATION_ID}/children/11/daily_reports",
        json_handler([REPORT]),
    )

    reports = await client.async_get_daily_reports(11)

    assert reports[0].date == "2026-12-01"


async def test_get_chats(client: KOVnetClient, aresponses: ResponsesMockServer) -> None:
    """Chats are parsed from the chats page."""
    add_app(aresponses, "/chats", text_handler(CHATS_PAGE))

    chats = await client.async_get_chats()

    assert [chat.raw_data for chat in chats] == [
        {
            "chat_key": "key1",
            "location": "Location A",
            "group": "Group 1",
            "child": "Test Child",
            "is_today_group": True,
            "unread_count": 2,
        },
        {
            "chat_key": "key2",
            "location": "Location A",
            "group": "Group 2",
            "child": "Other Child",
            "is_today_group": False,
        },
        {
            "chat_key": "key4",
            "group": "Group 3",
            "child": "No Location",
            "is_today_group": False,
        },
    ]


async def test_unexpected_list_response(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """A list response that is not a list raises a connection error."""
    add_app(aresponses, f"/parents/locations/{LOCATION_ID}/children", json_handler({}))

    with pytest.raises(KOVnetConnectionError, match="Unexpected"):
        await client.async_get_children()


async def test_unexpected_object_response(
    client: KOVnetClient, aresponses: ResponsesMockServer
) -> None:
    """An object response that is not an object raises a connection error."""
    add_app(aresponses, "/parents/contract_rostars/31", json_handler([]))

    with pytest.raises(KOVnetConnectionError, match="Unexpected"):
        await client.async_get_contract_roster(31)


async def test_unknown_location(
    auth: KOVnetAuth, flow: SignInFlow, aresponses: ResponsesMockServer
) -> None:
    """Location calls need a location ID when none was found during sign-in."""
    flow.add(
        check=check_users_result("one"),
        signin=redirect_handler(f"https://{APP_HOST}/home"),
    )
    flow.add_home("/home")

    with pytest.raises(KOVnetError, match="location_id"):
        await KOVnetClient(auth).async_get_children()
    aresponses.assert_plan_strictly_followed()
