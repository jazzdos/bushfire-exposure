---
id: st-e5b7
title: Turn on the osm_monthly schedule on luminosity
type: chore
priority: P2
depends_on: [st-83f8]
discovered_from: st-b2da
touches: [docs/ops-log.md, docs/walkthroughs/49-osm-monthly-schedule.md]
exclusive: false
created: 2026-11-21
updated: 2026-11-23
---

## Description

st-b2da (S21) defines two Dagster schedules, daily_refresh and osm_monthly, both left at the default STOPPED status so dagster dev on lux never fetches. S25 (st-83f8) turns on daily_refresh after the first full WA load, but no story turns on osm_monthly (cron 41 3 3 * * UTC, threshold_mb 1500), so after deploy the OSM buildings layer would never refresh on its own. Out of scope for st-b2da, which only defines the schedules. On luminosity, through the deployed stack, start osm_monthly once the first OSM load from st-83f8 has landed, and record its next tick in docs/ops-log.md without container names or addresses.

## Acceptance Criteria

- [ ] In the deployed Dagster instance on luminosity
- [ ] `dagster schedule list` (or the GraphQL schedule state) shows osm_monthly as RUNNING.
- [ ] docs/ops-log.md has an entry recording that osm_monthly was started and its next tick time
- [ ] with no container names
- [ ] IP addresses or home paths.
- [ ] scripts/scan-identity prints nothing.

## Implementation Plan

## Verification of the story against the worktree (.worktrees/st-e5b7, branch story/st-e5b7, HEAD 4bb236e, clean)

- `osm_monthly` exists in `src/fire_exposure/orchestration/definitions.py` (line ~377): job `osm_buildings_job`, cron `41 3 3 * *`, `execution_timezone="UTC"`, run config `DownloadConfig(threshold_mb=1500.0)` on op `osm_buildings`. It is registered in `defs.schedules`, with no default status override, so it is STOPPED until started.
- `deploy/dagster.yaml` uses `DefaultRunLauncher` (runs execute in the `code` service container, `mem_limit: 6g`, `cpus: 1.5`) and `QueuedRunCoordinator` with `max_concurrent_runs: 2`. The daemon and webserver containers are `mem_limit: 512m`. The webserver listens on port 3000 inside its container.
- `docs/ops-log.md` is 553 lines, newest entry last (`## 2026-11-23 Advisory check thresholds tuned`, line 517). Entries are `## YYYY-MM-DD Title` followed by a lead paragraph, bold-labelled bullets, and an `Acceptance criteria` list.
- Prior art for the start: ops-log lines ~120 and ~185-193, and `docs/walkthroughs/25-first-load.md` line ~72 and `46-heat-mask-live.md` line ~101 use `ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'`.
- `docs/walkthroughs/` holds 48 as the newest (`48-osm-extract-fallback.md`). Walkthrough 49 is new, with no board ref, and `docs/plans/2026-11-20-story-refs.md` gets no row.
- `scripts/scan-identity` currently prints exactly 6 lines, all in `stories/` board files. The criterion is read as "no new hit from this story's files; exactly the 6 baseline lines".
- No source change is needed. No test needs changing. The existing tests that read `docs/walkthroughs/*` (for example `tests/test_checks.py` headings check) only check that required H2 headings exist.

## Steps

1. Batch 1, one agent, sequential, on luminosity over `ssh luminosity` with `docker exec` into the Dagster daemon container. It checks the time window, then runs a read-only preflight (schedule and sensor states, deployed sha, building_version row, runs in progress, total run count, optional risk checks). It runs `dagster schedule start osm_monthly -w /opt/dagster/workspace.yaml -l fire_exposure` after reading `--help`, and never uses `--start-all`. It then verifies the listing shows osm_monthly RUNNING with the other four states unchanged, reads the next tick from webserver GraphQL `futureTicks`, and confirms that the run count did not change. It returns every captured state, time and command. It edits no file in the repo. The only state change is the schedule start.
2. Batch 2, after batch 1: write the ops-log entry and walkthrough 49 from batch 1's returned facts, then run the gates. Files: `docs/ops-log.md` (append one entry), `docs/walkthroughs/49-osm-monthly-schedule.md` (new). Gates: `scripts/scan-identity` (exactly the 6 baseline lines, none from the new files), `uv run ruff check && uv run ruff format --check && uv run mypy`, and `uv run pytest -q` (about 16 min, needs Colima running and `scripts/db-up`).

## What each check proves

- Preflight proves the starting state matches the expectations, namely daily_refresh and run_failure_alert RUNNING, the other three STOPPED, the first OSM load landed (`ref.building_version` version 1 with `row_count` set), and no run in progress, so a later difference is attributable to the start.
- The post-start listing proves acceptance criterion 1 (osm_monthly RUNNING) and that nothing else changed.
- The run count before and after proves the start launched no run. The `futureTicks` read proves the next tick is 2026-12-03T03:41:00Z.
- `scripts/scan-identity` proves criterion 3 and that the ops-log entry and walkthrough hold no home path, address or ssh username.
- The ruff, mypy and pytest gates prove the docs-only change broke nothing.

## Findings to report, not fix

- The first osm_monthly tick runs luminosity's deployed code, commit e8d95bb, which lacks the st-deb5 fallback and skip (`osm.resolve_served`, `osm.skip_reason`), unless the owner ships main before 2026-12-03T03:41Z. Shipping is out of scope, so do not run `deploy/ship.sh`.
- Risk checks: whether `osm_buildings` has ever run under Dagster on luminosity, the memory limit of the `code` container against osmium clipping a ~1 GB extract, and the free disk on the data volume. If one would make the first tick fail for certain, say so in batch 1's result so the orchestrator can file a story.

## Implementation Notes

- 2026-11-23T18:17:26.773Z: Work in progress (orchestrator heartbeat 18:17Z).

## Questions
