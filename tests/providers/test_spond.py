"""Tests of the Spond provider."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from custom_components.ouderportals.clients.spond import (
    ResponseStatus,
    Spond,
    SpondClient,
    SpondGroup,
    SpondPost,
    SpondUpdate,
)
from custom_components.ouderportals.providers.model import (
    ItemKind,
    MessageKind,
    UnknownItemError,
)
from custom_components.ouderportals.providers.spond import SpondProvider

from .conftest import NOW, session, stub_client

CHILD = "M-CHILD"


def _spond(spond_id: str, start: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": spond_id,
        "heading": "Training",
        "startTimestamp": start,
        "behalfOfIds": [CHILD],
        "recipients": {
            "group": {
                "name": "JO11-1",
                "members": [
                    {"id": CHILD, "firstName": "Sam", "email": "sam@example.com"},
                    {"id": "M-OTHER", "firstName": "Ander"},
                ],
            }
        },
        "responses": {"acceptedIds": [CHILD], "declinedIds": [], "unansweredIds": []},
        **extra,
    }


MATCH = _spond(
    "S-2",
    "2026-12-20T10:00:00Z",
    heading="Wedstrijd",
    endTimestamp="2026-12-20T11:30:00Z",
    matchEvent=True,
    matchInfo={"type": "AWAY", "teamName": "JO11-1", "opponentName": "VV Anders"},
    location={"feature": "Sportpark", "address": "Laan 2", "locality": "Dorp"},
    tasks={
        "assignedTasks": [
            {"id": "T-1", "name": "Rijden", "unanswered": [CHILD]},
            {"id": "T-2", "name": "Fruit", "accepted": [{"id": "M-OTHER"}]},
        ]
    },
)
TRAINING = _spond(
    "S-1",
    "2026-12-19T09:00:00Z",
    endTimestamp="2026-12-19T10:00:00Z",
    cancelled=True,
    cancelledReason="Veld bevroren",
)
UPDATE = {
    "id": "U-1",
    "type": "cancelled_spond",
    "spondId": "S-1",
    "text": "Training afgelast",
    "timestamp": "2026-12-18T12:00:00Z",
    "read": False,
}


def _provider(**results: Any) -> tuple[SpondProvider, Any]:
    provider = SpondProvider(
        session(), {"username": " Ouder@Example.com ", "password": "pw"}
    )
    defaults: dict[str, Any] = {
        "async_get_sponds": [Spond.from_api(MATCH), Spond.from_api(TRAINING)],
        "async_get_updates": [SpondUpdate.from_api(UPDATE)],
        "async_get_groups": [],
        "async_get_posts": [],
    }
    return provider, stub_client(provider, SpondClient, **(defaults | results))


@pytest.mark.parametrize(
    ("groups", "title"),
    [
        (
            [
                {"id": "G-1", "name": "JO11-1", "clubName": "VRC"},
                {"id": "G-2", "name": "JO11-2", "clubName": "VRC"},
                {"id": "G-3", "name": "Zwemclub"},
                {"id": "G-4", "name": " "},
            ],
            "VRC, Zwemclub",
        ),
        ([], "Spond"),
    ],
)
async def test_login(
    monkeypatch: pytest.MonkeyPatch, groups: list[dict[str, str]], title: str
) -> None:
    """The account is the e-mail address, named after its clubs or groups.

    A code is passed to the sign-in.
    """
    provider, _ = _provider(
        async_get_groups=[SpondGroup.from_api(group) for group in groups]
    )
    codes: list[str | None] = []

    async def login(code: str | None = None) -> None:
        codes.append(code)

    monkeypatch.setattr(provider._auth, "async_login", login)

    account = await provider.async_login("1234")

    assert (account.id, account.title) == ("ouder@example.com", title)
    assert codes == ["1234"]


async def test_update() -> None:
    """Activities of the own members, earliest first, and the notifications."""
    provider, client = _provider()

    snapshot = await provider.async_update(NOW)

    kwargs = client.async_get_sponds.await_args.kwargs
    assert kwargs["min_end"] < NOW < kwargs["max_start"]
    # Only the members the user answers for, without other fields.
    assert [(c.id, c.name) for c in snapshot.children] == [(CHILD, "Sam")]
    training, match = snapshot.agenda
    assert (training.uid, training.kind, training.cancelled) == (
        "spond-S-1",
        ItemKind.ACTIVITY,
        True,
    )
    assert training.extra["cancelled_reason"] == "Veld bevroren"
    assert training.extra["match"] is None
    assert (match.summary, match.child_ids, match.location) == (
        "Wedstrijd",
        (CHILD,),
        "Sportpark, Laan 2, Dorp",
    )
    assert (match.start, match.end) == (
        datetime(2026, 12, 20, 10, tzinfo=UTC),
        datetime(2026, 12, 20, 11, 30, tzinfo=UTC),
    )
    assert match.extra["responses"] == {CHILD: "accepted"}
    assert match.extra["match"] == {
        "type": "AWAY",
        "team": "JO11-1",
        "opponent": "VV Anders",
    }
    assert match.extra["tasks"] == ["Rijden"]
    [update] = snapshot.messages
    assert (update.uid, update.kind, update.text, update.unread) == (
        "update-U-1",
        MessageKind.UPDATE,
        "Training afgelast",
        True,
    )
    assert update.extra["activity"] == "spond-S-1"
    assert snapshot.counters == {"unread_updates": 1}


async def test_posts() -> None:
    """Posts of the last 30 days are messages of their group, with their photos."""
    posts: list[dict[str, Any]] = [
        {
            "id": "P-1",
            "timestamp": "2026-12-17T18:00:00.000Z",
            "groupId": "G-1",
            "title": "Kerst",
            "body": "Neem een muts mee",
            "unread": True,
            "media": [{"url": "https://img.example.com/1.jpg"}, {"type": "VIDEO"}],
        },
        {"id": "P-2", "timestamp": "2026-11-01T18:00:00.000Z", "body": "Oud"},
        {"timestamp": "2026-12-17T18:00:00.000Z", "body": "Zonder id"},
    ]
    provider, client = _provider(
        async_get_updates=[],
        async_get_groups=[SpondGroup.from_api({"id": "G-1", "name": "JO11-1"})],
        async_get_posts=[SpondPost.from_api(post) for post in posts],
    )

    snapshot = await provider.async_update(NOW)
    await provider.async_update(NOW)

    [post] = snapshot.messages
    assert (post.uid, post.kind, post.title, post.text) == (
        "post-P-1",
        MessageKind.POST,
        "Kerst",
        "Neem een muts mee",
    )
    assert (post.sender, post.unread) == ("JO11-1", True)
    [photo] = post.attachments
    assert photo.id == "post-P-1/0"
    assert client.async_get_groups.await_count == 1


async def test_activity_without_end_or_id() -> None:
    """Without an end an activity is a moment; without an ID it is skipped."""
    provider, _ = _provider(
        async_get_sponds=[
            Spond.from_api(_spond("S-3", "2026-12-21T09:00:00Z")),
            Spond.from_api({"heading": "Geen ID"}),
        ],
        async_get_updates=[SpondUpdate.from_api({"text": "Geen ID"})],
    )

    snapshot = await provider.async_update(NOW)

    [item] = snapshot.agenda
    assert item.start == item.end
    assert snapshot.messages == ()


async def test_respond() -> None:
    """An activity is answered for a member the user answers for."""
    match = Spond.from_api(MATCH)
    provider, client = _provider(async_get_spond=match)

    await provider.async_respond("spond-S-2", CHILD, accepted=False)

    client.async_get_spond.assert_awaited_once_with("S-2")
    client.async_respond.assert_awaited_once_with(match, CHILD, accepted=False)


@pytest.mark.parametrize("uid", ["S-2", "update-U-1", "spond-"])
async def test_respond_unknown_activity(uid: str) -> None:
    """A UID that is not of an activity is refused before any request."""
    provider, client = _provider()

    with pytest.raises(UnknownItemError):
        await provider.async_respond(uid, CHILD, accepted=True)
    client.async_get_spond.assert_not_awaited()


async def test_respond_for_other_member() -> None:
    """A member the user does not answer for is refused."""
    provider, client = _provider(async_get_spond=Spond.from_api(MATCH))

    with pytest.raises(ValueError, match="not invited"):
        await provider.async_respond("spond-S-2", "M-OTHER", accepted=True)
    client.async_respond.assert_not_awaited()


async def test_report_absence() -> None:
    """Absence declines the activities of the child that are not cancelled."""
    provider, client = _provider(async_respond=ResponseStatus.DECLINED)

    done = await provider.async_report_absence(
        CHILD, date(2026, 12, 19), date(2026, 12, 20), "Ziek"
    )

    assert done == ["spond-S-2"]
    [call] = client.async_respond.await_args_list
    assert call.args[1:] == (CHILD,)
    assert call.kwargs == {"accepted": False}
    kwargs = client.async_get_sponds.await_args.kwargs
    assert kwargs["min_end"].date() == date(2026, 12, 19)
    assert kwargs["max_start"].date() == date(2026, 12, 20)


async def test_report_absence_without_activities() -> None:
    """Without activities of the child in the period, nothing is declined."""
    provider, client = _provider(async_get_sponds=[Spond.from_api(TRAINING)])

    with pytest.raises(ValueError, match="No activities"):
        await provider.async_report_absence(
            CHILD, date(2026, 12, 19), date(2026, 12, 19), None
        )
    client.async_respond.assert_not_awaited()
