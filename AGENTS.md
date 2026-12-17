# AGENTS.md

## Purpose

A daily pipeline that counts buildings in WA exposed to active fire, by
postcode and distance band, and keeps the history of reported and final
figures. The original plan is `docs/plans/2026-11-20-bushfire-exposure-design.md`.
The current state is in `docs/architecture.md`.

## Current state

`docs/architecture.md` describes what the repo runs now: the services, Dagster definitions, host timers, database, command line, paths, backups, alerts and infra.

## Runbooks

Procedures for operating the deployment, in `docs/runbooks/`. Each has When to use, Before you start, Steps, Check it worked, Undo and Last exercised.

- [ship](docs/runbooks/ship.md): Ship a commit on main to luminosity with the ship script.
- [rollback](docs/runbooks/rollback.md): Run an earlier release again when the stack is unhealthy after a ship.
- [restore-local](docs/runbooks/restore-local.md): Check a local dump with the restore test, or restore the live database from it.
- [restore-offsite](docs/runbooks/restore-offsite.md): Download a dump from the off-site bucket and restore it into a scratch database.
- [failed-partition](docs/runbooks/failed-partition.md): Diagnose and repair a failed daily partition.
- [move-data-dir](docs/runbooks/move-data-dir.md): Move the PostGIS data directory to another path or disk.
- [rotate-key](docs/runbooks/rotate-key.md): Rotate an AWS uploader access key or the FIRMS MAP_KEY.
- [alerts](docs/runbooks/alerts.md): Triage a Discord alert and tell the two alert paths apart.

## Locked decisions

Full text in `docs/decisions/`.

- ADR 0001: Dagster OSS over Airflow, as a thin layer over a plain Python CLI.
- ADR 0002: PostGIS with plain SQL, no dbt.
- ADR 0003: EPSG:9473 for storage and distance.
- ADR 0004: publish per-postcode aggregates only, under ODbL.
- ADR 0005: pair-form exposure query over the dissolved-buffer form.
- ADR 0006: same-id hotspot conflicts resolved by confidence, then FRP, then first seen.
- ADR 0007: PostGIS data on the SSD, path read from untracked host config.
- ADR 0008: Dagster webserver binds to the tailnet address only.
- ADR 0009: off-site copy covers raw FIRMS files and the newest dump, never deletes, no read credential.

## Commands

- `uv sync`
- `uv run pytest -q`
- `uv run ruff check`
- `uv run ruff format --check`
- `uv run mypy`
- `scripts/scan-identity`: identity scan; must print nothing.
- `scripts/scan-identity --history`: identity scan of every commit's added lines and messages; must print nothing.
- `scripts/identity-scan.sh --branch`: the identity gate, run on every story type beside test and lint. It scans lines added since the merge base with main and is stricter than `scripts/scan-identity`: it also flags loopback and any-address literals, which `scripts/scan-identity` allows.
- The three gates are `uv run pytest -q`, `scripts/identity-scan.sh --branch`, and `uv run ruff check && uv run ruff format --check && uv run mypy`.

## Board conventions

- `docs/plans/2026-11-20-bushfire-exposure-design.md` is the original plan of 2026-11-20. `docs/architecture.md` describes the current state and is the document new stories are planned from; read the original plan only for the reasoning behind a locked decision.
- `docs/plans/2026-11-20-story-refs.md` maps planning refs to story ids.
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
