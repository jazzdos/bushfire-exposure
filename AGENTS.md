# AGENTS.md

## Purpose

A daily pipeline that counts buildings in WA exposed to active fire, by
postcode and distance band, and keeps the history of reported and final
figures. The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`.

## Status map

- M0 (in progress): Colima on lux, root triad, uv project, CI, migration runner, standards patch.
- M1 (not started): FIRMS fetch to `core.hotspot` with sensor-day slice replacement, CLI only.
- M2 (not started): ABS mesh blocks, Postal Areas and dwellings; OSM buildings with byte estimate and `--yes`.
- M3 (not started): exposure mart, history and checks; `EXPLAIN ANALYZE` write-up.
- M4 (not started): Dagster and deployment on luminosity, schedules, alerts, `pg_dump`.
- M5 (not started): backfill of the 2020-21 season; static heat-source mask.
- M6 (not started): S3 and CloudFront Terraform, MapLibre page, weekly DEA check.
- M7 (not started): going public, with gitleaks history scan and README diagram.
- Later: national coverage by config change.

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
- `scripts/db-up`: added by story S01; not present until that merges.
- The two gates are `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`.

## Board conventions

- The design doc is the spec. `docs/plans/2026-11-20-story-refs.md` maps planning refs to story ids.
- Each story adds `docs/walkthroughs/NN-<slug>.md` (NN is the board ref number) with H2 sections What changed, Why, How to check, Likely questions. Jarrod is walked through each story before he merges it.
- Once S01 lands the test gate runs db-marked tests, so Colima must be running and `scripts/db-up` run before a story is done.
- Migrations go in `src/fire_exposure/sql/migrations/`, numbered by story: story NN uses `NN01_<slug>.sql`; S04's base migration is `0001_base.sql`. An applied migration is never edited.
- Each CLI command lives in its own module `src/fire_exposure/cli/<command>.py` exposing `register(app)`. `cli/__init__.py` (S04) discovers the modules.
- Copy patterns from sibling repos with a provenance comment `# Adapted from <repo>/<path> at <short sha>`. Never import from them.
- Never modify `~/Documents/ZZ. Archive/Bushfire` or `~/Documents/env-health`.
- Tracked files never contain a personal email, a LAN or tailnet IP, an absolute home path or an ssh username. `scripts/scan-identity` checks this.
- The FIRMS MAP_KEY never appears in logs, files or commit text.
- Changes to `~/Documents/standards` are never committed by a worker. The story writes a `git format-patch` file to `docs/handoffs/` and Jarrod applies it at merge.
- Downloads over 500 MB run on luminosity after a byte estimate. Never interrupt jobs on susanna.
- Human steps H1 to H7 (H3 retired 2026-11-22) are not stories: repo creation, MAP_KEY and 1Password items, terraform apply, merge after walkthrough, flip public, luminosity data dirs.
