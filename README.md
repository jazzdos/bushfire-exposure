# bushfire-exposure

## What

A daily count of buildings in Western Australia exposed to active fire, by
postcode and distance band, with the history of what was reported each day
and what the final figures became.

## Why

A portfolio repo for insurance and climate-risk exposure work. It shows
PostGIS schema design, spatial joins at scale, scheduling, and loads that
can be re-run without creating duplicates.

## Status

Early. This is milestone M0, the foundation. The pipeline is not built yet.

## How to run so far

Requires uv and Python 3.12.

```text
uv sync
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

`scripts/db-up` and the PostGIS test database arrive with story S01.

## Licence

Code is MIT (see `LICENSE`). Published data is ODbL (ADR 0004,
`docs/decisions/0004-publish-per-postcode-aggregates-only.md`).

### Source licences

| Source | Licence | Attribution | Status |
| --- | --- | --- | --- |
| NASA FIRMS | NASA open data | `NASA FIRMS (LANCE/EOSDIS)` | Recorded in the design doc |
| OpenStreetMap | ODbL | `© OpenStreetMap contributors` | Recorded in the design doc |
| ABS ASGS and Census 2021 | CC BY 4.0 | Attribute the Australian Bureau of Statistics | Confirmed 2026-11-20 |
| DEA Hotspots | CC BY expected | To be confirmed | To be confirmed and recorded in `data/SOURCES.md` before first use |

Story S35 finishes this README.
