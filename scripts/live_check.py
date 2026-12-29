"""Check the clients of the portals against your own accounts.

Signs in and calls the methods of one client. Prints only the outcome of each
call, counts and the *structure* of the data (keys and value types): no names,
texts, ids, tokens or URLs, so the output can be shared. Credentials are asked
interactively, so they stay out of the shell history.

    uv run python -m scripts.live_check wescore
    uv run python -m scripts.live_check kovnet
    uv run python -m scripts.live_check ouderportaal --validate
    uv run python -m scripts.live_check socialschools
    uv run python -m scripts.live_check spond

The output is also written to a file, `live-<service>-<time>.out` in the
current directory, or the file given with `--output`.

`--timing` prints the duration of each HTTP request, split into connecting,
waiting for the portal and reading the body, and per call how much time went
to the portal and how much to our own processing. `ouderportaal --timing`
also times the extra day slots that `get_booking_options` reads, for a day
and for a week.

Opening the chat messages of KOVnet may mark them as read. `kovnet --probe`
also checks whether the chat messages take a day. `ouderportaal --validate`
lets the portal check one extra day request; it books nothing.

Nothing is changed on the accounts: only reading calls are made. Logbook
details of ouderportaal are only opened for a conversation that is already
read, because opening an unread one may mark it as read.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import getpass
import json
from pathlib import Path
import re
import sys
import traceback
from typing import Any, TextIO

from aiohttp import ClientSession

from custom_components.ouderportals.clients.errors import (
    PortalVerificationRequiredError,
)
from custom_components.ouderportals.clients.kovnet import (
    KOVnetAuth,
    KOVnetClient,
)
from custom_components.ouderportals.clients.ouderportaal import (
    OuderportaalAuth,
    OuderportaalClient,
)
from custom_components.ouderportals.clients.spond import (
    SpondAuth,
    SpondClient,
)
from custom_components.ouderportals.clients.wescore import (
    WeScoreAuth,
    WeScoreClient,
)
from scripts import socialschools_check, timing

MAX_DEPTH = 8
# A time block of extra care, like `07:00-13:00`: shown, as opening hours.
TIME_RANGE = re.compile(r"\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}")


class _Tee:
    """Write to the terminal and to a file at the same time."""

    def __init__(self, stream: TextIO, file: TextIO) -> None:
        self._stream = stream
        self._file = file

    def write(self, text: str) -> int:
        self._stream.write(text)
        self._file.write(text)
        return len(text)

    def flush(self) -> None:
        self._stream.flush()
        self._file.flush()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)


@contextmanager
def tee_output(path: Path) -> Iterator[None]:
    """Copy everything printed, errors included, to `path`.

    Typed input is not copied: only the prompts are, and passwords are read
    without echo.
    """
    with path.open("w", encoding="utf-8") as file:
        stdout, stderr = sys.stdout, sys.stderr
        sys.stdout = _Tee(stdout, file)
        sys.stderr = _Tee(stderr, file)
        try:
            yield
        finally:
            sys.stdout, sys.stderr = stdout, stderr
            print(f"\nOutput saved to {path}")


def default_output(name: str) -> Path:
    """Return a new file name like `live-wescore-20261218-093000.out`."""
    return Path(f"live-{name}-{datetime.now():%Y%m%d-%H%M%S}.out")


def shape(value: Any, depth: int = 0) -> Any:
    """Return the structure of a JSON value: keys and types, never values."""
    if depth >= MAX_DEPTH:
        return "…"
    if isinstance(value, dict):
        return {key: shape(item, depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        if not value:
            return "list[0]"
        # Merge the keys of all dict items so optional fields show up too.
        if all(isinstance(item, dict) for item in value):
            merged: dict[str, Any] = {}
            for item in value:
                for key, sub in item.items():
                    if key not in merged or merged[key] == "null":
                        merged[key] = shape(sub, depth + 2)
            return [f"list[{len(value)}]", merged]
        return [f"list[{len(value)}]", shape(value[0], depth + 1)]
    if value is None:
        return "null"
    return type(value).__name__


def raw(value: Any) -> Any:
    """Return the `raw_data` of a model, or of each model of a list."""
    if isinstance(value, list):
        return [raw(item) for item in value]
    return getattr(value, "raw_data", value)


class Failed:
    """The result of a call that raised."""


FAILED = Failed()


async def check[T](label: str, call: Awaitable[T], *, show: bool = True) -> T | Failed:
    """Run one call; print its outcome and the structure of its data."""
    mark = timing.TIMER.mark()
    try:
        result = await call
    except Exception as err:
        print(f"\n### {label}: FAILED {type(err).__name__}: {error_text(err)}")
        timing.TIMER.report(mark)
        return FAILED
    count = f" ({len(result)} items)" if isinstance(result, list) else ""
    print(f"\n### {label}: OK{count}")
    timing.TIMER.report(mark)
    if show:
        print(json.dumps(shape(raw(result)), indent=2, ensure_ascii=False))
    return result


def error_text(err: Exception) -> str:
    """Return the message of a library error; other errors by type only."""
    module = type(err).__module__
    if module.startswith("custom_components.ouderportals.clients"):
        return str(err)
    return "-"


def credentials(tenant_prompt: str | None = None) -> tuple[str, str, str]:
    """Ask the tenant (if any), the e-mail address and the password."""
    tenant = input(tenant_prompt).strip() if tenant_prompt else ""
    email = input("E-mail: ").strip()
    return tenant, email, getpass.getpass("Password: ")


# --------------------------------------------------------------------- WeScore


async def check_wescore(session: ClientSession) -> None:
    """Sign in to WeScore and call every method of pyWeScore."""
    school, email, password = credentials("School (subdomain, e.g. 'hofspetters'): ")
    auth = WeScoreAuth(session, school, username=email, password=password)
    client = WeScoreClient(auth)
    if await check("login", auth.async_login(), show=False) is FAILED:
        return

    me = await check("me", client.async_get_me())
    if not isinstance(me, Failed):
        print(f"customer access: {me.has_customer_access}")
    pupils = await check("pupils", client.async_get_pupils())
    if isinstance(pupils, Failed):
        return
    await check(
        "planned lessons",
        client.async_get_planned_lessons(
            weeks=4, pupil_ids=[p.id for p in pupils if p.id]
        ),
    )
    await check("next lesson", client.async_get_next_lesson(weeks=8))
    # The data the write actions need; nothing is changed.
    config = await check("parent app config", client.async_get_parent_app_config())
    lessons = await check(
        "planned lessons (4 weeks)",
        client.async_get_planned_lessons(weeks=4),
        show=False,
    )
    if not isinstance(config, Failed) and not isinstance(lessons, Failed):
        now = datetime.now()
        offered = sum(lesson.can_report_absence(config, now) for lesson in lessons.data)
        known = sum(
            lesson.blocks_parent_cancellation is not None for lesson in lessons.data
        )
        print(
            f"\nlessons: {len(lessons.data)}, sign-off offered: {offered}, "
            f"lesson type flag known: {known}, reasons: {len(config.cancellation_reasons)}"
        )
    for pupil in pupils:
        for course in pupil.pupil_courses[:1]:
            if pupil.id and course.course and course.course.id:
                await check(
                    "course scores",
                    client.async_get_pupil_course_scores(pupil.id, course.course.id),
                )
        providers = pupil.reschedule_providers
        usable = [p for p in providers if p.can_reschedule and p.provider_selector]
        print(f"\nreschedule providers: {len(providers)}, usable: {len(usable)}")
        if pupil.uuid and usable and usable[0].provider_selector:
            await check(
                "available lesson slots",
                client.async_get_available_lesson_slots(
                    pupil.uuid, usable[0].provider_selector
                ),
            )
    await check("logout", auth.async_logout(), show=False)


# ---------------------------------------------------------------------- KOVnet


async def check_kovnet(session: ClientSession) -> None:
    """Sign in to the KOVnet app API and call every method of pyKOVnet."""
    _, email, password = credentials()
    auth = KOVnetAuth(session, username=email, password=password)
    try:
        await auth.async_login()
    except PortalVerificationRequiredError:
        code = input("Code from the e-mail: ").strip()
        if await check("login with code", auth.async_login(code), show=False) is FAILED:
            return
    except Exception as err:
        print(f"\n### login: FAILED {type(err).__name__}: {error_text(err)}")
        return
    print(f"\n### login: OK, accounts: {len(auth.accounts)}")
    print(json.dumps(shape(raw(auth.accounts)), indent=2))
    expires = auth.token_expires_at
    days = (expires.date() - date.today()).days if expires else None
    print(f"token valid for {days} more days")

    client = KOVnetClient(auth)
    profile = await check("profile", client.async_get_profile())
    today = date.today()
    next_month = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
    children = [] if isinstance(profile, Failed) else profile.children
    contract_ids = [cid for child in children for cid in child.contract_ids]
    print(f"\nchildren: {len(children)}, contract ids: {len(contract_ids)}")
    for contract_id in contract_ids:
        for month in (today, next_month):
            schedule = await check(
                "schedule",
                client.async_get_schedule(contract_id, month.year, month.month),
            )
            if not isinstance(schedule, Failed):
                blocks = [b for d in schedule.workdays for b in d.occupations]
                print(
                    f"days: {len(schedule.workdays)}, blocks: {len(blocks)}, "
                    f"with start time: {sum(b.start_time is not None for b in blocks)}, "
                    f"signing off allowed: {schedule.absent_request_allowed}"
                )
        await show_kovnet_timeblocks(auth, profile, contract_id, today)
    messages = await check("messages", client.async_get_messages())
    if not isinstance(messages, Failed):
        print(f"message types: {sorted({m.type or '-' for m in messages})}")
    chats = await check("chats", client.async_get_chats())
    await check("newsletters", client.async_get_newsletters())
    if not isinstance(chats, Failed):
        for chat in chats:
            if chat.group_id is None or chat.contract_id is None:
                continue
            print(
                f"\nchat: total {chat.total_messages}, new {chat.new_messages}, "
                f"for today {chat.group_for_today}, can chat today {chat.can_chat_today}"
            )
            await check(
                "chat messages",
                client.async_get_chat_messages(chat.group_id, chat.contract_id),
            )
        if PROBE and chats:
            await probe_kovnet_chat(auth, chats[0])


async def show_kovnet_timeblocks(
    auth: Any, profile: Any, contract_id: int, today: date
) -> None:
    """Show the time blocks of extra care in the schedule, for booking it.

    Shows the keys of `meta.timeblocks`, whether they are group or location
    IDs, and the blocks when they look like `07:00-13:00`: opening hours.
    """
    path = f"contracts/{contract_id}/schedule"
    params = {"month": str(today.month), "year": str(today.year)}
    data = await auth.request(path, params=params)
    meta = data.get("meta") if isinstance(data, dict) else None
    if not isinstance(meta, dict):
        print("schedule meta: missing")
        return
    print(f"schedule meta keys: {sorted(meta)}")
    blocks = meta.get("timeblocks")
    print(f"timeblocks: {json.dumps(shape(blocks))}")
    if not isinstance(blocks, dict):
        return
    groups = {str(g.id) for loc in profile.locations for g in loc.groups}
    locations = {str(loc.id) for loc in profile.locations}
    for key, value in blocks.items():
        kind = "group" if key in groups else "location" if key in locations else "?"
        items = value if isinstance(value, list) else [value]
        times = [
            item if isinstance(item, str) and TIME_RANGE.fullmatch(item) else "?"
            for item in items
        ]
        print(f"  key is a {kind} id: {times}")


async def probe_kovnet_chat(auth: Any, chat: Any) -> None:
    """Check whether `chats/messages` takes a day, like the day of the last message.

    The chat counters seem to cover only today. Only reads; opening a chat may
    mark its messages as read.
    """
    raw = chat.raw_data
    last = raw.get("last_message") if isinstance(raw.get("last_message"), dict) else {}
    day = str(last.get("date") or "")[:10]
    base = {
        "group_id": str(raw.get("group_id")),
        "contract_id": str(raw.get("contract_id")),
    }
    print(f"\n## probe chat days (last message has a date: {bool(day)})")
    if not day:
        return
    for name in ("date", "day", "on", "from", "since", "start_date"):
        try:
            body = await auth.request("chats/messages", params={**base, name: day})
        except Exception as err:
            print(f"{name}=<day of last message>: {error_text(err)}")
            continue
        count = len(body) if isinstance(body, list) else type(body).__name__
        print(f"{name}=<day of last message>: {count}")


# ---------------------------------------------------------------- Ouderportaal


async def check_ouderportaal(session: ClientSession) -> None:
    """Sign in to an ouderportaal tenant and call every method of pyOuderportaal."""
    tenant, email, password = credentials("Tenant (subdomain of ouderportaal.nl): ")
    auth = OuderportaalAuth(session, tenant, username=email, password=password)
    if await check("login", auth.async_login(), show=False) is FAILED:
        return
    client = OuderportaalClient(auth)
    today = date.today()
    start, end = today - timedelta(days=30), today + timedelta(days=14)

    calls: list[tuple[str, Callable[[], Awaitable[Any]]]] = [
        ("parent", client.async_get_parent),
        ("children", client.async_get_children),
        ("locations", client.async_get_locations),
        ("notifications", client.async_get_notifications),
        ("modules", client.async_get_system_functions),
        (
            "calendar",
            lambda: client.async_get_calendar(today, today + timedelta(days=14)),
        ),
        ("bookings", client.async_get_bookings),
    ]
    for label, call in calls:
        result = await check(label, call(), show=label != "modules")
        if label == "modules" and not isinstance(result, Failed):
            print(f"modules: {sorted(result)}")

    timeline = await check("timeline", client.async_get_timeline())
    albums = await check("albums", client.async_get_albums())
    photos = (
        [] if isinstance(timeline, Failed) else [p for c in timeline for p in c.photos]
    )
    if not isinstance(albums, Failed) and albums and albums[0].child.id:
        album = await check("album page", client.async_get_album(albums[0].child.id))
        if not isinstance(album, Failed):
            photos += album.photos
    print(f"\nphotos: {len(photos)}, videos: {sum(p.is_video for p in photos)}")
    if photos and photos[0].thumb_url:
        url = photos[0].thumb_url

        async def download() -> str:
            async with client.async_open_media(url) as media:
                return f"{media.content_type}, {len(await media.read())} bytes"

        result = await check("media download", download(), show=False)
        if not isinstance(result, Failed):
            print(result)

    newsletters = await check(
        "newsletters", client.async_get_newsletters(start - timedelta(days=60), end)
    )
    items = [] if isinstance(newsletters, Failed) else newsletters.items
    read_letters = [n for n in items if n.unread is False and n.id]
    print(f"\nnewsletters: {len(items)}, already read: {len(read_letters)}")
    if read_letters and read_letters[0].id:
        letter = await check(
            "newsletter", client.async_get_newsletter(read_letters[0].id)
        )
        if not isinstance(letter, Failed):
            html = letter.full_source or ""
            print(
                f"full source: {len(html)} chars, resource links: {html.count('resourceItem')}"
            )
    conversations = await check("logbook", client.async_get_logbook(start, end))
    if isinstance(conversations, Failed):
        conversations = []
    read = [c for c in conversations if c.unread is False and c.hash]
    print(f"\nconversations: {len(conversations)}, already read: {len(read)}")
    if read and read[0].hash:
        await check("logbook details", client.async_get_logbook_details(read[0].hash))
    await check_ouderportaal_writes(client, today)
    await check("logout", auth.async_logout(), show=False)


async def check_ouderportaal_writes(client: Any, today: date) -> None:
    """Read the data the write actions need; with --validate, check one extra day."""
    children = await check(
        "children (for bookings)", client.async_get_children(), show=False
    )
    if isinstance(children, Failed) or not children:
        return
    ids = [child.id for child in children if child.id]
    span = (today + timedelta(days=1), today + timedelta(days=14))
    weekdays = [
        day
        for offset in range(1, 15)
        if (day := today + timedelta(days=offset)).weekday() < 5
    ]
    absence = await check(
        "absence planning", client.async_get_absence_planning(ids, *span)
    )
    if not isinstance(absence, Failed):
        slots = [slot for day in absence for slot in day.slots]
        print(
            f"\nabsence slots: {len(slots)}, reportable: {sum(s.can_report for s in slots)}"
        )
    await compare_absence_days(client, ids, absence, weekdays)

    async def extra_days() -> list[Any]:
        found = await asyncio.gather(
            *(client.async_get_extra_day_slots(ids, day) for day in weekdays)
        )
        return [extra_day for part in found for extra_day in part]

    extra = await check("extra day slots (weekdays, a request per day)", extra_days())
    extra_slots = (
        [] if isinstance(extra, Failed) else [s for d in extra for s in d.slots]
    )
    print(f"\nextra day slots: {len(extra_slots)}")
    if timing.TIMER.enabled:
        await time_ouderportaal_booking(client, ids[0], today)
    if extra_slots:
        await check(
            "extra day costs", client.async_get_extra_day_costs(extra_slots[:1])
        )
        await check(
            "expiry options",
            client.async_get_extra_day_expiry_options(span[0]),
            show=False,
        )
        if VALIDATE:
            # Only validates: the web app sends the same body to /extra/process.
            result = await check(
                "validate extra day", client.async_validate_extra_days(extra_slots[:1])
            )
            if not isinstance(result, Failed):
                print(
                    f"validation messages: {result.has_validation_messages}, "
                    f"{len(result.child_validation_messages)}"
                )


async def compare_absence_days(
    client: Any, ids: list[str], period: Any, weekdays: list[date]
) -> None:
    """Compare the absence planning of a period with that of its days one by one.

    For extra days, the portal answers a period with the slots of one day
    only; this shows whether the absence planning does the same.
    """

    async def per_day() -> list[Any]:
        found = await asyncio.gather(
            *(client.async_get_absence_planning(ids, day, day) for day in weekdays)
        )
        return [absence_day for part in found for absence_day in part]

    days = await check(
        "absence planning (a request per weekday)", per_day(), show=False
    )
    if isinstance(period, Failed) or isinstance(days, Failed):
        return

    def per_day_counts(found: list[Any]) -> dict[str, int]:
        counts = Counter(
            f"{day.date:%m-%d}" if day.date else "-"
            for day in found
            for _slot in day.slots
        )
        return dict(sorted(counts.items()))

    whole, apart = per_day_counts(period), per_day_counts(days)
    print(f"absence slots per day, one request for the period: {whole}")
    print(f"absence slots per day, a request per weekday: {apart}")
    print(f"the same: {whole == apart}")


async def time_ouderportaal_booking(client: Any, child_id: str, today: date) -> None:
    """Time the requests of `get_booking_options` for one child; only reads.

    The provider reads the modules once, then each weekday of the period, at
    the same time. A day and a week are read twice, to see whether the
    portal caches them; a week after the token expired shows what a renewal
    costs. Prints the number of slots of the child per day.
    """
    print("\n## timing of get_booking_options")
    await check("modules", client.async_get_system_functions(), show=False)
    monday = today + timedelta(days=7 - today.weekday())

    async def week(days: int) -> list[date | None]:
        """Return the day of each slot of the child, as the provider reads it."""
        found = await asyncio.gather(
            *(
                client.async_get_extra_day_slots([child_id], monday + timedelta(n))
                for n in range(days)
            )
        )
        return [
            slot.day or day.date
            for part in found
            for day in part
            for slot in day.slots
            if slot.child_id == child_id
        ]

    async def timed(label: str, call: Awaitable[list[date | None]]) -> None:
        result = await check(label, call, show=False)
        if not isinstance(result, Failed):
            counts = Counter(f"{day:%m-%d}" if day else "-" for day in result)
            print(f"  slots per day: {dict(sorted(counts.items()))}")

    for days in (1, 5):
        for attempt in ("first", "again"):
            await timed(f"extra day slots, {days} weekdays, {attempt}", week(days))
    # The provider renews the token when it is older than its lifetime.
    client.auth._expires_at = 0.0
    await timed("extra day slots, 5 weekdays, after the token expired", week(5))


# ----------------------------------------------------------------------- Spond


async def check_spond(session: ClientSession) -> None:
    """Sign in to Spond and call every reading method of the Spond client."""
    _, email, password = credentials()
    auth = SpondAuth(session, username=email, password=password)
    if await check("login", auth.async_login(), show=False) is FAILED:
        return
    expires = auth.token_expires_at
    print(f"token expiry known: {expires is not None}")
    if expires is not None:
        hours = (expires - datetime.now(expires.tzinfo)).total_seconds() / 3600
        print(f"token valid for {hours:.1f} hours")
    client = SpondClient(auth)
    sponds = await check(
        "events (next 30 days, including scheduled)",
        client.async_get_sponds(
            max_start=datetime.now() + timedelta(days=30), include_scheduled=True
        ),
    )
    if not isinstance(sponds, Failed):
        summarize_sponds(sponds)
        if sponds and sponds[0].id:
            await check("one event", client.async_get_spond(sponds[0].id))
    past = await check(
        "events (last 90 days)",
        client.async_get_sponds(min_end=datetime.now() - timedelta(days=90)),
        show=False,
    )
    if not isinstance(past, Failed):
        days = [days_from_now(s.start_timestamp) for s in past]
        print(f"events from 90 days ago: {len(past)}, start in days from now: {days}")
        summarize_sponds(past)
    posts = await check("posts", client.async_get_posts())
    if not isinstance(posts, Failed):
        print(
            f"posts: {len(posts)}, types: {sorted({p.type or '-' for p in posts})}, "
            f"unread: {sum(p.unread is True for p in posts)}, "
            f"with media: {sum(bool(p.media) for p in posts)}, "
            f"media types: {sorted({m.type or '-' for p in posts for m in p.media})}"
        )
    updates = await check("updates", client.async_get_updates())
    if not isinstance(updates, Failed):
        print(f"update types: {sorted({u.type or '-' for u in updates})}")
        for update in updates[:2]:
            if update.spond_id:
                spond = await check(
                    "event of an update", client.async_get_spond(update.spond_id)
                )
                if not isinstance(spond, Failed):
                    print(
                        f"starts in {days_from_now(spond.start_timestamp)} days, "
                        f"cancelled: {spond.cancelled}"
                    )


def summarize_sponds(sponds: list[Any]) -> None:
    """Print counts of events, responses and tasks; no names or texts."""
    own = {member for spond in sponds for member in spond.behalf_of_ids}
    statuses = sorted(
        str(spond.response_of(member))
        for spond in sponds
        for member in spond.behalf_of_ids
    )
    tasks = [task for spond in sponds for task in spond.tasks]
    print(
        f"\nevents: {len(sponds)}, members answered for: {len(own)}, "
        f"responses: {statuses}, cancelled: {sum(bool(s.cancelled) for s in sponds)}, "
        f"matches: {sum(bool(s.is_match) for s in sponds)}, "
        f"types: {sorted({s.type or '-' for s in sponds})}, "
        f"tasks: {len(tasks)}, assigned to own members: "
        f"{sum(task.assigned_to(own) for task in tasks)}, "
        f"location keys: {sorted({k for s in sponds for k in s.location})}"
    )


def days_from_now(moment: datetime | None) -> int | None:
    """Return in how many days a moment is, without showing it."""
    if moment is None:
        return None
    return (moment - datetime.now(moment.tzinfo)).days


# ------------------------------------------------------------------------ main


async def check_socialschools(_session: ClientSession) -> None:
    """Run the checks of the Social Schools client, with its own session."""
    await socialschools_check.main()


CHECKS = {
    "wescore": check_wescore,
    "kovnet": check_kovnet,
    "ouderportaal": check_ouderportaal,
    "socialschools": check_socialschools,
    "spond": check_spond,
}
PROBE = False
VALIDATE = False


async def main() -> None:
    """Parse the arguments and run one check."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    global PROBE, VALIDATE
    parser.add_argument("service", choices=sorted(CHECKS))
    parser.add_argument(
        "--probe",
        action="store_true",
        help="kovnet: check whether chat messages take a day (may mark a chat as read)",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="ouderportaal: validate one extra day request (books nothing)",
    )
    parser.add_argument(
        "--timing",
        action="store_true",
        help="print the duration of each request, and of our own processing",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="file to save the output to (default: live-<service>-<time>.out)",
    )
    args = parser.parse_args()
    PROBE = args.probe
    VALIDATE = args.validate
    timing.TIMER.enabled = args.timing
    with tee_output(args.output or default_output(args.service)):
        try:
            async with timing.TIMER.session() as session:
                await CHECKS[args.service](session)
        except Exception:
            traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())
