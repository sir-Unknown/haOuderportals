"""Tests of the Spond client and its models, with synthetic data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
import json
from typing import Any

from aiohttp import web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportals.clients.errors import (
    PortalApiError,
    PortalConnectionError,
)
from custom_components.ouderportals.clients.spond import (
    ResponseStatus,
    Spond,
    SpondClient,
    SpondTask,
)

from .conftest import add, json_handler, text_handler

CHILD = "M-CHILD"
OTHER = "M-OTHER"
GUARDIAN = {
    "id": "G-1",
    "profile": {
        "id": "P-2",
        "firstName": "Andere",
        "lastName": "Ouder",
        "email": "andere.ouder@example.com",
        "phoneNumber": "+31600000000",
    },
    "firstName": "Andere",
    "lastName": "Ouder",
}
SPOND: dict[str, Any] = {
    "id": "S-1",
    "creatorId": "P-9",
    "owners": [{"id": "P-9", "email": "trainer@example.com", "firstName": "T"}],
    "heading": "Training",
    "description": "Neem water mee",
    "startTimestamp": "2026-12-19T09:00:00Z",
    "endTimestamp": "2026-12-19T10:00:00Z",
    "openEnded": False,
    "location": {
        "id": "L-1",
        "feature": "Sporthal",
        "address": "Straat 1",
        "postalCode": "1234 AB",
        "locality": "Plaats",
        "latitude": 52.1,
        "longitude": 5,
        "country": "NL",
        "flag": True,
    },
    "recipients": {
        "group": {
            "id": "G-TEAM",
            "name": "JO9-1",
            "contactPersonId": "P-9",
            "members": [
                {"id": OTHER, "firstName": "Ander", "guardians": [GUARDIAN]},
                {"id": CHILD, "firstName": "Kind", "email": "kind@example.com"},
            ],
            "subGroups": [{"id": "SG-1", "name": "Keepers"}],
        }
    },
    "responses": {
        "acceptedIds": [OTHER],
        "declinedIds": [],
        "unansweredIds": [CHILD],
        "waitinglistIds": [],
    },
    "tasks": {
        "openTasks": [],
        "assignedTasks": [
            {
                "id": "T-1",
                "name": "Rijden",
                "adultsOnly": True,
                "type": "ASSIGNED",
                "accepted": [{"id": OTHER, "answererId": "P-2"}],
                "declined": [],
                "unanswered": [CHILD],
            }
        ],
    },
    "comments": [{"id": "C-1", "fromProfileId": "P-2", "text": "Wij komen"}],
    "behalfOfIds": [CHILD],
    "type": "RECURRING",
    "seriesId": "SER-1",
    "expired": False,
    "cancelled": False,
    "matchEvent": True,
    "matchInfo": {
        "type": "AWAY",
        "teamName": "Club JO9-1",
        "opponentName": "Tegenstander",
        "scoresPublic": True,
    },
}


def test_spond_keeps_only_its_own_fields() -> None:
    """Members, guardians, comments and other members' responses are dropped."""
    spond = Spond.from_api(SPOND)

    text = json.dumps(spond.raw_data)
    for private in ("example.com", "+316", "Andere", "Ander", "Wij komen", OTHER):
        assert private not in text
    assert spond.raw_data["recipients"] == {
        "group": {
            "id": "G-TEAM",
            "name": "JO9-1",
            "members": [{"id": CHILD, "firstName": "Kind"}],
        }
    }
    [member] = spond.members
    assert (member.id, member.first_name) == (CHILD, "Kind")
    assert spond.raw_data["responses"] == {
        "acceptedIds": [],
        "declinedIds": [],
        "unansweredIds": [CHILD],
        "waitinglistIds": [],
    }


def test_spond_properties() -> None:
    """The event exposes its fields."""
    spond = Spond.from_api(SPOND)

    assert (spond.id, spond.type, spond.heading) == ("S-1", "RECURRING", "Training")
    assert spond.description == "Neem water mee"
    assert spond.start_timestamp == datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
    assert spond.end_timestamp == datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
    assert spond.open_ended is False
    assert spond.location == {
        "id": "L-1",
        "feature": "Sporthal",
        "address": "Straat 1",
        "postalCode": "1234 AB",
        "locality": "Plaats",
        "latitude": 52.1,
        "longitude": 5,
        "country": "NL",
    }
    assert spond.location_text == "Sporthal, Straat 1, 1234 AB Plaats"
    assert spond.coordinates == (52.1, 5.0)
    assert (spond.cancelled, spond.cancelled_reason, spond.expired) == (
        False,
        None,
        False,
    )
    assert (spond.is_match, spond.match_type) == (True, "AWAY")
    assert (spond.team_name, spond.opponent_name) == ("Club JO9-1", "Tegenstander")
    assert spond.series_id == "SER-1"
    assert (spond.group_id, spond.group_name) == ("G-TEAM", "JO9-1")
    assert spond.behalf_of_ids == [CHILD]
    assert spond.response_of(CHILD) is ResponseStatus.UNANSWERED
    assert spond.response_of(OTHER) is None


@pytest.mark.parametrize(
    ("location", "text"),
    [
        ({"feature": "Straat 1", "address": "Straat 1"}, "Straat 1"),
        ({"locality": "Plaats"}, "Plaats"),
        ({"feature": "Veld 3", "postalCode": "1234 AB"}, "Veld 3, 1234 AB"),
    ],
)
def test_location_text(location: dict[str, Any], text: str) -> None:
    """Missing parts are left out and a repeated part is shown once."""
    assert Spond.from_api({"location": location}).location_text == text


def test_spond_tasks() -> None:
    """Tasks keep only the user's members, not who answered."""
    (task,) = Spond.from_api(SPOND).tasks

    assert (task.id, task.name, task.type, task.adults_only) == (
        "T-1",
        "Rijden",
        "ASSIGNED",
        True,
    )
    assert task.accepted_ids == []
    assert task.unanswered_ids == [CHILD]
    assert task.declined_ids == []
    assert task.assigned_to({CHILD})
    assert not task.assigned_to({"M-NONE"})
    assert "answererId" not in json.dumps(task.raw_data)


def test_missing_fields() -> None:
    """Missing or mistyped fields read as None or empty."""
    spond = Spond.from_api({"responses": "x", "location": "x", "tasks": None})

    assert spond.id is None
    assert spond.raw_data["responses"] == {}
    assert spond.location == {}
    assert spond.location_text is None
    assert spond.coordinates is None
    assert spond.tasks == []
    assert spond.group_name is None
    assert spond.response_of(CHILD) is None
    task = SpondTask({"accepted": "x", "unanswered": [1, CHILD]})
    assert task.accepted_ids == []
    assert task.unanswered_ids == [CHILD]


async def test_get_sponds(aresponses: ResponsesMockServer, client: SpondClient) -> None:
    """Events are requested from a time on, earliest first, without comments."""
    calls = add(aresponses, "sponds", json_handler([SPOND, "junk"]))
    start = datetime(2026, 12, 18, 9, 30, tzinfo=timezone(timedelta(hours=1)))

    (spond,) = await client.async_get_sponds(
        min_end=start, max_start=start + timedelta(days=14), max_events=20
    )

    assert spond.id == "S-1"
    (call,) = calls
    assert call["headers"]["Authorization"] == "Bearer token-1"
    assert call["query"] == {
        "includeComments": "false",
        "addProfileInfo": "false",
        "scheduled": "false",
        "order": "asc",
        "max": "20",
        "minEndTimestamp": "2026-12-18T08:30:00.000Z",
        "maxStartTimestamp": "2027-01-01T08:30:00.000Z",
    }


async def test_get_sponds_from_now(
    aresponses: ResponsesMockServer, client: SpondClient
) -> None:
    """Without a start, events are requested from now on."""
    calls = add(aresponses, "sponds", json_handler([]))
    before = datetime.now(UTC).replace(microsecond=0)

    assert await client.async_get_sponds(include_scheduled=True) == []

    query = calls[0]["query"]
    assert query["scheduled"] == "true"
    assert "maxStartTimestamp" not in query
    sent = datetime.fromisoformat(query["minEndTimestamp"])
    assert before <= sent <= datetime.now(UTC)


async def test_get_spond(aresponses: ResponsesMockServer, client: SpondClient) -> None:
    """One event is requested by ID."""
    calls = add(aresponses, "sponds/S-1", json_handler(SPOND))

    spond = await client.async_get_spond("S-1")

    assert spond.heading == "Training"
    assert calls[0]["query"] == {"includeComments": "false", "addProfileInfo": "false"}


async def test_get_groups(aresponses: ResponsesMockServer, client: SpondClient) -> None:
    """Groups keep their name and club, not their members."""
    group = {
        "id": "G-1",
        "name": "JO11-1",
        "clubName": "VRC",
        "members": [{"id": "M-1", "firstName": "Sam", "email": "sam@example.com"}],
    }
    add(aresponses, "groups", json_handler([group]))

    (item,) = await client.async_get_groups()

    assert (item.id, item.name, item.club_name) == ("G-1", "JO11-1", "VRC")
    assert set(item.raw_data) == {"id", "name", "clubName"}


async def test_get_posts(aresponses: ResponsesMockServer, client: SpondClient) -> None:
    """Posts keep their text and media, not their comments or who wrote them."""
    post = {
        "id": "P-1",
        "type": "PLAIN",
        "timestamp": "2026-12-17T18:00:00.000Z",
        "ownerId": "M-9",
        "groupId": "G-1",
        "title": "Kersttraining",
        "body": "Neem een muts mee",
        "unread": True,
        "media": [{"type": "IMAGE", "url": "https://img.example.com/1.jpg", "x": 1}],
        "comments": [{"fromProfileId": "M-8", "text": "Top"}],
        "reactions": {"M-7": "👍"},
    }

    async def posts(request: web.Request) -> web.StreamResponse:
        if request.query.get("type") != "PLAIN":
            return web.Response(status=400)
        return web.json_response([post, "invalid"])

    calls = add(aresponses, "posts", posts)

    (item,) = await client.async_get_posts()

    assert calls[0]["query"] == {
        "type": "PLAIN",
        "includeComments": "false",
        "includeReadStatus": "true",
        "max": "20",
    }
    assert set(item.raw_data) == {
        "id",
        "type",
        "timestamp",
        "groupId",
        "title",
        "body",
        "unread",
        "media",
    }
    assert (item.id, item.type, item.group_id, item.spond_id) == (
        "P-1",
        "PLAIN",
        "G-1",
        None,
    )
    assert (item.title, item.body, item.unread) == (
        "Kersttraining",
        "Neem een muts mee",
        True,
    )
    assert item.timestamp == datetime(2026, 12, 17, 18, tzinfo=UTC)
    [media] = item.media
    assert (media.type, media.url, media.thumbnail_url) == (
        "IMAGE",
        "https://img.example.com/1.jpg",
        None,
    )


async def test_get_updates(
    aresponses: ResponsesMockServer, client: SpondClient
) -> None:
    """Notifications are returned without the profile they belong to."""
    update = {
        "id": "A-1",
        "type": "cancelled_spond",
        "profileId": "P-1",
        "spondId": "S-1",
        "groupId": "G-TEAM",
        "text": "Training gaat niet door",
        "timestamp": "2026-12-18T08:00:00Z",
        "read": False,
    }
    calls = add(aresponses, "activities/summary", json_handler([update]))

    (item,) = await client.async_get_updates()

    assert calls[0]["query"] == {"lang": "nl"}
    assert (item.id, item.type, item.spond_id, item.group_id) == (
        "A-1",
        "cancelled_spond",
        "S-1",
        "G-TEAM",
    )
    assert (item.text, item.timestamp, item.read) == (
        "Training gaat niet door",
        datetime(2026, 12, 18, 8, 0, tzinfo=UTC),
        False,
    )
    assert "profileId" not in item.raw_data


@pytest.mark.parametrize(
    ("path", "call"),
    [
        ("sponds", lambda c: c.async_get_sponds()),
        ("activities/summary", lambda c: c.async_get_updates()),
        ("sponds/S-1", lambda c: c.async_get_spond("S-1")),
    ],
)
async def test_unexpected_response(
    aresponses: ResponsesMockServer, client: SpondClient, path: str, call: Any
) -> None:
    """An answer of the wrong shape is a connection error."""
    add(aresponses, path, json_handler({} if path != "sponds/S-1" else []))

    with pytest.raises(PortalConnectionError):
        await call(client)


@pytest.mark.parametrize(
    ("accepted", "status"), [(True, "accepted"), (False, "declined")]
)
async def test_respond(
    aresponses: ResponsesMockServer,
    client: SpondClient,
    accepted: bool,
    status: str,
) -> None:
    """A response is sent for the child and its new status returned."""
    answer = {
        "acceptedIds": [OTHER] + ([CHILD] if accepted else []),
        "declinedIds": [] if accepted else [CHILD],
        "unansweredIds": [],
        "waitinglistIds": [],
        "unconfirmedIds": [],
        "votes": {},
    }
    calls = add(
        aresponses,
        f"sponds/S-1/responses/{CHILD}",
        json_handler(answer),
        method="PUT",
    )

    result = await client.async_respond(Spond.from_api(SPOND), CHILD, accepted=accepted)

    assert result == ResponseStatus(status)
    assert calls[0]["json"] == {"accepted": accepted}


async def test_respond_without_content(
    aresponses: ResponsesMockServer, client: SpondClient
) -> None:
    """An answer without content returns None."""
    add(aresponses, f"sponds/S-1/responses/{CHILD}", text_handler(""), method="PUT")

    assert (
        await client.async_respond(Spond.from_api(SPOND), CHILD, accepted=True) is None
    )


@pytest.mark.parametrize(
    ("spond", "member", "match"),
    [
        (SPOND, OTHER, "does not answer for"),
        ({**SPOND, "id": None}, CHILD, "no ID"),
    ],
)
async def test_respond_invalid(
    client: SpondClient, spond: dict[str, Any], member: str, match: str
) -> None:
    """A member the user does not answer for is refused before sending."""
    with pytest.raises(ValueError, match=match):
        await client.async_respond(Spond.from_api(spond), member, accepted=True)


async def test_respond_refused(
    aresponses: ResponsesMockServer, client: SpondClient
) -> None:
    """A refused response raises with its status."""
    add(
        aresponses,
        f"sponds/S-1/responses/{CHILD}",
        json_handler({}, status=409),
        method="PUT",
    )

    with pytest.raises(PortalApiError) as err:
        await client.async_respond(Spond.from_api(SPOND), CHILD, accepted=False)

    assert err.value.status == 409


async def test_respond_not_retried(
    aresponses: ResponsesMockServer, client: SpondClient
) -> None:
    """A server error is not retried: the response may have been saved."""
    calls = add(
        aresponses,
        f"sponds/S-1/responses/{CHILD}",
        json_handler({}, status=502),
        method="PUT",
        repeat=2,
    )

    with pytest.raises(PortalConnectionError):
        await client.async_respond(Spond.from_api(SPOND), CHILD, accepted=True)

    assert len(calls) == 1
