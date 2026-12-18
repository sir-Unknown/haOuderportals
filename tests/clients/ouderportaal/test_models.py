"""Tests of the models with missing or malformed fields."""

from __future__ import annotations

from custom_components.ouderportalen.clients.ouderportaal import (
    AlbumDetails,
    Child,
    LogbookDetails,
    Newsletter,
    OtherParent,
    Parent,
    Photo,
    TimelineCard,
)


def test_missing_fields() -> None:
    child = Child({})
    assert child.id is None
    assert child.birth_date is None
    assert child.can_read_journal is None
    assert child.thumb_url is None
    assert child.groups == []
    assert Parent({}).other_parents == []
    assert OtherParent({}).child_ids == []
    card = TimelineCard({})
    assert card.journal is None
    assert card.photos == []
    details = LogbookDetails({})
    assert details.summary.hash is None
    assert details.messages == []
    assert AlbumDetails({}).photos == []
    assert Photo({}).is_video is False
    assert Newsletter({"fullSource": None}).full_source is None


def test_malformed_fields() -> None:
    child = Child(
        {
            "id": 1,
            "birthDate": True,
            "canReadJournal": "yes",
            "avatars": [],
            "groups": [{"id": "g1"}, "oops"],
        }
    )
    assert child.id is None
    assert child.birth_date is None
    assert child.can_read_journal is None
    assert child.thumb_url is None
    assert [group.id for group in child.groups] == ["g1"]
    assert OtherParent({"childIds": ["c1", 2]}).child_ids == ["c1"]
    assert Parent({"otherParents": {}}).other_parents == []
    assert OtherParent({"childIds": "c1"}).child_ids == []
