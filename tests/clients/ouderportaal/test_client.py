"""Tests of the client, with synthetic data."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from aiohttp import web
from aresponses import ResponsesMockServer
import pytest

from custom_components.ouderportalen.clients.errors import PortalConnectionError
from custom_components.ouderportalen.clients.ouderportaal import OuderportaalClient
from custom_components.ouderportalen.clients.times import from_millis

from .conftest import add_api, add_auth, envelope, json_handler, token_handler

# 2025-12-06 05:46:40 UTC, a moment the portal sends as epoch milliseconds.
MOMENT = datetime(2025, 12, 6, 5, 46, 40, tzinfo=UTC)

MEDIA_HOST = "media.example.com"
CHILD_SUMMARY: dict[str, Any] = {"id": "c1", "firstName": "Sam", "lastName": "Test"}
PHOTO: dict[str, Any] = {
    "id": "ph1",
    "description": "Playing",
    "date": 1_765_000_000_000,
    "mediaType": "IMAGE",
    "thumbUrl": "https://example.com/t.jpg",
    "mediumUrl": "https://example.com/m.jpg",
    "fullSizeUrl": "https://example.com/f.jpg",
}
GROUP: dict[str, Any] = {
    "id": "g1",
    "name": "Group A",
    "phoneNumber": "0100000000",
    "childGroupType": "KDV",
    "location": {"id": "l1", "name": "Location A"},
}
CONVERSATION: dict[str, Any] = {
    "logMessageMessageId": "hash1",
    "logMessageIds": ["m1"],
    "subject": "Hello",
    "message": "Text",
    "lastWritten": "Teacher",
    "type": "to_parent_message",
    "date": 1_765_000_000_000,
    "childFirstName": "Sam",
    "unread": True,
    "children": [CHILD_SUMMARY],
}


@pytest.fixture(autouse=True)
def _login(aresponses: ResponsesMockServer) -> None:
    add_auth(aresponses, "login", token_handler())


async def test_parent(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    payload = {
        "id": "p1",
        "fullname": "Alex Test",
        "firstName": "Alex",
        "username": "parent@example.com",
        "emailAddress": "parent@example.com",
        "language": "nl",
        "timeZoneId": "Europe/Amsterdam",
        "otherParents": [
            {
                "id": "p2",
                "fullName": "Kim Test",
                "hasActiveAccount": True,
                "childIds": ["c1"],
            }
        ],
    }
    add_api(aresponses, "/parent", json_handler(envelope(payload)))

    parent = await client.async_get_parent()

    assert parent.id == "p1"
    assert parent.fullname == "Alex Test"
    assert parent.first_name == "Alex"
    assert parent.username == "parent@example.com"
    assert parent.email_address == "parent@example.com"
    assert parent.language == "nl"
    assert parent.time_zone_id == "Europe/Amsterdam"
    other = parent.other_parents[0]
    assert (other.id, other.full_name, other.has_active_account, other.child_ids) == (
        "p2",
        "Kim Test",
        True,
        ["c1"],
    )


async def test_children(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    child = {
        "id": "c1",
        "fullname": "Sam Test",
        "firstName": "Sam",
        "lastName": "Test",
        "birthDate": 1_600_000_000_000,
        "schoolId": "s1",
        "canReadJournal": True,
        "avatars": {"thumbUrl": "https://example.com/a.jpg"},
        "groups": [GROUP],
        "activeGroups": [GROUP],
    }
    add_api(
        aresponses, "/children", json_handler(envelope({"activeChildren": [child]}))
    )

    [result] = await client.async_get_children()

    assert result.id == "c1"
    assert result.fullname == "Sam Test"
    assert result.first_name == "Sam"
    assert result.last_name == "Test"
    assert result.birth_date == date(2020, 9, 13)
    assert result.school_id == "s1"
    assert result.can_read_journal is True
    assert result.thumb_url == "https://example.com/a.jpg"
    group = result.active_groups[0]
    assert (group.id, group.name, group.phone_number, group.child_group_type) == (
        "g1",
        "Group A",
        "0100000000",
        "KDV",
    )
    assert group.location.name == "Location A"
    assert result.groups[0].location.id == "l1"


async def test_locations(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    location = {
        "id": "l1",
        "name": "Location A",
        "tel": "0100000000",
        "address": {
            "street": "Street",
            "housenumber": "1",
            "postalCode": "1234 AB",
            "city": "Town",
        },
        "childGroups": [GROUP],
    }
    add_api(
        aresponses,
        "/location/locations",
        json_handler(envelope({"locations": [location]})),
    )

    [result] = await client.async_get_locations()

    assert (result.id, result.name, result.tel) == ("l1", "Location A", "0100000000")
    address = result.address
    assert (address.street, address.housenumber, address.postal_code, address.city) == (
        "Street",
        "1",
        "1234 AB",
        "Town",
    )
    assert result.child_groups[0].id == "g1"


async def test_notifications(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    payload = {"nrOfNewMessages": 2, "nrOfNewNewsItems": None, "nrOfNewNewsletters": 1}
    add_api(aresponses, "/notification/notifications", json_handler(envelope(payload)))

    result = await client.async_get_notifications()

    assert result.nr_of_new_messages == 2
    assert result.nr_of_new_news_items is None
    assert result.nr_of_new_newsletters == 1


async def test_timeline(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    cards = [
        {"type": "photo", "date": 1, "children": [CHILD_SUMMARY], "photos": [PHOTO]},
        {
            "type": "journal",
            "date": 2,
            "journal": {
                "journalId": "j1",
                "date": 2,
                "childId": "c1",
                "writtenByName": "Teacher",
                "content": "<p>Fun day</p>",
                "isNew": True,
            },
        },
    ]
    add_api(aresponses, "/timeline/cards/v2/10", json_handler(cards))

    photo_card, journal_card = await client.async_get_timeline(10)

    assert (photo_card.type, photo_card.date) == ("photo", from_millis(1))
    assert photo_card.journal is None
    child = photo_card.children[0]
    assert (child.id, child.first_name, child.last_name) == ("c1", "Sam", "Test")
    photo = photo_card.photos[0]
    assert (photo.id, photo.description, photo.date, photo.media_type) == (
        "ph1",
        "Playing",
        MOMENT,
        "IMAGE",
    )
    assert (photo.thumb_url, photo.medium_url, photo.full_size_url) == (
        "https://example.com/t.jpg",
        "https://example.com/m.jpg",
        "https://example.com/f.jpg",
    )
    journal = journal_card.journal
    assert journal is not None
    assert (journal.journal_id, journal.date, journal.child_id) == (
        "j1",
        from_millis(2),
        "c1",
    )
    assert (journal.written_by_name, journal.content, journal.is_new) == (
        "Teacher",
        "<p>Fun day</p>",
        True,
    )


async def test_logbook(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    calls = add_api(aresponses, "/logbook/overview", json_handler([CONVERSATION]))

    [result] = await client.async_get_logbook(date(2026, 12, 1), date(2026, 12, 31))

    assert calls[0]["query"] == {"from": "20261201", "to": "20261231"}
    assert result.hash == "hash1"
    assert result.log_message_ids == ["m1"]
    assert (result.subject, result.message, result.last_written) == (
        "Hello",
        "Text",
        "Teacher",
    )
    assert (result.type, result.date, result.child_first_name, result.unread) == (
        "to_parent_message",
        MOMENT,
        "Sam",
        True,
    )
    assert result.children[0].id == "c1"


async def test_logbook_details(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    message = {
        "logMessageId": "m1",
        "subject": "Hello",
        "message": "Text",
        "writtenBy": "Teacher",
        "type": "to_parent_message",
        "status": "read",
        "date": 3,
        "childId": "c1",
        "photos": [PHOTO],
        "attachmentContentItems": [
            {
                "resourceItemId": "r1",
                "fileName": "brief.pdf",
                "size": "12 KB",
                "contentType": "application/pdf",
                "awsUrl": "https://example.com/brief.pdf?sig=1",
            }
        ],
    }
    payload = {"summary": CONVERSATION, "messages": [message]}
    add_api(aresponses, "/logbook/details/hash1/summary/true", json_handler(payload))

    result = await client.async_get_logbook_details("hash1")

    assert result.summary.hash == "hash1"
    entry = result.messages[0]
    assert (entry.log_message_id, entry.subject, entry.message, entry.written_by) == (
        "m1",
        "Hello",
        "Text",
        "Teacher",
    )
    assert (entry.type, entry.status, entry.date, entry.child_id) == (
        "to_parent_message",
        "read",
        from_millis(3),
        "c1",
    )
    (attachment,) = entry.attachments
    assert (attachment.resource_item_id, attachment.file_name, attachment.size) == (
        "r1",
        "brief.pdf",
        "12 KB",
    )
    assert attachment.content_type == "application/pdf"
    assert attachment.url == "https://example.com/brief.pdf?sig=1"
    assert [photo.id for photo in entry.photos] == ["ph1"]


async def test_calendar(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    part = {
        "startTime": 10,
        "endTime": 20,
        "attend": True,
        "bookingType": "PLANNED",
        "bookingStatus": None,
        "absentType": None,
        "extraInfo": "",
    }
    day = {
        "date": 5,
        "dayOfMonth": 1,
        "dayType": "NORMAL",
        "title": None,
        "children": [
            {
                "child": CHILD_SUMMARY,
                "combinedPlanningParts": [{"planningParts": [part, part]}],
            }
        ],
    }
    add_api(
        aresponses,
        "/calendar/20261201/until/20261207",
        json_handler(envelope({"days": [day]})),
    )

    [result] = await client.async_get_calendar(date(2026, 12, 1), date(2026, 12, 7))

    assert (result.date, result.day_of_month, result.day_type, result.title) == (
        date(1970, 1, 1),
        1,
        "NORMAL",
        None,
    )
    child = result.children[0]
    assert child.child.first_name == "Sam"
    assert len(child.planning_parts) == 2
    planned = child.planning_parts[0]
    assert (planned.start_time, planned.end_time, planned.attend) == (
        from_millis(10),
        from_millis(20),
        True,
    )
    assert (planned.booking_type, planned.booking_status, planned.absent_type) == (
        "PLANNED",
        None,
        None,
    )
    assert planned.extra_info == ""


async def test_bookings(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    booking = {
        "bookingId": "b1",
        "requestType": "EXTRA",
        "bookingType": "EXTRA_DAY",
        "status": "APPROVED",
        "absentType": None,
        "requestDateTime": 1,
        "startDate": 2,
        "endDate": 3,
        "description": "Extra day",
        "child": CHILD_SUMMARY,
    }
    calls = add_api(
        aresponses,
        "/booking/parent/overview",
        json_handler({**envelope([booking]), "availableCareTypes": ["KDV"]}),
    )

    [result] = await client.async_get_bookings(1)

    assert calls[0]["query"] == {"index": "1"}
    assert (result.booking_id, result.request_type, result.booking_type) == (
        "b1",
        "EXTRA",
        "EXTRA_DAY",
    )
    assert (result.status, result.absent_type, result.description) == (
        "APPROVED",
        None,
        "Extra day",
    )
    assert (result.request_date_time, result.start_date, result.end_date) == (
        from_millis(1),
        from_millis(2),
        from_millis(3),
    )
    assert result.child.id == "c1"


async def test_albums(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    albums = [
        {
            "id": "a1",
            "name": "Album",
            "type": "CHILD",
            "child": CHILD_SUMMARY,
            "coverPhoto": PHOTO,
        },
        {"id": "a2"},
    ]
    add_api(aresponses, "/v2/albums/overview", json_handler(albums))

    first, second = await client.async_get_albums()

    assert (first.id, first.name, first.type) == ("a1", "Album", "CHILD")
    assert first.child.first_name == "Sam"
    assert first.cover_photo is not None
    assert first.cover_photo.id == "ph1"
    assert second.cover_photo is None
    assert second.child.id is None


async def test_album(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    video = PHOTO | {"id": "v1", "mediaType": "video"}
    payload = {
        "id": "a1",
        "name": "Sam",
        "type": "child",
        "child": CHILD_SUMMARY,
        "coverPhoto": PHOTO,
        "photos": [PHOTO, video, "oops"],
        "photoCount": None,
    }
    calls = add_api(aresponses, "/children/c1/album", json_handler(payload))

    result = await client.async_get_album("c1", index=40, nr_of_photos=20)

    assert calls[0]["query"] == {"index": "40", "nrOfPhotos": "20"}
    assert (result.id, result.name, result.child.id) == ("a1", "Sam", "c1")
    assert [(p.id, p.is_video) for p in result.photos] == [
        ("ph1", False),
        ("v1", True),
    ]


async def test_album_default_page(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    calls = add_api(aresponses, "/children/c1/album", json_handler(envelope({})))

    result = await client.async_get_album("c1")

    assert calls[0]["query"] == {"index": "0", "nrOfPhotos": "40"}
    assert result.photos == []


async def test_newsletters(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    payload = {
        "moreItems": False,
        "newsletterItems": [
            {
                "generatedHtmlNewsLetterId": "n1",
                "sendDate": 1_765_000_000_000,
                "mailSubject": "December",
                "contentSnippet": "Happy holidays",
                "fullSource": None,
                "newsLetterType": "newsletter",
                "unread": True,
            }
        ],
    }
    calls = add_api(aresponses, "/newsletter", json_handler(envelope(payload)))

    result = await client.async_get_newsletters(date(2026, 11, 1), date(2026, 12, 31))

    assert calls[0]["query"] == {"from": "20261101", "to": "20261231"}
    assert result.more_items is False
    [item] = result.items
    assert (item.id, item.send_date, item.mail_subject) == (
        "n1",
        MOMENT,
        "December",
    )
    assert (item.content_snippet, item.news_letter_type, item.unread) == (
        "Happy holidays",
        "newsletter",
        True,
    )


async def test_newsletter(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    payload = {
        "generatedHtmlNewsLetterId": "n1",
        "sendDate": 1_765_000_000_000,
        "mailSubject": "December",
        "contentSnippet": "Happy holidays",
        "fullSource": "<html><body><p>Happy holidays</p></body></html>",
        "newsLetterType": "servicemessage",
        "unread": True,
    }
    add_api(aresponses, "/newsletter/generated/n1", json_handler(envelope(payload)))

    result = await client.async_get_newsletter("n1")

    assert (result.id, result.mail_subject) == ("n1", "December")
    assert result.full_source == "<html><body><p>Happy holidays</p></body></html>"


async def test_download_media(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """Media is downloaded with the signed URL as is and without a token."""
    requests: list[web.Request] = []

    async def handler(request: web.Request) -> web.StreamResponse:
        requests.append(request)
        return web.Response(body=b"photo", content_type="image/jpeg")

    path = "/tenant/resourceitem/1/2/3/photo.jpg"
    query = "Expires=4102444800&Signature=a~b-c_d%3D%3D&Key-Pair-Id=KTEST"
    aresponses.add(MEDIA_HOST, path, "GET", handler, match_querystring=False)

    content = await client.async_download_media(f"https://{MEDIA_HOST}{path}?{query}")

    assert content == b"photo"
    [request] = requests
    assert request.raw_path == f"{path}?{query}"
    assert "Authorization" not in request.headers


async def test_open_media(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A video is streamed in chunks, with its type and size."""
    video = bytes(range(256)) * 1000

    async def handler(_request: web.Request) -> web.StreamResponse:
        return web.Response(body=video, content_type="video/mp4")

    aresponses.add(MEDIA_HOST, "/video.mp4", "GET", handler)

    async with client.async_open_media(f"https://{MEDIA_HOST}/video.mp4") as stream:
        assert stream.content_type == "video/mp4"
        assert stream.content_length == len(video)
        chunks = [chunk async for chunk in stream.iter_chunks(chunk_size=65536)]

    assert b"".join(chunks) == video
    assert all(len(chunk) <= 65536 for chunk in chunks)


async def test_open_media_keeps_caller_errors(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """An error raised while handling the stream is not turned into an API error."""
    aresponses.add(MEDIA_HOST, "/photo.jpg", "GET", json_handler({}))

    with pytest.raises(ValueError, match="caller"):
        async with client.async_open_media(f"https://{MEDIA_HOST}/photo.jpg"):
            raise ValueError("caller")


async def _truncated(request: web.Request) -> web.StreamResponse:
    """Promise 1000 bytes, send 10 and close the connection."""
    response = web.StreamResponse(headers={"Content-Length": "1000"})
    await response.prepare(request)
    await response.write(b"0123456789")
    assert request.transport is not None
    request.transport.close()
    return response


async def test_truncated_download(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A download that breaks off is a connection error."""
    aresponses.add(MEDIA_HOST, "/photo.jpg", "GET", _truncated)

    with pytest.raises(PortalConnectionError, match="Error downloading"):
        await client.async_download_media(f"https://{MEDIA_HOST}/photo.jpg")


async def test_truncated_stream(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """A stream that breaks off is a connection error."""
    aresponses.add(MEDIA_HOST, "/video.mp4", "GET", _truncated)

    async with client.async_open_media(f"https://{MEDIA_HOST}/video.mp4") as stream:
        with pytest.raises(PortalConnectionError, match="Error downloading"):
            async for _chunk in stream.iter_chunks():
                pass


async def test_download_media_expired(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    """An expired signature is a connection error."""
    aresponses.add(MEDIA_HOST, "/photo.jpg", "GET", json_handler({}, status=403))

    with pytest.raises(PortalConnectionError, match="403"):
        await client.async_download_media(f"https://{MEDIA_HOST}/photo.jpg")


async def test_unexpected_object(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    add_api(aresponses, "/parent", json_handler(envelope([])))

    with pytest.raises(PortalConnectionError):
        await client.async_get_parent()


async def test_unexpected_list(
    aresponses: ResponsesMockServer, client: OuderportaalClient
) -> None:
    add_api(aresponses, "/v2/albums/overview", json_handler({"oops": 1}))

    with pytest.raises(PortalConnectionError):
        await client.async_get_albums()
