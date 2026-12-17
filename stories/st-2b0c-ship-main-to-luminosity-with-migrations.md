---
id: st-2b0c
title: Ship main to luminosity with migrations 7201 and 7301
type: chore
priority: P1
depends_on: []
touches: [docs/ops-log.md, docs/runbooks/ship.md, docs/walkthroughs/84-main-shipped-2026-12-17.md, tests/test_main_shipped_records.py]
exclusive: false
created: 2026-12-17
updated: 2026-12-17
---

## Description

Jarrod approved the ship on 2026-12-17. luminosity runs release 28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece (shipped 2026-12-09, recorded in the ops-log section 2026-12-17 Off-site sync shipped, first copy confirmed and restored). Merged on main since then, with code effect: st-3975 (data/postal_areas.geojson in the published site), st-6881 (migration 7201_meta_append_only.sql: append-only triggers on meta.fetch_log and meta.verify), st-d8eb (migration 7301_first_reported_latest_views.sql: views restricted to profile default), st-88bf and st-e9eb (restore check and live restore), st-9797 (docstring). st-7a3d changes only the local test script.

Ship the 40-character sha of main at the time of the ship (record it) once with deploy/ship.sh after a clean --dry-run of the same sha, as the ship runbook docs/runbooks/ship.md describes. Rules: act only from 04:30Z to 15:00Z by the luminosity clock (ssh luminosity 'date -u'); never from 01:50Z to 04:30Z or 15:20Z to 16:10Z; never with a Dagster run in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING; never interrupt a run. The ship is one-shot: reviewers and fixers never repeat it and judge the readings only. No manual partition or site run, no hand upload to the site bucket, no CloudFront invalidation, no change to the backup bucket. Never print, log or save AWS keys, MAP_KEY, FIRE_EXPOSURE_DSN, POSTGRES_PASSWORD, DISCORD_WEBHOOK_URL, the op token or any container environment.

Rollback (only if the stack is unhealthy after the ship): docs/runbooks/rollback.md, repointing current to the release directory 28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece. The planner confirms before the ship that the 28d39d3 code runs correctly against the schema after migrations 7201 and 7301 (neither migration is reversed by a rollback). If that is not clear, the plan returns unimplementable with the question.

The public site check for st-3975 waits for the first daily run after the ship and is a separate story. The walkthrough number is 84.

## Acceptance Criteria

- [ ] The sha of main is shipped once with deploy/ship.sh after a clean --dry-run of the same sha; inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress
- [ ] The ship output shows migrations 7201_meta_append_only and 7301_first_reported_latest_views applied and the migration record on luminosity lists both afterwards
- [ ] After the ship current points at the new release; the code container reports the shipped sha; all four containers are up with postgis and code healthy; the code location is LOADED; schedules and sensors are as before the ship
- [ ] docs/ops-log.md has one new section with the preflight and post-ship readings and docs/walkthroughs/84-main-shipped-2026-12-17.md has the four walkthrough H2 headings; a records test pins both
- [ ] uv run pytest -q and the lint gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

## Verification done by the planner (in worktree .worktrees/st-2b0c, main = HEAD = e128a01f261564246f744187a01ea89b57fe6da0)

Rollback-compatibility question (28d39d3 code against the schema after migrations 7201 and 7301): CLEAR, so the story is implementable.
- 7201_meta_append_only.sql adds BEFORE UPDATE/DELETE/TRUNCATE triggers on meta.fetch_log and meta.verify. `git grep` of the 28d39d3 tree (src, excluding migrations) finds no UPDATE, DELETE FROM or TRUNCATE statement anywhere. The old code only INSERTs into meta.fetch_log (landing.py record_fetch) and meta.verify (verify.py), and SELECTs from them and from meta.verify_latest. INSERT is unaffected by the triggers.
- 7301_first_reported_latest_views.sql drops and recreates mart.exposure_first_reported and mart.exposure_latest with the same column list. The 28d39d3 code references neither view (only mart.exposure_current, mart.exposure_history and mart.exposure_history_version; "exposure_latest" in site.py is only a CSV/GeoJSON file name). Same columns, so nothing breaks.
- Migrations run (ship step 5) before `current` is repointed and with no Dagster run in progress, so the old stack never meets a half-applied schema. A rollback to 28d39d3 therefore runs correctly against the post-7201/7301 schema.
- Luminosity read-only check at planning time: clock Thu 17 Dec 08:19Z (inside 04:30Z to 15:00Z), `current` -> releases/28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece.
- Code since 28d39d3 under src/deploy: publish (postal_areas.geojson), checks.py, cli/check.py, ref_load_osm.py, load/buildings.py, s3.py, deploy/backup/{install.sh,inventory.sql,restore-test.sh}, two migrations. ship.sh does not install the backup scripts; runbook step 3 does, when backup scripts changed. They changed (st-88bf: restore-test.sh, inventory.sql, install.sh; no timer unit changed), so after the health check `deploy/backup/install.sh` runs once from the new release, guarded by the timer and service checks, and the ops log records it.

## Steps

Batch 1 (live, one-shot, sequential, executed once by one worker) then batch 2 (records).

1. Preflight on luminosity (read-only): `git rev-parse main` (40-char SHIP_SHA) and `git merge-base --is-ancestor`; `ssh luminosity 'date -u'` must be 04:30Z to 15:00Z with at least 90 minutes before the next daily_refresh tick and clear of 15:20Z to 16:10Z and the next fire-exposure timer (`systemctl --user list-timers`); Dagster GraphQL (read-only) shows 0 runs in STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING, location LOADED, and record schedule and sensor states; `readlink current`, `docker ps` for the project, `fire-exposure.service` ActiveState/NRestarts, `meta.schema_migrations` rows (expect 12 rows ending 3801, no 7201/7301).
2. `deploy/ship.sh --dry-run SHIP_SHA` (expect exit 0, 9 lines); recheck clock and runs; then `deploy/ship.sh SHIP_SHA` exactly once; capture output (check for 7201_meta_append_only and 7301_first_reported_latest_views applied, scan for secrets without printing values). On failure stop and report; roll back (docs/runbooks/rollback.md, repoint to releases/28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece) only if the stack is unhealthy.
3. Post-ship readings: current -> releases/SHIP_SHA; images fire-exposure:SHIP_SHA; four containers up, postgis and code healthy; FIRE_EXPOSURE_GIT_SHA equals SHIP_SHA in the code container (read only that variable); fire-exposure.service active NRestarts 0; meta.schema_migrations lists 7201 and 7301 (14 rows); no PostGIS recovery line; Dagster location LOADED, 0 runs in progress, schedules/sensors unchanged.
3b. Install the changed backup scripts once from the new release (`bash ~/projects/fire-exposure/current/deploy/backup/install.sh`), only when no backup, restore-test or offsite service is active and no fire-exposure timer is due within 30 minutes; then confirm the installed restore-test.sh and inventory.sql equal the release copies and list the timers.
4. Records (batch 2): add one section to docs/ops-log.md, add docs/walkthroughs/84-main-shipped-2026-12-17.md with the four H2 headings, add tests/test_main_shipped_records.py (copy of tests/test_offsite_shipped_records.py structure) pinning both; update the "Last exercised" line of docs/runbooks/ship.md; run gates and identity scans.

## What the tests prove
- tests/test_main_shipped_records.py: the ops-log heading occurs once and after the 2026-12-17 Runbook checks exercised section; the section contains the shipped sha, deploy/ship.sh, --dry-run, both migration names, the preflight/post-ship needles, and is identity-safe (no em dash, no IPs, home paths, @, keys); walkthrough 84 starts with its title, has exactly the four H2 headings, references docs/ops-log.md and the test, and is identity-safe.
- Existing suites (test_runbooks_exercised_records, test_architecture_doc, etc.) still pass after the ship.md edit.
- Gates: `uv run pytest -q` (once, in the build runner's final verification), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history` print nothing.

## Implementation Notes

## Questions
