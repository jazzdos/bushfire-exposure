---
id: st-5b19
title: Find and fix the daily hotspots step failure for partition 2026-12-04
type: bug
priority: P1
depends_on: []
discovered_from: st-168e
touches: [docs/ops-log.md, docs/walkthroughs/62-hotspots-partition-failure.md]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---
# Find and fix the daily hotspots step failure for partition 2026-12-04

## Description

Found by st-168e segment B (read-only, 2026-12-07 04:45Z). In the 2026-12-07 `daily_refresh` tick (five partition runs, 2026-12-02 to 2026-12-06), partition 2026-12-04 ended FAILURE: run `67843bd7-740d-4b44-a5a6-a47c670fde7a`, failure_reason STEP_FAILURE at step `hotspots` (step `firms_raw` SUCCESS), 02:18:58Z to 02:19:13Z. The other four partitions succeeded. Dagster's FAILURE count was 7 on 2026-12-05 06:00Z, 8 by 2026-12-06 06:25Z and 9 after the 2026-12-07 tick, so a daily partition run has failed on each of the last two ticks and possibly the same partition. The 2026-12-08 tick covers 2026-12-03 to 2026-12-07 and will retry 2026-12-04; the 2026-12-09 tick drops it, after which the partition stays failed. The error text has not been read. Out of scope for st-168e, which only confirmed the site run.

## Acceptance Criteria

- [ ] The error of run 67843bd7 and of every other `daily_refresh` run with status FAILURE since 2026-12-05 00:00Z is read from Dagster (read-only) and recorded with run id, partition, step and error class and message (no secrets, no container environment).
- [ ] The root cause is stated. If it is in this repo's code or SQL, a test reproduces it and fails before the fix and passes after. If it is a deliberate blocking data check or an upstream data problem, the record says which check or source and why the failure is correct or how it is handled.
- [ ] The record says how partition 2026-12-04 gets correct data (the next tick, a single partition run after the fix ships, or no action needed) and what Jarrod must approve, if anything. No ship and no manual run happen in this story unless the plan shows they are needed and the luminosity rules allow them.
- [ ] `docs/ops-log.md` has a section `## 2026-12-07 Daily hotspots failure for partition 2026-12-04` and `docs/walkthroughs/62-hotspots-partition-failure.md` exists with the four walkthrough H2 sections, and a test pins both.
- [ ] `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Orchestrator context (2026-12-07, from the worker session)

- Reach the host with `ssh luminosity`. Never act on luminosity from 01:50Z to 04:30Z or from 15:20Z to 16:10Z. Never act with a Dagster run in progress and never interrupt a run. Reading run records and event logs through GraphQL in the webserver container is read-only and fine; the precedent helper is `gq-remote.sh` in the st-168e scratch dir (`/private/tmp/claude-501/s/467597011005/scratchpad/st-168e/`), called as `ssh luminosity "Q=<base64> bash -s" < gq-remote.sh`. Leave no files on luminosity.
- The `hotspots` asset and its blocking checks are in `src/fire_exposure/orchestration/` (definitions, steps) and the SQL checks from st-47d3 and st-3b92. `deploy/ship.sh` ships only main commits; a code fix reaches luminosity at the next ship, which st-6e43 also needs.
- Never print or save secrets or any container environment (MAP_KEY, DSN, POSTGRES_PASSWORD, AWS keys). The FIRMS MAP_KEY may appear in request URLs inside error messages: redact it before recording anything.
- Tracked files never hold an IP, a home path, an email, an ssh username or a 12-digit number. No em dashes in prose.
- Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. Colima and the test database are running on lux.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.
