"""The provider of childcare in the KOVnet Ouderapp."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any

from aiohttp import ClientSession

from ..clients.kovnet import (
    Account as KOVnetAccount,
    Chat,
    ChildContract,
    KOVnetAuth,
    KOVnetClient,
    Message as KOVnetMessage,
    Newsletter,
    Occupation,
    Profile,
    Schedule,
)
from ..clients.media import MediaStream
from ..clients.times import TIME_ZONE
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
    newest_first,
    sort_agenda,
)
from .text import conversation, html_to_text

# The parent account of the e-mail address, when it has several.
CONF_USER_ID = "user_id"


class KOVnetProvider(Provider):
    """A parent account of a childcare organization in KOVnet."""

    service = Service.KOVNET

    def __init__(self, session: ClientSession, config: Mapping[str, Any]) -> None:
        """Initialize with the credentials, the token and the account."""
        super().__init__(session, config)
        self._auth = KOVnetAuth(
            session,
            username=config.get(CONF_USERNAME),
            password=config.get(CONF_PASSWORD),
            token=config.get(CONF_TOKEN),
            user_id=config.get(CONF_USER_ID),
        )
        self._client = KOVnetClient(self._auth)
        # The child of each contract, from the last update.
        self._contract_children: dict[int, str] = {}

    @property
    def token(self) -> str | None:
        """Return the token, valid for about a year."""
        return self._auth.token

    @property
    def entry_data(self) -> dict[str, Any]:
        """Return the token and the chosen parent account."""
        return {CONF_TOKEN: self.token, CONF_USER_ID: self._auth.user_id}

    @property
    def account_choices(self) -> tuple[Account, ...]:
        """Return the parent accounts of the e-mail address, if several."""
        parents = tuple(
            Account(
                id=str(account.user_id),
                title=_organization(account) or str(account.user_id),
            )
            for account in self._auth.accounts
            if account.parent_user and account.user_id is not None
        )
        return parents if len(parents) > 1 else ()

    async def async_select_account(self, account_id: str) -> Account:
        """Switch to another parent account, without signing in again."""
        self._auth.select(int(account_id))
        return await self.async_login()

    async def async_login(self, code: str | None = None) -> Account:
        """Sign in, with the e-mailed code when KOVnet asks for one."""
        if self._auth.token is None or code is not None:
            await self._auth.async_login(code)
        await self._client.async_get_profile()
        user_id = self._auth.user_id
        account = next((a for a in self._auth.accounts if a.user_id == user_id), None)
        username = self._config.get(CONF_USERNAME)
        return Account(
            id=str(user_id if user_id is not None else username),
            title=(_organization(account) if account else None) or "KOVnet",
        )

    async def _async_update(self, now: datetime) -> Snapshot:
        """Read the children, their schedule, messages, chats and newsletters."""
        profile = await self._client.async_get_profile()
        self._contract_children = {
            contract_id: str(child.id)
            for child in profile.children
            if child.id is not None
            for contract_id in child.contract_ids
        }
        agenda = await self._async_agenda(profile, now.astimezone(TIME_ZONE).date())
        chats = await self._client.async_get_chats()
        messages = [
            *(_message(m) for m in await self._client.async_get_messages()),
            *(self._newsletter(n) for n in await self._client.async_get_newsletters()),
            *(self._chat(chat) for chat in chats if chat.last_message is not None),
        ]
        return Snapshot(
            children=tuple(
                Child(id=str(c.id), name=c.firstname)
                for c in profile.children
                if c.id is not None
            ),
            agenda=tuple(sort_agenda(agenda)),
            messages=tuple(newest_first(m for m in messages if m is not None)),
            counters={"unread_chat_messages": sum(c.new_messages or 0 for c in chats)},
        )

    async def async_get_message(self, uid: str) -> Message:
        """Return a message; for a chat, all messages of the chat.

        Opening a chat may mark its messages as read.
        """
        message = await super().async_get_message(uid)
        if message.kind is not MessageKind.CHAT:
            return message
        group_id, contract_id = message.extra["group_id"], message.extra["contract_id"]
        lines = await self._client.async_get_chat_messages(group_id, contract_id)
        attachments = tuple(
            attachment
            for index, line in enumerate(lines)
            if (
                attachment := self._attachment(
                    f"{uid}/{index}",
                    line.photo_url,
                    f"foto-{index + 1}.jpg",
                    "image/jpeg",
                )
            )
        )
        text = conversation((line.date, line.sender_name, line.text) for line in lines)
        return replace(message, text=text or message.text, attachments=attachments)

    def _open_media(self, url: str) -> AbstractAsyncContextManager[MediaStream]:
        return self._client.async_open_media(url)

    async def async_report_absence(
        self, child_id: str, start: date, end: date, reason: str | None
    ) -> list[str]:
        """Sign a child off for its care from `start` to `end`, like the app.

        Each block of care gets its own request, as in the app; blocks that
        are cancelled already are left out. Nothing is sent when the location
        does not allow signing off, or when the period has no care.
        """
        profile = await self._client.async_get_profile()
        child = next((c for c in profile.children if str(c.id) == child_id), None)
        if child is None:
            msg = "Unknown child"
            raise ValueError(msg)
        blocks: list[tuple[ChildContract, date, Occupation]] = []
        for contract in child.contracts:
            if (contract_id := contract.id) is None:
                continue
            for year, month in _months(start, end):
                schedule = await self._client.async_get_schedule(
                    contract_id, year, month
                )
                found = [
                    (workday.date, occupation)
                    for workday in schedule.workdays
                    if workday.date is not None and start <= workday.date <= end
                    for occupation in workday.occupations
                    if occupation.contract_id in (None, contract_id)
                    and not occupation.cancelled
                    and occupation.start_time is not None
                ]
                if found and schedule.absent_request_allowed is False:
                    msg = "The location does not allow signing off in the app"
                    raise ValueError(msg)
                blocks.extend((contract, day, occ) for day, occ in found)
        if not blocks:
            msg = "No care of the child in that period"
            raise ValueError(msg)
        uids = []
        for contract, day, occupation in blocks:
            await self._client.async_report_absence(contract, day, occupation, reason)
            uids.append(f"care-{child_id}-{day}-{occupation.start_time:%H%M}")
        return uids

    async def _async_agenda(self, profile: Profile, today: date) -> list[AgendaItem]:
        """Return the care days and closing days of the months around today.

        A schedule has the closing days of every group of the location; like
        the app, a child gets those of the groups it has care in.
        """
        groups = {g.id: g.name for loc in profile.locations for g in loc.groups}
        first, last = today - AGENDA_PAST, today + AGENDA_AHEAD
        schedules = [
            (child_id, await self._client.async_get_schedule(contract_id, year, month))
            for contract_id, child_id in self._contract_children.items()
            for year, month in _months(first, last)
        ]
        child_groups: dict[str, set[int]] = {}
        for child_id, schedule in schedules:
            child_groups.setdefault(child_id, set()).update(
                occupation.group_id
                for workday in schedule.workdays
                for occupation in workday.occupations
                if occupation.group_id is not None
            )
        items: dict[str, AgendaItem] = {}
        for child_id, schedule in schedules:
            for item in _schedule_items(
                schedule, child_id, groups, child_groups[child_id]
            ):
                if _ends(item) >= first and _starts(item) <= last:
                    items.setdefault(item.uid, item)
        return list(items.values())

    def _newsletter(self, newsletter: Newsletter) -> Message | None:
        if newsletter.id is None:
            return None
        uid = f"newsletter-{newsletter.id}"
        attachment = self._attachment(
            f"{uid}/0",
            newsletter.attachment_url,
            newsletter.attachment_file_name,
            None,
        )
        return Message(
            uid=uid,
            kind=MessageKind.NEWSLETTER,
            title=newsletter.subject,
            text=html_to_text(newsletter.body),
            sent_at=newsletter.sent_at,
            attachments=(attachment,) if attachment else (),
        )

    def _chat(self, chat: Chat) -> Message | None:
        last = chat.last_message
        if last is None or chat.group_id is None or chat.contract_id is None:
            return None
        uid = f"chat-{chat.group_id}-{chat.contract_id}"
        child_id = self._contract_children.get(chat.contract_id)
        return Message(
            uid=uid,
            kind=MessageKind.CHAT,
            title=chat.group_name,
            text=last.text,
            sender=last.sender_name,
            sent_at=last.date,
            child_ids=(child_id,) if child_id else (),
            unread=chat.new_messages > 0 if chat.new_messages is not None else None,
            extra={
                "group_id": chat.group_id,
                "contract_id": chat.contract_id,
                "messages": chat.total_messages,
                "unread_messages": chat.new_messages,
            },
        )


def _organization(account: KOVnetAccount) -> str | None:
    """Return the name of the organization of an account, as KOVnet spells it."""
    if account.organization is None:
        return None
    return (account.organization.name or "").strip() or None


def _message(message: KOVnetMessage) -> Message | None:
    key = message.unique_id or (str(message.id) if message.id is not None else None)
    if key is None:
        return None
    return Message(
        uid=f"message-{key}",
        kind=MessageKind.MESSAGE,
        title=message.title,
        text=html_to_text(message.message),
        sent_at=message.sent_at,
        extra={
            "type": message.type,
            "location": message.location.name if message.location else None,
        },
    )


def _schedule_items(
    schedule: Schedule,
    child_id: str,
    groups: Mapping[int | None, str | None],
    child_groups: set[int],
) -> list[AgendaItem]:
    """Return the care days of a schedule, and the closing days of its groups."""
    items = []
    for workday in schedule.workdays:
        if workday.date is None:
            continue
        for occupation in workday.occupations:
            if occupation.start_time is None:
                continue
            group = groups.get(occupation.group_id)
            items.append(
                AgendaItem(
                    uid=f"care-{child_id}-{workday.date}-{occupation.start_time:%H%M}",
                    kind=ItemKind.CARE,
                    summary=f"Opvang {group}" if group else "Opvang",
                    start=_moment(workday.date, occupation.start_time),
                    end=_moment(workday.date, occupation.end_time or time.max),
                    child_ids=(child_id,),
                    description=occupation.remarks,
                    cancelled=bool(occupation.cancelled),
                    extra={
                        "group": group,
                        "moved": occupation.moved,
                        "authorized": occupation.authorized,
                        "on_waiting_list": occupation.on_waiting_list,
                    },
                )
            )
    for closing in schedule.closings:
        if closing.group_id not in child_groups:
            continue
        for day in closing.dates:
            if day.date is None:
                continue
            whole = day.start_time in (None, time.min) and day.end_time in (
                None,
                time.max,
            )
            items.append(
                AgendaItem(
                    uid=f"closed-{child_id}-{day.date}",
                    kind=ItemKind.CLOSED,
                    summary="Opvang gesloten",
                    start=day.date if whole else _moment(day.date, day.start_time),
                    end=day.date + timedelta(days=1)
                    if whole
                    else _moment(day.date, day.end_time),
                    child_ids=(child_id,),
                    extra={"group": groups.get(closing.group_id)},
                )
            )
    return items


def _moment(day: date, moment: time | None) -> datetime:
    """Return a local time of a day; `time.max`, `24:00`, is the next midnight."""
    if moment is None or moment == time.max:
        return datetime.combine(day + timedelta(days=1), time.min, TIME_ZONE)
    return datetime.combine(day, moment, TIME_ZONE)


def _months(first: date, last: date) -> list[tuple[int, int]]:
    """Return the (year, month) pairs from `first` to `last`."""
    months = []
    year, month = first.year, first.month
    while (year, month) <= (last.year, last.month):
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _day(value: datetime | date) -> date:
    return value.astimezone(TIME_ZONE).date() if isinstance(value, datetime) else value


def _starts(item: AgendaItem) -> date:
    return _day(item.start)


def _ends(item: AgendaItem) -> date:
    return _day(item.end)
