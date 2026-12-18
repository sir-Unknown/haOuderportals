# Ouderportalen

Home Assistant integration for the Dutch parent portals of a family: the swim
school (WeScore), childcare (KOVnet and the Konnect ouderportaal), school
(Social Schools) and sports (Spond). It makes their data available in Home
Assistant; what to do with it (like scanning messages for tasks) is up to your
own automations.

## Setup

Add the integration once per account: **Settings → Devices & services → Add
integration → Ouderportalen**, then choose the portal. WeScore asks for the
swim school (`<school>` in `<school>.we-score.nl`), the ouderportaal for the
organization (`<name>` in `<name>.ouderportaal.nl`). When the portal sends a
code (KOVnet by e-mail, Spond with two-factor authentication), the flow asks
for it. An e-mail address with several KOVnet parent accounts chooses one; add
the others separately.

Each account is a device with:

- an **Agenda** calendar: lessons, care days, closing days, school events,
  activities, absences and booked meetings, from a week back to two months
  ahead; cancelled items start with "Afgelast:";
- a sensor per **unread count** the portal keeps (like unread newsletters);
- for WeScore, the **swimming progress** of each child, with the course,
  lessons, diplomas, credits and scores as attributes.

The integration reads every portal each 15 minutes and stores a renewed token.
When a portal refuses the session, Home Assistant asks to sign in again;
**Reconfigure** changes the credentials of an account.

## Layout

| Path | What |
| --- | --- |
| `custom_components/ouderportalen/` | The integration, for HACS or a manual install |
| `custom_components/ouderportalen/providers/` | One shape of children, agenda, messages and actions for all portals |
| `custom_components/ouderportalen/clients/wescore/` | WeScore parent app (GraphQL): lessons, progress, sign-off, rescheduling |
| `custom_components/ouderportalen/clients/kovnet/` | KOVnet Ouderapp API: schedule, messages, chats, newsletters |
| `custom_components/ouderportalen/clients/ouderportaal/` | Konnect ouderportaal: calendar, timeline, logbook, photos, newsletters, absence, extra days |
| `custom_components/ouderportalen/clients/socialschools/` | Social Schools: posts, events, messages, absence reports, parent-teacher meetings |
| `custom_components/ouderportalen/clients/spond/` | Spond: trainings and matches, responses, tasks, cancellations; accept or decline |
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
uv run ruff check && uv run ruff format --check
uv run mypy
uv run pytest --cov
```

CI requires at least 95% test coverage.

## Disclaimer

Not affiliated with WeScore, KOVnet, Konnect / KidsKonnect, Social Schools or
Spond.
Changes to their websites and APIs can break this integration.

## License

GPL-3.0-or-later (see `LICENSE`). The Social Schools client was published under
MIT by the same author before it moved here.
