# Ouderportalen

Home Assistant integration for the Dutch parent portals of a family: the swim
school (WeScore), childcare (KOVnet and the Konnect ouderportaal), school
(Social Schools) and sports (Spond). The integration itself is still to come;
this repository holds its clients.

## Layout

| Path | What |
| --- | --- |
| `custom_components/ouderportalen/` | The integration, for HACS or a manual install |
| `custom_components/ouderportalen/clients/wescore/` | WeScore parent app (GraphQL): lessons, progress, sign-off, rescheduling |
| `custom_components/ouderportalen/clients/kovnet/` | KOVnet Ouderapp API: schedule, messages, chats, newsletters |
| `custom_components/ouderportalen/clients/ouderportaal/` | Konnect ouderportaal: calendar, timeline, logbook, photos, newsletters, absence, extra days |
| `custom_components/ouderportalen/clients/socialschools/` | Social Schools: posts, events, messages, absence reports, parent-teacher meetings |
| `custom_components/ouderportalen/clients/spond/` | Spond: trainings and matches, responses, tasks, cancellations; accept or decline |
| `docs/clients/` | The documentation of each client |
| `tests/clients/` | The tests of each client, with synthetic data |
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
