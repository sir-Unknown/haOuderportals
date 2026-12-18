"""The provider of sports clubs and teams (Spond)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from aiohttp import ClientSession

from ..clients.spond import Spond, SpondAuth, SpondClient, SpondUpdate
from .model import (
    AGENDA_AHEAD,
    AGENDA_PAST,
    CONF_PASSWORD,
    CONF_TOKEN,
    CONF_USERNAME,
    Account,
    AgendaItem,
    Child,
    ItemKind,
    Message,
    MessageKind,
    Provider,
    Service,
    Snapshot,
    UnknownItemError,
    newest_first,
    sort_agenda,
)


class SpondProvider(Provider):
    """A Spond account of a parent."""

    service = Service.SPOND

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the credentials and the token."""
        super().__init__(session, config)
        self._auth = SpondAuth(
            session,
            username=config.get(CONF_USERNAME),
            password=config.get(CONF_PASSWORD),
            token=config.get(CONF_TOKEN),
        )
        self._client = SpondClient(self._auth)

    @property
    def token(self) -> str | None:
        """Return the refresh token, which renews the day-long access token."""
        return self._auth.token

    async def async_login(self, code: str | None = None) -> Account:
        """Sign in, with the code of two-factor authentication if Spond asked.

        The account is the e-mail address; its title is the club (or group).
        """
        await self._auth.async_login(code)
        username = str(self._config.get(CONF_USERNAME, "")).strip()
        clubs = sorted(
            {
                name
                for group in await self._client.async_get_groups()
                if (name := (group.club_name or group.name or "").strip())
            }
        )
        return Account(id=username.lower(), title=", ".join(clubs) or "Spond")

    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the activities around now and the notifications."""
        sponds = await self._client.async_get_sponds(
            min_end=now - AGENDA_PAST, max_start=now + AGENDA_AHEAD
        )
        updates = await self._client.async_get_updates()
        names: dict[str, str | None] = {}
        for spond in sponds:
            for member_id in spond.behalf_of_ids:
                names.setdefault(member_id, None)
            for member in spond.members:
                if member.id is not None and member.first_name:
                    names[member.id] = member.first_name
        return Snapshot(
            children=tuple(Child(id=key, name=name) for key, name in names.items()),
            agenda=tuple(sort_agenda(item for s in sponds if (item := _activity(s)))),
            messages=tuple(newest_first(m for u in updates if (m := _update(u)))),
            counters={"unread_updates": sum(1 for u in updates if u.read is False)},
        )

    async def async_respond(self, uid: str, child_id: str, *, accepted: bool) -> None:
        """Accept or decline an activity for a child."""
        spond = await self._client.async_get_spond(_spond_id(uid))
        if child_id not in spond.behalf_of_ids:
            msg = "The child is not invited to the activity"
            raise ValueError(msg)
        await self._client.async_respond(spond, child_id, accepted=accepted)

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Decline the activities of a child from `start` to `end`.

        Spond has no reason for declining; `reason` is not sent.
        """
        sponds = await self._client.async_get_sponds(
            min_end=datetime.combine(start, datetime.min.time()).astimezone(),
            max_start=datetime.combine(end, datetime.max.time()).astimezone(),
        )
        declined = []
        for spond in sponds:
            if child_id not in spond.behalf_of_ids or spond.cancelled:
                continue
            await self._client.async_respond(spond, child_id, accepted=False)
            declined.append(f"spond-{spond.id}")
        if not declined:
            msg = "No activities of the child in that period"
            raise ValueError(msg)
        return declined


def _spond_id(uid: str) -> str:
    prefix, _, spond_id = uid.partition("-")
    if prefix != "spond" or not spond_id:
        raise UnknownItemError(uid)
    return spond_id


def _activity(spond: Spond) -> AgendaItem | None:
    start = spond.start_timestamp
    if spond.id is None or start is None:
        return None
    own = set(spond.behalf_of_ids)
    return AgendaItem(
        uid=f"spond-{spond.id}",
        kind=ItemKind.ACTIVITY,
        summary=spond.heading or "Activiteit",
        start=start,
        end=spond.end_timestamp or start,
        child_ids=tuple(spond.behalf_of_ids),
        description=spond.description,
        location=spond.location_text,
        cancelled=bool(spond.cancelled),
        extra={
            "group": spond.group_name,
            "responses": {
                member_id: str(status) if status else None
                for member_id in spond.behalf_of_ids
                for status in (spond.response_of(member_id),)
            },
            "match": {
                "type": spond.match_type,
                "team": spond.team_name,
                "opponent": spond.opponent_name,
            }
            if spond.is_match
            else None,
            "tasks": [task.name for task in spond.tasks if task.assigned_to(own)],
            "cancelled_reason": spond.cancelled_reason,
        },
    )


def _update(update: SpondUpdate) -> Message | None:
    if update.id is None:
        return None
    return Message(
        uid=f"update-{update.id}",
        kind=MessageKind.UPDATE,
        title=update.type,
        text=update.text,
        sent_at=update.timestamp,
        unread=not update.read if update.read is not None else None,
        extra={"activity": f"spond-{update.spond_id}" if update.spond_id else None},
    )
