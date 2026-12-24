# Ouderportals

Home Assistant integration for the Dutch parent portals of a family: the swim
school (WeScore), childcare (KOVnet and the Konnect ouderportaal), school
(Social Schools) and sports (Spond). It makes their data available in Home
Assistant; what to do with it (like scanning messages for tasks) is up to your
own automations.

## Installation

Requires Home Assistant 2026.12.2 or later; the tests run against that version.

<!-- ha-marketplace:exclude-start -->
[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=sir-Unknown&repository=haOuderportals&category=integration)

Open the link above, or add this repository as a custom repository of type
*Integration* under **Settings → Marketplace**, and install **Ouderportals**.
Or copy `custom_components/ouderportals/` into the `custom_components` folder
of your configuration and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Setup

Add the integration once per account: **Settings → Devices & services → Add
integration → Ouderportals**, then choose the portal. WeScore asks for the
swim school (`<school>` in `<school>.we-score.nl`), the ouderportaal for the
organization (`<name>` in `<name>.ouderportaal.nl`). When the portal sends a
code (KOVnet by e-mail, Spond with two-factor authentication), the flow asks
for it. An e-mail address with several KOVnet parent accounts chooses one; add
the others separately.

Each account is a device named after the organization, like the swim school;
names of children and parents stay out of device names and entity IDs. It
has:

- an **Agenda** calendar: lessons, care days, closing days, school events,
  activities, absences and booked meetings, from a week back to two months
  ahead, including scheduled recurring training sessions returned by Spond;
  cancelled items start with "Afgelast:";
- a **Latest message** sensor: when the newest message was sent, with its
  kind, title, sender, children, the first 1000 characters of its text and its
  attachments as attributes, for dashboards;
- separate **Latest group post** (Social Schools, Spond), **Latest newsletter**
  (Konnect, KOVnet), **Latest personal conversation** (Social Schools inbox,
  Konnect logbook) and **Latest childcare chat** (KOVnet) sensors, with the
  same attributes. Each follows its own category from the last update;
- a sensor per **unread count** the portal keeps (like unread newsletters);
- for WeScore, the **swimming progress** of each child, with the child, course,
  lessons, diplomas, credits and scores as attributes;
- a **Message** event that fires for each new message, newsletter, post or
  update (also those that came in while Home Assistant was stopped), with its
  UID, title, sender, children, the first 1000 characters of its text and its
  attachments. Its state is the time of the last event, so it is *unknown*
  until the first new message arrives: a new account does not fire for the
  messages it already has.

### Actions

Each action takes the account as `config_entry_id`; a child is given by first
name or by the portal's ID.

| Action | What |
| --- | --- |
| `ouderportals.get_agenda` | Agenda items and their UIDs from the last update, from `start_date` through `end_date` (defaults to the start date) |
| `ouderportals.get_messages` | The messages of the last update, newest first (optionally of some kinds) |
| `ouderportals.get_message` | One message with its whole text and attachments, like a conversation with all its messages |
| `ouderportals.report_absence` | Reports a child absent from `start_date` to `end_date`, with a `reason` |
| `ouderportals.respond` | Accepts or declines an agenda item identified by its `uid`: a Spond activity, a swimming lesson, or a booked parent-teacher meeting (decline cancels it) |
| `ouderportals.get_booking_options` | What a child can be booked into: makeup lessons (WeScore), extra days (ouderportaal), time slots of parent-teacher meetings (Social Schools) |
| `ouderportals.book` | Books an option of the last `get_booking_options`, with optional `remarks` |

Home Assistant's `calendar.get_events` does not return a `uid`. In a dashboard
or automation, call `get_agenda` and use the selected entry from the response's
`items` list: pass its `uid` and one of its `child_ids` (as `child`) to `respond`,
with `accepted: false` to decline. `get_agenda` uses the latest account data,
even if the calendar entity is disabled. It does not contact the portal.

Booking another time for the same Social Schools meeting moves the existing
appointment instead of adding a second one.

To have an AI read new messages, trigger on the Message event and fetch the
whole text:

```yaml
triggers:
  - trigger: state
    entity_id: event.hofspetters_message
    not_from: unavailable
actions:
  - action: ouderportals.get_message
    data:
      config_entry_id: "<the account's entry ID>"
      uid: "{{ trigger.to_state.attributes.uid }}"
    response_variable: message
  - action: ai_task.generate_data
    data:
      task_name: Taken voor ouders
      instructions: >-
        Welke taken voor ouders staan in dit bericht?
        {{ message.title }}: {{ message.text }}
      attachments: >-
        {% set ns = namespace(items=[]) %}
        {% for file in message.attachments %}
          {% set ns.items = ns.items + [{
            "media_content_id": file.media_content_id,
            "media_content_type": file.content_type or "application/octet-stream"
          }] %}
        {% endfor %}
        {{ ns.items }}
```

### Planner card

The integration ships a dashboard card that puts the **Agenda** of every
account together: lessons, care days, closing days, school events and
activities, by **day**, **week** or **month**. Items are coloured per account
(tap an account in the legend to hide it), cancelled ones are struck through,
and all text can be selected and copied. The card is loaded by Home Assistant
itself; add it to a dashboard as *Ouderportals planner* or in YAML:

```yaml
type: custom:ouderportals-planner-card
title: Planner          # optional
initial_view: week      # day, week (default) or month
entities:               # optional; default: every Ouderportals agenda
  - calendar.kovnet_agenda
  - entity: calendar.school_agenda
    children: [Sam]     # optional; see below
```

Click an upcoming item to change it: sign a child off for care, sign off or up
for a swimming lesson or a Spond activity, or cancel a parent-teacher meeting.
The **+** of a day shows what a child can be booked into on that day, like an
extra day of care, a makeup lesson or a time slot of a parent-teacher meeting.
The card finds the children of an account in its agenda; give their names as
`children` for an account whose agenda does not name them, like a school before
the first meeting is booked.

The card follows Home Assistant: the font size and colours of the theme, the
colour set for a calendar entity, and the language, time format and first day of
the week of your profile.

The card uses the width it gets, and shows a row per day where seven columns do
not fit. For the whole page, use a view of the type *Panel*: a *Sections* view
is at most 500 pixels wide per column.

Reload the browser after installing or updating the integration.

### Photos, videos and attachments

The **Media** panel has an Ouderportals folder per account, with the photos
and videos (ouderportaal) and the attachments of the messages of the last
update. Each attachment in an event or `get_message` has a
`media_content_id`, which an AI Task takes as an attachment. A file is
downloaded when it is opened or attached, into a cache folder of the account
(`.cache/ouderportals/`) that is emptied when the account is set up again or
unloaded.

The integration reads every portal every 15 minutes from 6:00 to 18:00, every
hour from 18:00 to 22:00 and every 2 hours at night (local time, every day),
and stores a renewed token.
When a portal refuses the session, Home Assistant asks to sign in again;
**Reconfigure** changes the credentials of an account.

## Known limitations

- Several writes follow the portals' web and mobile apps but are not yet
  confirmed with a live account (see `todo.md`): signing off for and booking
  WeScore lessons, extra days in the ouderportaal, booking parent-teacher
  meetings in Social Schools and answering Spond activities. Check the result
  in the portal itself.
- The agenda covers a week back and about two months ahead; WeScore lessons
  eight weeks ahead.
- KOVnet signs a child off for its care (`report_absence`) like its app, but
  not yet confirmed with a live account; it offers no bookings yet. Spond has
  no bookings and no reason for declining.
- The ouderportaal checks the account's modules before reading logbook,
  newsletters and timeline or offering absence and extra care. Reload the
  account after its permissions change.
- Extra-day options show no cost (the ouderportaal calculates it per
  selection); requests are billed on the invoice, credit is not used.
- Spond renews its session with the refresh token, and asks for a code with
  two-factor authentication; both follow the Android app and are not yet
  confirmed with a live account.
- A child added to a portal gets its sensors after the account is reloaded.
- Files can be downloaded from the last update only: the portals' links
  expire.

## Troubleshooting

- **Sign in again** is asked when a portal refuses the stored session, like
  after a password change. KOVnet and Spond can then ask for a code.
- For errors, turn on debug logging for the integration (its page, ⋮ →
  *Enable debug logging*), repeat the action and download the log. The
  **diagnostics** of an account show the counts of what was read, without
  names, texts or credentials.
- `invalid_organization`: give only the name before the domain, like
  `example` for `example.we-score.nl` or `example.ouderportaal.nl`.

## Removal

Remove an account under **Settings → Devices & services → Ouderportals** (⋮ →
*Delete*); its cached files are removed with it. Remove the integration in the
Marketplace, or delete `custom_components/ouderportals/`, and restart Home
Assistant.

## Layout

| Path | What |
| --- | --- |
| `custom_components/ouderportals/` | The integration, for the Marketplace or a manual install |
| `custom_components/ouderportals/brand/` | The icon Home Assistant shows for the integration |
| `custom_components/ouderportals/frontend/` | The planner card for dashboards |
| `custom_components/ouderportals/providers/` | One shape of children, agenda, messages and actions for all portals |
| `custom_components/ouderportals/clients/wescore/` | WeScore parent app (GraphQL): lessons, progress, sign-off, rescheduling |
| `custom_components/ouderportals/clients/kovnet/` | KOVnet Ouderapp API: schedule, messages, chats, newsletters; signing off |
| `custom_components/ouderportals/clients/ouderportaal/` | Konnect ouderportaal: calendar, timeline, logbook, photos, newsletters, absence, extra days |
| `custom_components/ouderportals/clients/socialschools/` | Social Schools: posts, events, messages, absence reports, parent-teacher meetings |
| `custom_components/ouderportals/clients/spond/` | Spond: trainings and matches, responses, tasks, cancellations, group posts; accept or decline |
| `docs/clients/` | The documentation of each client |
| `tests/clients/` | The tests of each client, with synthetic data |
| `tests/providers/`, `tests/integration/` | The tests of the providers and of the integration |
| `scripts/live_check.py` | Checks a client against your own account |

The clients only need aiohttp (Social Schools also BeautifulSoup) and do not
depend on Home Assistant. They were separate repositories before
(`pyWeScore`, `pyKOVnet`, `pyOuderportaal`, `pySocialSchoolsConnect`); their
history is part of this repository.

## Checking against your own account

```bash
uv sync --group dev
uv run python -m scripts.live_check wescore
uv run python -m scripts.live_check kovnet
uv run python -m scripts.live_check ouderportaal --validate
uv run python -m scripts.live_check socialschools
uv run python -m scripts.live_check spond
```

The script asks for the credentials, only reads, and prints the structure of
the data without names, texts or ids. It also saves the output to
`live-<service>-<time>.out`.

## Development

```bash
uv sync --group dev
uv run pre-commit install  # ruff and mypy on every commit
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest --cov
```

CI requires at least 95% test coverage. The tests use Home Assistant's
`pytest-homeassistant`, whose version pins the Home Assistant version they run
against; raise it together with the minimum in `hacs.json` (a test checks
they match). Every week, the **Beta** workflow runs the tests against the
newest Home Assistant, a beta when one is out, to show breaking changes before
the release.

## Disclaimer

Not affiliated with WeScore, KOVnet, Konnect / KidsKonnect, Social Schools or
Spond.
Changes to their websites and APIs can break this integration.

## License

GPL-3.0-or-later (see `LICENSE`). The Social Schools client was published under
MIT by the same author before it moved here.
