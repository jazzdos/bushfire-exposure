---
id: st-ae73
title: Ship main to luminosity before the first osm_monthly tick
type: chore
priority: P1
depends_on: []
discovered_from: st-e5b7
touches: [docs/ops-log.md, docs/walkthroughs/**]
exclusive: false
created: 2026-11-28
updated: 2026-12-04
---

## Description

luminosity runs release e8d95bb. Main is ahead of it by the st-deb5 OSM fallback and skip (osm.resolve_served and osm.skip_reason) and the st-3b92 check thresholds. The first osm_monthly tick is due at 2026-12-03T03:41Z and runs whatever release is deployed then, so without a ship it runs without the fallback. Jarrod approved the ship on 2026-11-28. The ship goes through deploy/ship.sh from a main commit, outside the 02:10Z to 04:00Z quiet window and with no Dagster run in progress. It changes no code; the output is an ops-log entry and a walkthrough. st-845d is not waiting on this ship and will need its own later ship.

## Acceptance Criteria

- [ ] deploy/ship.sh ships a main commit that contains the st-deb5 and st-3b92 changes to luminosity and finishes before 2026-12-03T03:41Z
- [ ] The ship starts outside 02:10Z to 04:00Z with no Dagster run in progress and the ops-log records the luminosity clock reading at the start
- [ ] After the ship the code container and the Dagster webserver and daemon run the image for the shipped commit and PostGIS is healthy and the code location loads
- [ ] Schedule states are unchanged by the ship: daily_refresh and run_failure_alert and osm_monthly RUNNING while sp_catchup and verify_dea_weekly stay STOPPED
- [ ] docs/ops-log.md has an entry with the shipped sha and the previous release and the checks above with no container names or IP addresses or home paths and no MAP_KEY
- [ ] docs/walkthroughs/<NN>-ship-osm-fallback.md exists with the H2 sections What changed and Why and How to check and Likely questions
- [ ] scripts/scan-identity adds no lines beyond the accepted baseline

## Implementation Plan

# Plan for st-ae73: ship main to luminosity before the first osm_monthly tick

Verified in the worktree `.worktrees/st-ae73` (branch `story/st-ae73`, HEAD d6e082b):
- `deploy/ship.sh [--dry-run] <40-hex sha>` exists. It checks the sha is a commit on `main`, git-archives it to luminosity, builds `fire-exposure:<sha>`, runs migrations, switches `current`, installs the systemd units and restarts `fire-exposure.service`.
- Main d6e082b contains 648e650 (st-deb5) and 6d09563 (st-3b92). Luminosity `current` is `releases/e8d95bbe...` (read-only check at 05:07Z, clock 2026-11-28T05:07:27Z, outside the quiet window).
- `src` changes between e8d95bb and main are code, but this story changes none. The story branch only adds docs.
- `docs/plans/2026-11-20-story-refs.md` lists only S-refs and stops at S35. Walkthroughs 38 to 49 are not listed there, 49 is the latest file, so this story's walkthrough is `docs/walkthroughs/50-ship-osm-fallback.md`. Do not edit the refs file.
- Format precedents: `docs/ops-log.md` entry "2026-11-23 Static heat-source mask built and mart recomputed" (ship bullets) and "2026-11-23 osm_monthly schedule started" (schedule reads inside the Dagster daemon container; `docs/walkthroughs/49-osm-monthly-schedule.md` for walkthrough style).

## Steps

1. Preflight (read-only, on luminosity via `ssh luminosity`): record the clock (`date -u`), confirm it is outside 02:10Z to 04:00Z and before 2026-12-03T03:41Z, read the current release (`readlink` of `~/projects/fire-exposure/current`, basename only), confirm no Dagster run is in progress (STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING) and record the schedule and sensor lists (inside the Dagster daemon container: `dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure`, `dagster sensor list ...`). Expect daily_refresh, osm_monthly RUNNING, sp_catchup, verify_dea_weekly STOPPED, run_failure_alert RUNNING. If a run is active or the clock is inside the window, wait and retry; do not ship.
2. Pick the sha: `git rev-parse main` from the repo (d6e082b9440b2154df65beaea72d49f9d61b0503 at planning). Verify `git merge-base --is-ancestor 648e650 <sha>` and `6d09563 <sha>`. Run `deploy/ship.sh --dry-run <sha>` and read it, then `deploy/ship.sh <sha>` (not the story-branch HEAD). Record start and end clock reading and exit code. If it fails, run `kit:debugging`; the script stops before restart on failure.
3. Post-ship verification on luminosity: `current` points to the new sha; the code container, Dagster webserver and Dagster daemon run image `fire-exposure:<sha>`; PostGIS is healthy; migrations pending 0; the code location loads (repository list or GraphQL `repositoriesOrError`, `osm_buildings_job` listed); schedule and sensor lists identical to preflight; next osm_monthly tick still 2026-12-03T03:41:00Z (webserver GraphQL `futureTicks`); run count unchanged except for any runs the daily tick itself launches. Optionally confirm the deployed code has `osm.resolve_served` and `osm.skip_reason`.
4. Write the ops-log entry: append `## 2026-11-28 Shipped main for the OSM fallback` (use the actual date) to `docs/ops-log.md` in the same style, with shipped sha, previous release (e8d95bb), clock reading at start, ship start/end/exit code, post-ship checks, schedule states before and after, what the first tick now runs (st-deb5 fallback and skip, st-3b92 thresholds), the note that st-845d is not included and needs its own later ship, and acceptance criteria. No container names, IPs, home paths, ssh usernames, emails or MAP_KEY. Say "the code container", "the Dagster webserver", "the Dagster daemon".
5. Write `docs/walkthroughs/50-ship-osm-fallback.md` with title `# 50 Ship the OSM fallback` and H2 sections exactly What changed, Why, How to check, Likely questions, in the style of walkthrough 49 (no code change, what was shipped, why before 2026-12-03T03:41Z, read-only luminosity checks, gates, scan-identity baseline of 6 lines in `stories/`, likely questions such as why ship.sh from main and not the branch, quiet window, why st-845d is excluded, how to roll back by re-running ship.sh with the previous sha).
6. Local gates: `scripts/scan-identity` must print only the 6 baseline lines under `stories/` and none from docs; `uv run ruff check && uv run ruff format --check && uv run mypy`; `uv run pytest -q` (Colima running, `scripts/db-up` run). The diff must touch only `docs/ops-log.md` and `docs/walkthroughs/50-ship-osm-fallback.md` (plus board files managed by the harness).

## What the checks prove
- Ship exit 0 and image tags prove the shipped commit runs; the schedule diff proves the ship did not alter schedule state; the clock reading and active-run count prove the quiet-window rule; scan-identity proves no identity leak in the new docs.

## Implementation Notes

- 2026-11-28T07:10:22.431Z: 2026-11-28: the first story done merged this story into main as 59bb6e8 (docs commit ef87507) but failed at the status write with 'illegal transition todo → done': the loop tick had reclaimed the claim to todo for a stale lease (last heartbeat at the plan update, then 101 min of build-flow) while the gates ran. Re-claimed on a fresh branch at main, which already holds the work, and closed with story done --allow-empty.

## Questions
