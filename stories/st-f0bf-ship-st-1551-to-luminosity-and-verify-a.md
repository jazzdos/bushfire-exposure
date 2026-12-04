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

## Verified state (2026-12-04 12:55Z, worktree .worktrees/st-f0bf)

- Worktree branch story/st-f0bf is at 5a11dc5, equal to main (git rev-parse main = 5a11dc5c0c167a1a85089a05c02653423cf15cff). deploy/ship.sh in the worktree is the st-1551 version (`--no-deps` on migrate, CHECKPOINT between daemon-reload and restart); deploy/compose.yaml line 67 has `stop_grace_period: 60s`. ship.sh only needs the sha to be an ancestor of local main, so it runs from the worktree and ships the full sha of main at ship time.
- Luminosity (read-only at 12:54Z, `ssh luminosity`, BatchMode works): clock 12:54Z, release c238c9939c5d918ade1321a5d7b5e4afb9b1b157, code and PostGIS containers healthy, webserver and daemon up, PostGIS `.Config.StopTimeout` = 60 (set by the 2026-12-02 ship; the running compose process was started by that ship, so it carries the 60 s grace), json-file logging on PostGIS.
- AC1 was met by the 2026-12-02 ship of c238c99 and is not re-attempted. This plan carries AC2 (old PostGIS log: fast shutdown request then "database system is shut down", no SIGKILL, exit code 0 not 137), AC3 (new log no automatic recovery line, stop timeout 60), AC4 (docs) and AC5 (gates).
- Time rules for this ship: start only when the luminosity clock is after 04:30Z and before 15:00Z (never 01:50Z to 04:30Z, never 15:20Z to 16:10Z, ship takes about 1 minute), no Dagster run in progress, never interrupt a run. If the clock is outside the window, Task A returns without shipping and says the earliest start (after 04:30Z next day).
- scripts/scan-identity in the worktree prints lines only under stories/ (head shows st-445e:54, st-6527:17). Record the exact output to a scratchpad file before any docs edit; the output after edits must be byte-identical.
- tests/test_deploy_config.py::test_walkthrough_52_has_required_headings_in_order requires title `# 52 PostGIS clean restart`, no U+2014, and exactly the four H2 headings in order.
- Docker has no `HostConfig.StopTimeout`; the field is `.Config.StopTimeout`. Note this in the ops-log.

## Steps

1. Batch 1, Task A (ship and readings, no tracked-file changes, no commit). Read the clock and run state on luminosity, record the pre-ship readings, start a detached follower of the old PostGIS log and a docker events capture on luminosity, run `deploy/ship.sh <full main sha>` from the worktree, then read the new PostGIS log, stop timeout, release and health, confirm the deployed exposure_daily.sql sha256 equals the shipped commit's, copy the old log and events to the scratchpad, stop the followers and remove the files on luminosity. Output goes to /private/tmp/claude-501/s/467597011005/scratchpad/st-f0bf/ship2-readings.md. If the restart shows a SIGKILL or exit 137, stop and report (no second ship).
2. Batch 2, Task B (docs and gates, after A). Append one dated entry to docs/ops-log.md covering both ships; replace the "Verification ship: pending" paragraph under `## How to check` and the "Was this change shipped? Not yet" bullet in docs/walkthroughs/52-postgis-clean-restart.md; run db up, pytest, ruff, ruff format, mypy, scan-identity diff, and a grep for container names, IPs, home paths, ssh usernames and the MAP_KEY in the changed files. No commit.

## What the checks prove

- Old log with "received fast shutdown request" followed by "database system is shut down", plus docker events with exit code 0 and no kill, prove the 60 s grace works on the restart (AC2).
- New log without "automatic recovery" or "redo starts" lines, and new `.Config.StopTimeout` of 60, prove AC3.
- test_walkthrough_52_has_required_headings_in_order proves the walkthrough keeps its structure after the edit.
- scan-identity before/after byte-identical proves the docs add no identity lines (AC5). Full pytest, ruff and mypy pass proves nothing else regressed.
- sha256 of the deployed exposure_daily.sql equal to the shipped commit's proves the ship delivered the st-845d and st-970e SQL.

## Implementation Notes

- 2026-12-02T03:25:12.611Z: Released 2026-12-02 03:3xZ so the loop can run st-845d first. Its diff and timings then both run on release d6e082b. Ship c238c99 (st-1551 board update on main, no st-845d) or 27b80a2 after st-845d closes. A planner run (wf_ea83f647-c7b) is in flight and its plan will be recorded here.
- 2026-12-02T07:03:20.623Z: Verification ship ran 2026-12-02 (luminosity clock). Preflight at 06:57Z: release d6e082b, all four containers up (PostGIS and code healthy), 0 Dagster runs in progress, old PostGIS StopTimeout key absent (Docker default 10 s). deploy/ship.sh c238c9939c5d918ade1321a5d7b5e4afb9b1b157 ran 06:57:58Z to 06:58:45Z and exited 0. Migrate --no-deps had nothing to apply. CHECKPOINT ran 06:58:07.6 to 06:58:32.1 (24.4 s; write 0.115 s and sync 0.185 s for 41 buffers). Old PostGIS log (detached follower): fast shutdown request 06:58:35.198, shutdown checkpoint 06:58:36.333 to 06:58:44.099 (7.9 s, 14 buffers), then no 'database system is shut down' line. Docker events: SIGINT 06:58:35.199 and SIGKILL 06:58:45.216 (exit 137), the old 10 s timeout. New PostGIS log: 'database system was shut down at 2026-12-02 06:58:42 UTC', ready at 06:58:53.45, no recovery line. New StopTimeout is 60. Post-ship at 07:00Z: current is c238c99, images and git sha match, all healthy, 0 pending migrations, code location LOADED, schedules and sensor unchanged, run counts unchanged. Stack downtime about 41 s, against 19 min on 2026-11-28. Root cause of the kill: the unit has no ExecStop, so systemctl restart signals the foreground 'docker compose up' started on 2026-11-28 from the pre-st-1551 compose.yaml, which stops PostGIS with the old 10 s. The 60 s grace applies from the next restart. AC1, AC3 and the post-ship checks are met. AC2 is not met as written. Readings are kept outside the repo in the session scratchpad (st-f0bf/ship-readings.md).
- 2026-12-04T12:52:58.971Z: Jarrod's answer, 2026-12-04 12:5xZ: ship main to luminosity and judge AC2 on that restart (a new option beside a, b and c). Main (5a11dc5 or a later main commit) contains st-845d and st-970e; that is now intended. Since c238c99 the only shipped code change is src/fire_exposure/sql/transforms/exposure_daily.sql, with no migrations and no deploy changes, and the st-970e diff showed identical results on 382 dates. AC1 was met by the 2026-12-02 ship of c238c99 (contains st-1551, not st-845d) and stays met; its 'not st-845d' wording does not apply to this second ship. AC2 is judged on the old PostGIS log of this ship: the running compose now carries the 60 s stop_grace_period, so the fast shutdown should end with 'database system is shut down' before any SIGKILL. AC3 is re-checked on the new log. Same time and run rules: never 01:50Z to 04:30Z, never 15:20Z to 16:10Z, no Dagster run in progress, never interrupt a run; the ship must start by about 15:00Z or wait until after 04:30Z. docs/ops-log.md records both ships and walkthrough 52 records the result.
- 2026-12-04T13:35:35.906Z: Claim kept alive at 13:35Z: the second verification ship run is in progress.
- 2026-12-04T14:15:36.661Z: Claim kept alive at 14:15Z: the second verification ship run is in progress.
- 2026-12-04T14:55:37.401Z: Claim kept alive at 14:55Z: the second verification ship run is in progress.
- 2026-12-04T15:31:40.185Z: Ship 2 of main 5a11dc5 ran 12:56:06Z to 12:56:22Z (luminosity clock), exit 0. Old PostGIS: kill sig=2, 'database system is shut down', die exit=0, no SIGKILL. New PostGIS: no recovery lines. StopTimeout 60. Deployed exposure_daily.sql sha256 d65e3fb3... equals main. AC2 met on this ship. Committed 9170c77; running story done.

## Questions

- 2026-12-02T07:03:20.691Z: The verification ship of c238c99 ran cleanly: exit 0, about 41 s of downtime, no crash recovery, and the new PostGIS stop timeout reads 60. AC2 is not met as written. The old container was stopped by the compose process started on 2026-11-28, which still carried the old 10 s timeout, so it was SIGKILLed 10 s after SIGINT. Its shutdown checkpoint had finished 1.1 s earlier (pg_control says shut down at 06:58:42), but the 'database system is shut down' line never appeared. This first ship could not exercise the 60 s grace, because that only applies from the next restart. Options: (a) Amend AC2 to the evidence we have: the fast shutdown request and a completed shutdown checkpoint in the old log, plus 'database system was shut down at' with no recovery in the new log. Record the SIGKILL. Check the 60 s path on the next ship that happens anyway (for example st-845d's). Then write the docs and close. (b) Approve one more restart now by re-running deploy/ship.sh c238c99 under the same time and run rules, about 40 s of downtime, any time before 2026-12-03T03:00Z except 15:20Z to 16:10Z. AC2 would then be judged on that restart. (c) Close with AC2 recorded as not met. Recommendation: (b), because it proves the 60 s path today at the cost of a 40 s restart with no runs in progress. Choose (a) if you would rather not restart for verification alone.
