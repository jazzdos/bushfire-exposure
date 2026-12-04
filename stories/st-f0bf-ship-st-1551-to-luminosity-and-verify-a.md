---
id: st-f0bf
title: Ship st-1551 to luminosity and verify a clean PostGIS restart
type: chore
priority: P2
depends_on: [st-1551]
discovered_from: st-1551
touches: [docs/ops-log.md, docs/walkthroughs/52-postgis-clean-restart.md]
exclusive: false
created: 2026-12-02
updated: 2026-12-04
parked_complexity: routine
---

## Description

st-1551 adds a 60 s postgis stop_grace_period in deploy/compose.yaml, --no-deps on the migrate step and a CHECKPOINT step before the restart in deploy/ship.sh. Its first two acceptance criteria (a ship leaves no crash recovery, shown by a clean shutdown in the PostGIS log) need a real ship. deploy/ship.sh packages the shipped commit with git archive and accepts only commits on main, so that ship can only run after st-1551 merges. This story carries those two criteria. Jarrod approved the verification ship on 2026-12-02. Rules: read the clock on luminosity; never ship between 02:10Z and 04:00Z, never between 2026-12-03T03:00Z and the end of the first osm_monthly run (tick 03:41Z), never with a Dagster run in progress, and never interrupt a run. Ship the st-1551 merge commit or a later main commit that does not contain st-845d (check git log <sha> -- src/fire_exposure/sql/transforms/exposure_daily.sql). Run deploy/ship.sh from a checkout whose ship.sh is the st-1551 version. Before the ship, record the release, container health, Dagster runs in progress and the postgis stop timeout (docker inspect HostConfig.StopTimeout). Capture the old PostGIS container log before ship.sh removes it, because up recreates the container. After the ship, check the new log for any automatic recovery line, the new stop timeout (60), the release, healthy containers and that the code location loads. Tracked files get no container names or ids, IPs, home paths, ssh usernames or the MAP_KEY.

## Acceptance Criteria

- [ ] A ship of a main commit that contains st-1551 and not st-845d runs on luminosity under the approved time and run rules
- [ ] The old PostGIS log captured before removal shows the fast shutdown request followed by database system is shut down
- [ ] The new PostGIS log has no automatic recovery line and the new postgis stop timeout reads 60
- [ ] docs/ops-log.md has a dated entry with the readings and walkthrough 52 records the result under How to check
- [ ] uv run pytest -q and the lint gate pass and scripts/scan-identity adds no line

## Implementation Plan

## Verified state (2026-12-02 06:55Z, worktree .worktrees/st-f0bf)

- Worktree is on branch story/st-f0bf at c238c9939c5d918ade1321a5d7b5e4afb9b1b157. Main is now 85e85eb (contains st-845d via 7e806db), so main HEAD is NOT a valid ship sha. c238c99 is an ancestor of main, contains st-1551 (73b3e0c), does not contain st-845d (fd323fa not an ancestor; `git log c238c99 -- src/fire_exposure/sql/transforms/exposure_daily.sql` shows only cf76718, 848a063, e56e0ab). Ship by full sha c238c9939c5d918ade1321a5d7b5e4afb9b1b157. ship.sh needs only that the sha is an ancestor of local main, and it runs from the worktree because the worktree's deploy/ship.sh is the st-1551 version (`--no-deps` on migrate, CHECKPOINT between daemon-reload and restart; compose.yaml has `stop_grace_period: 60s` on postgis).
- Luminosity (read-only check at 06:55Z): reachable by `ssh luminosity` (BatchMode works), release d6e082b9440b2154df65beaea72d49f9d61b0503, code container healthy, PostGIS container healthy and uses json-file logging, webserver and daemon up, postgis `.Config.StopTimeout` is `<nil>` (10 s default). The clock is outside 02:10Z to 04:00Z. The pg_dump window (about 15:20Z to 16:10Z) is also off-limits and the ship takes a few minutes, so the ship should start well before 15:00Z. The hard stop is 2026-12-03T03:00Z.
- Story text slip: docker has no `HostConfig.StopTimeout`; the field is `.Config.StopTimeout`. Note it in the ops-log.
- `scripts/scan-identity` currently prints 8 lines, all under stories/ (st-445e:54, st-6527:17 x3, st-6527:33, st-845d:41, st-a4a6:187, st-ae73:32). Record the exact output before any edit; after the edits the output must be byte-identical (no docs/ line).
- docs/walkthroughs/52-postgis-clean-restart.md has the paragraph "Verification ship: pending in story st-f0bf..." under `## How to check` and the last `## Likely questions` bullet "Was this change shipped? Not yet...". tests/test_deploy_config.py::test_walkthrough_52_has_required_headings_in_order requires the title `# 52 PostGIS clean restart`, no U+2014, exactly the four H2 headings in order.
- docs/ops-log.md: append `## YYYY-MM-DD Title` at the end; template is `## 2026-11-28 Shipped main for the OSM fallback` (Preflight, Ship, Restart and database recovery, Post-ship checks, Acceptance criteria).
- The systemd unit runs `docker compose up` in the foreground; `systemctl --user restart` stops the old PostGIS (10 s timeout, since the running compose carries the old config), then `up` recreates it with the new 60 s timeout, removing the old container and its log. So the old log must be followed to a file on luminosity before the ship.

## Steps

1. Task A (batch 1): preflight, ship and readings. Checks the clock and run rules, records the scan-identity baseline, starts the old-log follower, runs `deploy/ship.sh c238c99...`, collects all post-ship readings into an untracked readings file in the worktree git dir. No tracked file changes, no commit. If any rule fails, wait; never interrupt a Dagster run; on a ship failure stop and use kit:debugging.
2. Task B (batch 2, after A): write the docs/ops-log.md entry and update walkthrough 52 from the readings file; run the gates (db up, pytest, ruff, mypy, scan-identity diff, grep for container names, IPs, home paths, ssh username, MAP_KEY). No commit (the orchestrator commits).

## What the checks prove

- The ship and its readings prove the runtime criteria: old log shows "received fast shutdown request" then "database system is shut down" (AC2); new log has no automatic recovery line and new `.Config.StopTimeout` is 60 (AC3); the ship ran under the time and run rules with a sha containing st-1551 and not st-845d (AC1).
- test_walkthrough_52_has_required_headings_in_order proves the walkthrough keeps its structure.
- scripts/scan-identity before/after diff proves docs add no identity lines (AC5). The ops-log and walkthrough contents are AC4.

## Implementation Notes

- 2026-12-02T03:25:12.611Z: Released 2026-12-02 03:3xZ so the loop can run st-845d first. Its diff and timings then both run on release d6e082b. Ship c238c99 (st-1551 board update on main, no st-845d) or 27b80a2 after st-845d closes. A planner run (wf_ea83f647-c7b) is in flight and its plan will be recorded here.
- 2026-12-02T07:03:20.623Z: Verification ship ran 2026-12-02 (luminosity clock). Preflight at 06:57Z: release d6e082b, all four containers up (PostGIS and code healthy), 0 Dagster runs in progress, old PostGIS StopTimeout key absent (Docker default 10 s). deploy/ship.sh c238c9939c5d918ade1321a5d7b5e4afb9b1b157 ran 06:57:58Z to 06:58:45Z and exited 0. Migrate --no-deps had nothing to apply. CHECKPOINT ran 06:58:07.6 to 06:58:32.1 (24.4 s; write 0.115 s and sync 0.185 s for 41 buffers). Old PostGIS log (detached follower): fast shutdown request 06:58:35.198, shutdown checkpoint 06:58:36.333 to 06:58:44.099 (7.9 s, 14 buffers), then no 'database system is shut down' line. Docker events: SIGINT 06:58:35.199 and SIGKILL 06:58:45.216 (exit 137), the old 10 s timeout. New PostGIS log: 'database system was shut down at 2026-12-02 06:58:42 UTC', ready at 06:58:53.45, no recovery line. New StopTimeout is 60. Post-ship at 07:00Z: current is c238c99, images and git sha match, all healthy, 0 pending migrations, code location LOADED, schedules and sensor unchanged, run counts unchanged. Stack downtime about 41 s, against 19 min on 2026-11-28. Root cause of the kill: the unit has no ExecStop, so systemctl restart signals the foreground 'docker compose up' started on 2026-11-28 from the pre-st-1551 compose.yaml, which stops PostGIS with the old 10 s. The 60 s grace applies from the next restart. AC1, AC3 and the post-ship checks are met. AC2 is not met as written. Readings are kept outside the repo in the session scratchpad (st-f0bf/ship-readings.md).

## Questions

- 2026-12-02T07:03:20.691Z: The verification ship of c238c99 ran cleanly: exit 0, about 41 s of downtime, no crash recovery, and the new PostGIS stop timeout reads 60. AC2 is not met as written. The old container was stopped by the compose process started on 2026-11-28, which still carried the old 10 s timeout, so it was SIGKILLed 10 s after SIGINT. Its shutdown checkpoint had finished 1.1 s earlier (pg_control says shut down at 06:58:42), but the 'database system is shut down' line never appeared. This first ship could not exercise the 60 s grace, because that only applies from the next restart. Options: (a) Amend AC2 to the evidence we have: the fast shutdown request and a completed shutdown checkpoint in the old log, plus 'database system was shut down at' with no recovery in the new log. Record the SIGKILL. Check the 60 s path on the next ship that happens anyway (for example st-845d's). Then write the docs and close. (b) Approve one more restart now by re-running deploy/ship.sh c238c99 under the same time and run rules, about 40 s of downtime, any time before 2026-12-03T03:00Z except 15:20Z to 16:10Z. AC2 would then be judged on that restart. (c) Close with AC2 recorded as not met. Recommendation: (b), because it proves the 60 s path today at the cost of a 40 s restart with no runs in progress. Choose (a) if you would rather not restart for verification alone.
