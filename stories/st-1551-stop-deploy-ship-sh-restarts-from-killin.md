---
id: st-1551
title: Stop deploy/ship.sh restarts from killing PostgreSQL mid-checkpoint
type: chore
priority: P2
depends_on: []
discovered_from: st-ae73
touches: [deploy/compose.yaml, deploy/ship.sh, docs/walkthroughs/52-postgis-clean-restart.md, tests/test_deploy_config.py]
exclusive: false
created: 2026-11-28
updated: 2026-12-02
---

## Description

The st-ae73 ship (2026-11-28) recreated the PostGIS container in the migrate step, then the service restart sent a fast shutdown to PostgreSQL and the stop timeout cut it off during a checkpoint. PostgreSQL ran crash recovery (fsync step about 19 minutes), and the stack was down from about 05:11:53Z to 05:31:25Z. Every ship can repeat this, and st-845d needs its own ship. Options: a postgis stop_grace_period in deploy/compose.yaml kept under TimeoutStopSec=120 in deploy/systemd/fire-exposure.service, --no-deps on the migrate step in deploy/ship.sh so it does not recreate PostGIS, or ship.sh waiting for PostGIS to be healthy before it continues.

## Acceptance Criteria

- [ ] A ship of a docs-only or no-migration change on luminosity does not leave PostgreSQL in crash recovery
- [ ] shown by a clean shutdown line in the PostGIS log
- [ ] The chosen stop grace period
- [ ] if any
- [ ] is below TimeoutStopSec in deploy/systemd/fire-exposure.service
- [ ] uv run pytest -q and uv run ruff check && uv run ruff format --check && uv run mypy pass
- [ ] scripts/scan-identity prints no new line

## Implementation Plan

## Verified facts (worktree story/st-1551, HEAD 8cc7c5c = main)

- `deploy/compose.yaml` postgis has no `stop_grace_period`, so compose and docker use the 10 s default. PostgreSQL's fast shutdown (the image's stop signal) needs a checkpoint, and on luminosity's slow disk that overruns 10 s, so SIGKILL lands mid-checkpoint and crash recovery follows (about 19 min).
- `deploy/systemd/fire-exposure.service` has `TimeoutStopSec=120`, and the unit runs a foreground `docker compose up`. A stop sends SIGTERM to compose, which stops the services in reverse dependency order (daemon and webserver, then code, then postgis).
- `deploy/ship.sh` runs the migrate step as `$COMPOSE run --rm -T code fire-exposure migrate` with no `--no-deps`. Compose therefore recreates postgis whenever its config differs, and the `./postgis/init.sql` bind-mount source path contains the release sha, so it differs on every ship.
- Compose steady-state config does not protect the FIRST fixed ship. The running `docker compose up` process and the existing postgis container carry the old 10 s timeout. So `ship.sh` itself must also make the old container's shutdown checkpoint cheap: run `CHECKPOINT` right before the restart. This step is harmless afterwards.
- Tests live in `tests/test_deploy_config.py`: `_services()`, `_unit()`, `_ship()`, and the dry-run tests. The existing test `test_ship_dry_run_compose_calls_name_the_project_and_host_user` requires every `docker compose` line in dry-run output to carry `-p fire-exposure`, `FIRE_EXPOSURE_RELEASE=<sha>`, `FIRE_EXPOSURE_UID=` and `FIRE_EXPOSURE_GID=`. The new compose line must satisfy it.
- The next free walkthrough number is 52 (50 is st-ae73, 51 is claimed by st-845d). Check `ls docs/walkthroughs` for a collision at implementation time.
- The old postgis container, and its log, are deleted when `up` recreates it. The shutdown log line must therefore be captured before the restart (see batch 2).
- AC1 can only be proven by a real ship of a `main` commit that contains this fix. The story branch is not on main and `ship.sh` refuses it. st-845d is not on main and must not reach luminosity.

## Design (chosen options)

1. `postgis.stop_grace_period: 60s` in `deploy/compose.yaml`. Rationale: the other three services take at most 10 s each when stopped in sequence, so about 30 s plus 60 s is about 90 s, under `TimeoutStopSec=120`. Do not change `TimeoutStopSec`.
2. `--no-deps` on the migrate `run` in `deploy/ship.sh`, so the migrate step never recreates or bounces the running PostGIS under a live Dagster. It needs PostGIS already running; the ship then fails before the switch and restart, which is the safe direction.
3. A new `ship.sh` step between "install units / daemon-reload" and the restart: `docker compose ... exec -T postgis psql -U postgres -c CHECKPOINT`, run under `op run --env-file .env.tpl` and with the same env exports as the migrate line. The compose exec needs the interpolated POSTGRES_PASSWORD. It makes the shutdown checkpoint of the old container short, and a failed checkpoint stops the ship before the restart.
4. Update the header comment of `ship.sh` (step list becomes 8 steps) and a short comment above postgis `stop_grace_period` explaining the 60 s and the `TimeoutStopSec` bound.

## Steps

1. Tests first in `tests/test_deploy_config.py` (these fail first):
   - `test_postgis_stop_grace_period_is_below_the_unit_stop_timeout`: parse `postgis["stop_grace_period"]` (a `"<n>s"` string; add a small `_seconds()` helper), parse `TimeoutStopSec` from `_unit(SERVICE_UNIT)["Service"]`, and assert `grace > 10` and `grace <= timeout - 30`. This proves the grace period is long enough to matter and leaves room for the other three services to stop.
   - `test_ship_dry_run_migrate_does_not_start_dependencies`: the `run --rm` line contains `--no-deps` before `code`.
   - `test_ship_dry_run_checkpoints_postgis_before_the_restart`: a dry-run line contains `exec -T postgis psql` and `CHECKPOINT`, and its index is after `daemon-reload` and before `systemctl --user restart`.
   - Update `test_ship_dry_run_migrates_before_switching_and_restarting` only if the order assertion needs the checkpoint index. Keep the existing assertions.
   - `test_walkthrough_...`: add a headings test for the new `52-...` walkthrough, or reuse the `_assert_walkthrough_headings` pattern from `tests/test_checks.py`. It checks the four H2 headings in order and no em dash.
2. Implement in `deploy/compose.yaml`, `deploy/ship.sh` and its header comment (see Design).
3. Run `uv run pytest tests/test_deploy_config.py -q`, then the full gates: `uv run pytest -q` (Colima up, `scripts/db-up` run) and `uv run ruff check && uv run ruff format --check && uv run mypy`. Run `scripts/scan-identity`; it must add no line beyond the existing baseline in `stories/` board files (the baseline is 6 lines, listed in `docs/walkthroughs/50-ship-osm-fallback.md`).
4. Write `docs/walkthroughs/52-postgis-clean-restart.md` with the H2 sections What changed, Why, How to check and Likely questions. It covers the root cause, the three changes, why the checkpoint step is needed for the first fixed ship, the rejected alternatives (raise `TimeoutStopSec`; wait-for-healthy only, which does not help a stop) and the verification result from step 6. No em dashes, container names, IPs or home paths.
5. Commit the code, tests and walkthrough on the story branch.
6. Verification ship (batch 2). Only after the fix commit is on `main`. It records the evidence in `docs/ops-log.md` (new entry at the end, "2026-12-0x Verified clean PostGIS restart on ship") and fills the walkthrough. The rules are the ones Jarrod approved on 2026-12-02: luminosity clock outside 02:10Z to 04:00Z, no Dagster run in progress, never between 2026-12-03T03:00Z and the end of the first osm_monthly run, ship only a main commit that does not contain st-845d, never interrupt a Dagster run. Acceptance evidence is a PostGIS shutdown line sequence ("received fast shutdown request", "shutting down", "checkpoint complete", "database system is shut down") captured before the old container is removed, and no "was not properly shut down; automatic recovery in progress" line in the new container's log. It also needs the new container's stop timeout to read 60 s and the stack back up with healthy containers.

## What the tests prove

- The grace test proves the chosen value is greater than the default and under `TimeoutStopSec` with a 30 s margin, which is AC3.
- The `--no-deps` test proves the migrate step cannot recreate PostGIS.
- The checkpoint test proves the ship issues the checkpoint after the units are installed and before the restart.
- The existing compose-line test proves the new exec line carries the project, release and host-user env.
- The real ship plus log capture proves AC1 and AC2, which unit tests cannot.

## Orchestrator split (2026-12-02)

build-flow runs batch 1 (b1-code) only, and the orchestrator commits it. deploy/ship.sh ships only main commits and packages them with git archive, so the verification ship (batch 2) can only run after st-1551 merges. It moved to st-f0bf, which carries AC1 and AC2.

## Implementation Notes

- 2026-12-02T02:00:40.558Z: Jarrod approved this story on 2026-12-02, including the verification ship on luminosity that AC1 needs. Rules for that ship: run it only outside 02:10Z to 04:00Z and only with no Dagster run in progress. Never run it between 2026-12-03T03:00Z and the end of the first osm_monthly run (tick at 03:41Z). Never interrupt a Dagster run. Ship only main commits through deploy/ship.sh. st-845d is not on main and must not reach luminosity through this story.
- 2026-12-02T02:04:08.583Z: AC1 and AC2 (a ship leaves no crash recovery, shown by a clean shutdown line) need a ship of a main commit that contains this change. ship.sh packages the commit with git archive and accepts only main commits, so that ship can only run after this story merges. They move to st-f0bf, which depends on this story. This story delivers the config, ship.sh changes, tests and walkthrough 52 (AC3 to AC5).
- 2026-12-02T02:59:35.417Z: build-flow wf_e5d95792-c6e done: batch b1-code reviewed clean; pytest 1139 passed, 1 skipped, 3 deselected; ruff, format and mypy clean; scan-identity no new line. Committing and closing.

## Questions
