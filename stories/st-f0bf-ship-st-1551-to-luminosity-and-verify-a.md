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
updated: 2026-12-02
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

## Findings from exploring the worktree

- Worktree `.worktrees/st-f0bf`, branch `story/st-f0bf`, HEAD equals `main` equals `c238c9939c5d918ade1321a5d7b5e4afb9b1b157`. st-1551 (commits 73b3e0c, 27b80a2) is already merged on main. `story/st-845d` is NOT an ancestor of main, and `git log main -- src/fire_exposure/sql/transforms/exposure_daily.sql` shows only cf76718, 848a063, e56e0ab (no fd323fa). So main HEAD c238c99 is a valid ship sha (contains st-1551, not st-845d). Re-check at ship time in case main moved.
- `deploy/ship.sh` in the worktree is the st-1551 version (migrate has `--no-deps`; a CHECKPOINT step sits between `daemon-reload` and `systemctl --user restart`). `deploy/compose.yaml` has `stop_grace_period: 60s` on postgis. `ship.sh` requires the sha to be an ancestor of local `main`, so run it from this worktree (or the main checkout) with the 40-char sha.
- Luminosity currently (2026-12-02 03:25Z, `ssh -o BatchMode=yes luminosity` works) runs release d6e082b9..., 4 healthy containers, and the postgis container fire-exposure-postgis-1 uses json-file logging. TIME RULE: the clock read 03:25Z, inside the forbidden 02:10Z to 04:00Z window. The ship must wait until luminosity reads 04:00Z or later (aim 04:10Z or later) and must start and finish before 2026-12-03T03:00Z.
- Correction to the story text: `docker inspect` has no `HostConfig.StopTimeout`; the field is `.Config.StopTimeout`. The old container reads `<nil>` (Docker default 10 s); after the ship it must read 60. Use `docker inspect <container> --format '{{.Config.StopTimeout}}'`.
- Old log capture: the old postgis container is stopped and then recreated (config changed) by `compose up` during the systemd restart inside the ship, so its log is gone once ship.sh returns. Start a background `docker logs -f` follower writing to a file on luminosity BEFORE running ship.sh, so the shutdown lines are kept even after removal. Also copy the full `docker logs` of the old container immediately after the ship if it still exists.
- Walkthrough 52 currently says "Verification ship: pending in story st-f0bf..." under How to check, and the last "Likely questions" bullet says "Not yet" shipped. Both need updating. `tests/test_deploy_config.py::test_walkthrough_52_has_required_headings_in_order` requires the title `# 52 PostGIS clean restart`, no em dash (U+2014) and exactly the four H2 headings in order, so edit only text inside sections.
- `docs/ops-log.md` entries are `## YYYY-MM-DD Title` sections appended at the end; the newest is `## 2026-11-28 Shipped main for the OSM fallback` (use it as the template: Preflight, Ship, Restart and database recovery, Post-ship checks, Acceptance criteria). The Dagster-run and code-location checks used the webserver GraphQL endpoint and `dagster` CLI in the daemon container; reuse the commands in the 2026-11-25/28 entries.

## Steps

1. Preflight (read-only, on luminosity via `ssh luminosity`). Read the luminosity clock with `date -u`. Do not proceed until it is 04:00Z or later and before 2026-12-03T03:00Z. Record: deployed release (`readlink ~/projects/fire-exposure/current`, plus image tag on each container), container status and health, Dagster runs in progress (STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING; must be none, otherwise wait, never interrupt), run count by status, schedule states, and the postgis `.Config.StopTimeout` (expect nil, meaning the 10 s default).
2. Confirm the ship sha: `git -C <worktree> rev-parse main`; check `git merge-base --is-ancestor 73b3e0c <sha>`, `! git merge-base --is-ancestor fd323fa <sha>` and `git log <sha> -- src/fire_exposure/sql/transforms/exposure_daily.sql` lacks fd323fa. Run `deploy/ship.sh --dry-run <sha>` and confirm `--no-deps` on migrate and the CHECKPOINT line before the restart.
3. Start the old-log follower on luminosity, in the background, detached (for example `ssh luminosity 'nohup docker logs -f fire-exposure-postgis-1 --since 0s > ~/logs/fire-exposure/old-postgis-<date>.log 2>&1 &'`) after saving the container's full current log with a `docker logs` redirect to a second file. Record the clock reading.
4. Run `deploy/ship.sh <sha>` from the worktree. Note start and end clock readings (use luminosity `date -u` immediately before and after). Expect exit 0. If it fails before the restart, stop and diagnose with kit:debugging; do not retry blindly and never interrupt a Dagster run.
5. Post-ship checks. From the old-log file confirm the order: a "received fast shutdown request" line followed by "database system is shut down", with no kill mid-checkpoint. On the new container (new id): `docker logs` and grep for automatic recovery lines ("database system was not properly shut down; automatic recovery in progress", "redo starts at", "syncing data directory"); expect none and a normal "database system is ready to accept connections". Read `.Config.StopTimeout` and expect 60. Confirm `current` points at the shipped sha, the code, webserver and daemon containers run the image for that sha, all healthy, migrations pending 0, the code location `fire_exposure` loads (GraphQL workspace entry LOADED), schedules and sensor unchanged, run count equal to before, and no run in progress. Record stack downtime (restart start to healthy).
6. Write the `docs/ops-log.md` entry, `## 2026-12-02 Verified the clean PostGIS restart with a ship of main` (use the actual date), following the 2026-11-28 entry layout. Include: shipped sha and previous release, preflight readings (clock before, release, health, runs in progress, old StopTimeout), ship start and end times and exit code, old-log lines proving fast shutdown then "database system is shut down", new-log recovery grep result (none), new StopTimeout 60, post-ship checks, an acceptance-criteria list for the story, and a note that the story text's `HostConfig.StopTimeout` is really `Config.StopTimeout`. No container names or ids, IPs, home paths, ssh usernames or the MAP_KEY: refer to "the PostGIS container", "the code container", "luminosity", and use `~`-free relative descriptions such as "the logs directory on luminosity". Quote log lines only after removing any container id, IP or path.
7. Update `docs/walkthroughs/52-postgis-clean-restart.md`: replace the "Verification ship: pending..." paragraph under `## How to check` with the result (shipped sha, date, the two log findings, new stop timeout 60, pointer to the ops-log entry) and the commands used to read them, written without container names; update the last bullet under `## Likely questions` from "Not yet" to the shipped fact. Keep the title and the four H2 headings unchanged, no em dashes.
8. Run the gates in the worktree with Colima up and `scripts/db-up` run: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity`, whose output must be exactly the 6 baseline lines in `stories/` board files (st-445e:54, st-6527:17 three times, st-6527:33, st-a4a6:187) with none from `docs/`. Also grep the two edited files for container names (`fire-exposure-`), IPs, `/Users`, the ssh username and `MAP_KEY` values. Commit on `story/st-f0bf` with the required attribution trailer. Do not merge or push.

## What the checks prove

- `tests/test_deploy_config.py::test_walkthrough_52_has_required_headings_in_order` proves walkthrough 52 keeps its structure after the edit.
- The ship itself proves the story's runtime criteria: old log (fast shutdown, then clean shutdown), new log (no automatic recovery), `Config.StopTimeout` 60.
- `scripts/scan-identity` proves the ops-log entry and walkthrough add no identity lines.

No source code or test changes are needed; the work is operational plus two doc edits.

## Addendum (orchestrator, 2026-12-02)

- This plan was written while st-f0bf was briefly claimed. The loop ran st-845d first, so main will contain st-845d when this story runs. Ship c238c9939c5d918ade1321a5d7b5e4afb9b1b157 by its full sha, not main HEAD. It is on main, contains st-1551 and does not contain st-845d. Re-check both with merge-base before the ship.
- The scan-identity baseline count in step 8 is stale. It is the set of lines from files under stories/ at ship time; record it before editing and confirm docs/ adds none.
- Re-run the planner at claim time per the workflow. This plan is the starting point.

## Implementation Notes

- 2026-12-02T03:25:12.611Z: Released 2026-12-02 03:3xZ so the loop can run st-845d first. Its diff and timings then both run on release d6e082b. Ship c238c99 (st-1551 board update on main, no st-845d) or 27b80a2 after st-845d closes. A planner run (wf_ea83f647-c7b) is in flight and its plan will be recorded here.

## Questions
