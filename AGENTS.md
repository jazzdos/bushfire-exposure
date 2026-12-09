# AGENTS.md

## Purpose

A daily pipeline that counts buildings in WA exposed to active fire, by
postcode and distance band, and keeps the history of reported and final
figures. The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`.

## Current state

`docs/architecture.md` describes what the repo runs now: the services, Dagster definitions, host timers, database, command line, paths, backups, alerts and infra.

## Locked decisions

Full text in `docs/decisions/`.

- ADR 0001: Dagster OSS over Airflow, as a thin layer over a plain Python CLI.
- ADR 0002: PostGIS with plain SQL, no dbt.
- ADR 0003: EPSG:9473 for storage and distance.
- ADR 0004: publish per-postcode aggregates only, under ODbL.

## Commands

- `uv sync`
- `uv run pytest -q`
- `uv run ruff check`
- `uv run ruff format --check`
- `uv run mypy`
- `scripts/scan-identity`: identity scan; must print nothing.
- `scripts/scan-identity --history`: identity scan of every commit's added lines and messages; must print nothing.
- The two gates are `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`.

## Board conventions

- The design doc is the spec. `docs/plans/2026-11-20-story-refs.md` maps planning refs to story ids.
- Each story adds `docs/walkthroughs/NN-<slug>.md` (NN is the board ref number) with H2 sections What changed, Why, How to check, Likely questions. Jarrod is walked through each story before he merges it.
- The test gate runs db-marked tests, so Colima must be running and `scripts/db-up` run before a story is done.
- Migrations go in `src/fire_exposure/sql/migrations/`, numbered by story: story NN uses `NN01_<slug>.sql`; S04's base migration is `0001_base.sql`. An applied migration is never edited.
- Each CLI command lives in its own module `src/fire_exposure/cli/<command>.py` exposing `register(app)`. `cli/__init__.py` (S04) discovers the modules.
- Copy patterns from sibling repos with a provenance comment `# Adapted from <repo>/<path> at <short sha>`. Never import from them.
- Never modify `~/Documents/ZZ. Archive/Bushfire` or `~/Documents/env-health`.
- Tracked files never contain a personal email, a LAN or tailnet IP, an absolute home path or an ssh username. `scripts/scan-identity` checks this.
- The FIRMS MAP_KEY never appears in logs, files or commit text.
- Changes to `~/Documents/standards` are never committed by a worker. The story writes a `git format-patch` file to `docs/handoffs/` and Jarrod applies it at merge.
- Downloads over 500 MB run on luminosity after a byte estimate. Never interrupt jobs on susanna.
- Human steps H1 to H7 (H3 retired 2026-11-22) are not stories: repo creation, MAP_KEY and 1Password items, terraform apply, merge after walkthrough, flip public, luminosity data dirs.
