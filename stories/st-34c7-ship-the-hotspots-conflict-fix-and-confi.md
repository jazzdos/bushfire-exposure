---
id: st-34c7
title: Ship the hotspots conflict fix and confirm 2026-12-04 loads
type: chore
priority: P1
depends_on: [st-5b19]
discovered_from: st-5b19
touches: [README.md, docs/images/live-site.png, docs/ops-log.md, docs/walkthroughs/35-readme.md, docs/walkthroughs/63-hotspots-fix-shipped.md, stories/st-12b3-finish-the-readme-for-the-public-repo.md, stories/st-34c7-ship-the-hotspots-conflict-fix-and-confi.md, tests/test_hotspots_fix_shipped_records.py, tests/test_readme_links.py, tests/test_readme_walkthrough.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-08
---
# Ship the hotspots conflict fix and confirm 2026-12-04 loads

## Description

Story st-5b19 changes `validate_slice` in `src/fire_exposure/load/hotspots.py` so that same-id FIRMS rows with differing values keep the higher-confidence, then higher-FRP row (a WARNING and a `conflicts_resolved` count) instead of refusing the body. That refusal failed the `hotspots` step for partition 2026-12-04 on the 2026-12-05, 12-06 and 12-07 ticks (one NOAA-20 body with two conflicting pairs), so 2026-12-04 has no hotspot slices and no exposure rows. Jarrod approved on 2026-12-07 shipping main once as soon as st-5b19 merges, inside 04:30Z to 15:00Z, with no manual partition run. Each daily tick covers the five days before the tick date, so the 2026-12-08 and 2026-12-09 ticks both cover 2026-12-04. The same ship puts the st-550e Emergency WA notice on the live site through the next sensor-requested site run. `deploy/ship.sh` ships only main commits, so this is a follow-up to st-5b19.

## Acceptance Criteria

- [ ] Main (containing st-5b19) is shipped once with `deploy/ship.sh <40-char sha>` after a clean `--dry-run`, with the preflight and post-ship readings recorded: luminosity clock inside 04:30Z to 15:00Z, 0 runs in progress, no schedule tick within 90 minutes, stack healthy after, `current` and the code image at the shipped sha, code location LOADED, schedules and sensors (including `site_after_daily` RUNNING) unchanged.
- [ ] After the first daily tick that follows the ship, the 2026-12-04 `daily_refresh` run is SUCCESS, `core.hotspot_slice` holds all three sensors for 2026-12-04, the exposure mart has 2026-12-04 rows, and the conflicts resolved for that body (expected 2) are recorded from the run's logs or metadata.
- [ ] The sensor-requested site run for that tick succeeded and the live `index.html` on the distribution contains the `emergency-wa-notice` element and the Emergency WA link.
- [ ] `docs/ops-log.md` has a section `## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` (date of the confirming tick if later) and `docs/walkthroughs/63-hotspots-fix-shipped.md` exists with the four walkthrough H2 sections, and a test pins both.
- [ ] `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Orchestrator context (2026-12-07, from the worker session)

- Two segments, like st-168e: segment A ships (inside 04:30Z to 15:00Z on the day st-5b19 merges, or the next day after 04:30Z); segment B reads the results after the next daily tick (02:17Z, five partition runs) has finished and the sensor's site run is done. Agents never wait for hours; the orchestrator schedules segment B.
- Reach the host with `ssh luminosity`. Never act from 01:50Z to 04:30Z or 15:20Z to 16:10Z. Never act with a Dagster run in progress and never interrupt a run. The ship is one-shot, never retried; roll back to the previous release only if the stack is unhealthy, once. No manual partition run, no manual site run, no S3 upload or CloudFront invalidation by hand. If 2026-12-04 still fails after the 2026-12-09 tick, record the readings and return needsHumanInput.
- Precedents: st-168e segment A and B readings and helpers in `/private/tmp/claude-501/s/467597011005/scratchpad/st-168e/` (gq-remote.sh for read-only GraphQL through the webserver container), st-2bfd and st-168e ops-log sections and their record tests.
- Never print or save secrets or any container environment (MAP_KEY, DSN, POSTGRES_PASSWORD, AWS keys). Tracked files never hold an IP, a home path, an email, an ssh username or a 12-digit number. No em dashes in prose.
- Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. Colima and the test database are running on lux.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.

## Implementation Plan

## Plan for st-34c7 (ship st-5b19's hotspots conflict fix, confirm 2026-12-04 loads)

### Verified facts (planner, 2026-12-07 13:33Z luminosity clock, read-only)
- Worktree `.worktrees/st-34c7` HEAD = main = `b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`; it contains st-5b19 (`conflicts_resolved` in `src/fire_exposure/load/hotspots.py` and `src/fire_exposure/cli/hotspots.py`) and st-550e (`emergency_notice_html()` with `id="emergency-wa-notice"` in `src/fire_exposure/publish/render.py`).
- Luminosity `current` = releases/6d070698ae23648d11606a09768134a4bd296800. Dagster at 13:33Z: 0 runs in progress, location `fire_exposure` LOADED, `daily_refresh` and `osm_monthly` RUNNING (next daily tick 2026-12-08T02:17Z), `sp_catchup` and `verify_dea_weekly` STOPPED, sensors `run_failure_alert` and `site_after_daily` RUNNING. Nearest fire-exposure systemd timer is the backup at 15:30Z (02:30 AEDT). So segment A can run today if started by 14:30Z; otherwise 2026-12-08 after 04:30Z.
- `deploy/ship.sh [--dry-run] <sha>` runs locally, `git archive` to luminosity, builds, migrates, switches `current`, restarts `fire-exposure.service`. It requires the sha to be an ancestor of local `main`.
- Read-only helpers already built and tested in `/private/tmp/claude-501/s/467597011005/scratchpad/st-34c7/`: `gq.sh '<graphql>'` (GraphQL through the webserver container, prints JSON then a few container-status lines), `db.sh < sql` (read-only psql in the postgis container via the host's backup helper `pg`, `-At -F '|'`), `q1.gql` (in-progress runs, location, schedules with next tick, sensors), `q2.gql` (runs by tick tag), `q3.gql` (event log with materialization metadata). Precedent readings: `/private/tmp/claude-501/s/467597011005/scratchpad/st-168e/segment-a-readings.md` and `segment-b-readings.md`.
- Record precedent: `tests/test_site_live_records.py` (ops-log heading, needles, identity-safe checks, walkthrough headings), `tests/test_hotspots_partition_failure_records.py`, `docs/ops-log.md` sections `## 2026-12-06 Site publisher shipped and live site confirmed` and `## 2026-12-07 Daily hotspots failure for partition 2026-12-04` (last section of the file today), `docs/walkthroughs/59-site-live.md`, `62-hotspots-partition-failure.md`. Latest walkthrough is 62, so this story's is 63.
- Data readings: `core.hotspot_slice` has no 2026-12-04 rows; `mart.exposure_daily` has none for 2026-12-04 (rows exist for 12-03, 12-05, 12-06). `meta.run.counts->'loaded'->'<sensor>'->>'conflicts_resolved'` and the Dagster `hotspots` materialization metadata `loaded` carry the count. Sensor names are `VIIRS_NOAA20`, `VIIRS_NOAA21`, `MODIS`.

### Timing (the orchestrator launches each batch separately; agents never wait for hours)
- Batch 0 (task A, ship): run today only if the luminosity clock is before 14:30Z with all guards; else 2026-12-08 after 04:30Z. One-shot ship, never retried.
- Batch 1 (task B, readings, read-only): confirming tick T is 2026-12-08 if the ship was on 2026-12-07, otherwise 2026-12-09 (the 12-08 tick runs old code and fails 12-04 again, expected). Run after 04:30Z on T, after the five daily runs and the sensor's site run have finished. If shipped today and 2026-12-04 still fails on T=12-08, B records and says RETRY_AFTER_2026-12-09 (the 12-09 tick still covers 12-04); if it fails on the 12-09 tick the story returns needsHumanInput.
- Batch 2 (task C, records): red test, ops-log section, walkthrough 63, gates. Runs only after B reports OK.

### Steps
1. (A) Preflight read-only on luminosity and locally, `deploy/ship.sh --dry-run b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3` exit 0, then one backgrounded `deploy/ship.sh <sha>`; post-ship health and unchanged schedules and sensors. Output: `segment-a-readings.md` in the scratch dir. No repo edits.
2. (B) Read-only: tick T runs (five `daily_refresh` partition runs plus the sensor's `site:T` run), the 2026-12-04 run SUCCESS, `core.hotspot_slice` three sensors for 2026-12-04, `mart.exposure_daily` and `mart.exposure_computed` rows for 2026-12-04, conflicts resolved from `meta.run` counts and Dagster metadata (expected 2 for VIIRS_NOAA20), WARNING lines if captured, live `index.html` contains `emergency-wa-notice` and the Emergency WA link, direct S3 still 403, 0 runs in progress. Output: `segment-b-readings.md`.
3. (C) New `tests/test_hotspots_fix_shipped_records.py` (modelled on `tests/test_site_live_records.py`): pins the ops-log heading once, after the 2026-12-07 hotspots failure section; parametrized needles (shipped sha, `deploy/ship.sh`, `--dry-run`, `conflicts_resolved`, `core.hotspot_slice`, `mart.exposure_daily`, `VIIRS_NOAA20`, `emergency-wa-notice`, `www.emergency.wa.gov.au`, `site_after_daily`, the 2026-12-04 run id, `### Acceptance criteria`); identity-safety (no em dash, no 12-digit number, no IP other than 127.0.0.1, no `/Users/`, `/home/`, `@`, AWS key, secret assignments); walkthrough 63 title `# 63 Hotspots fix shipped` and the four H2 headings in order, plus needles `docs/ops-log.md`, `62-hotspots-partition-failure.md`, `conflicts_resolved`, `deploy/ship.sh`. Run it first and see it fail (missing section, missing file). Then append the ops-log section `## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` (date of the confirming tick) at the end of `docs/ops-log.md` and create `docs/walkthroughs/63-hotspots-fix-shipped.md`; test goes green. No earlier ops-log section is edited. What the test proves: the records exist, carry the readings, and leak no identity or secrets.
4. (C) Gates: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` prints nothing. Agents do not commit; the orchestrator commits. Board files under `stories/` are not touched.

### Stop conditions
- Main moved from b4332c4 before the ship, any guard fails, ship fails, or the stack is unhealthy: record, roll back once to 6d070698ae23648d11606a09768134a4bd296800 only if unhealthy, and report. 2026-12-04 still failing after the 2026-12-09 tick: record readings and return needsHumanInput.

## Implementation Notes

- 2026-12-07T14:13:04.273Z: lease heartbeat 2026-12-07T14:13Z: work in progress
- 2026-12-07T14:53:04.690Z: lease heartbeat 2026-12-07T14:53Z: work in progress
- 2026-12-07T15:33:05.053Z: lease heartbeat 2026-12-07T15:33Z: work in progress
- 2026-12-07T16:07:37.328Z: Segment A done 2026-12-07 13:37Z (SEGMENT A: OK): shipped main b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3 once, rc 0, stack healthy by 13:37:59Z, current and images at the sha, NRestarts 0, location LOADED, schedules and sensors unchanged, 0 in progress, no rollback. Segment B after the 2026-12-08 tick, from 04:35Z.
- 2026-12-07T16:13:05.253Z: lease heartbeat 2026-12-07T16:13Z: work in progress
- 2026-12-07T16:53:05.435Z: lease heartbeat 2026-12-07T16:53Z: work in progress
- 2026-12-07T17:33:05.713Z: lease heartbeat 2026-12-07T17:33Z: work in progress
- 2026-12-07T18:13:05.913Z: lease heartbeat 2026-12-07T18:13Z: work in progress
- 2026-12-07T18:53:06.144Z: lease heartbeat 2026-12-07T18:53Z: work in progress
- 2026-12-07T19:33:06.375Z: lease heartbeat 2026-12-07T19:33Z: work in progress
- 2026-12-07T20:13:06.573Z: lease heartbeat 2026-12-07T20:13Z: work in progress
- 2026-12-07T20:53:06.794Z: lease heartbeat 2026-12-07T20:53Z: work in progress
- 2026-12-07T21:33:07.005Z: lease heartbeat 2026-12-07T21:33Z: work in progress
- 2026-12-07T22:13:07.199Z: lease heartbeat 2026-12-07T22:13Z: work in progress
- 2026-12-07T22:53:07.426Z: lease heartbeat 2026-12-07T22:53Z: work in progress
- 2026-12-07T23:33:07.665Z: lease heartbeat 2026-12-07T23:33Z: work in progress
- 2026-12-08T00:13:07.888Z: lease heartbeat 2026-12-08T00:13Z: work in progress
- 2026-12-08T00:53:08.109Z: lease heartbeat 2026-12-08T00:53Z: work in progress
- 2026-12-08T01:33:08.311Z: lease heartbeat 2026-12-08T01:33Z: work in progress
- 2026-12-08T02:13:08.518Z: lease heartbeat 2026-12-08T02:13Z: work in progress
- 2026-12-08T02:53:08.779Z: lease heartbeat 2026-12-08T02:53Z: work in progress
- 2026-12-08T03:33:09.018Z: lease heartbeat 2026-12-08T03:33Z: work in progress
- 2026-12-08T04:13:09.245Z: lease heartbeat 2026-12-08T04:13Z: work in progress
- 2026-12-08T04:53:09.464Z: lease heartbeat 2026-12-08T04:53Z: work in progress
- 2026-12-08T05:33:09.660Z: lease heartbeat 2026-12-08T05:33Z: work in progress
- 2026-12-08T06:13:09.859Z: lease heartbeat 2026-12-08T06:13Z: work in progress
- 2026-12-08T06:53:10.090Z: lease heartbeat 2026-12-08T06:53Z: work in progress
- 2026-12-08T07:33:10.327Z: lease heartbeat 2026-12-08T07:33Z: work in progress
- 2026-12-08T08:13:10.558Z: lease heartbeat 2026-12-08T08:13Z: work in progress
- 2026-12-08T08:53:10.780Z: lease heartbeat 2026-12-08T08:53Z: work in progress
- 2026-12-08T09:33:10.995Z: lease heartbeat 2026-12-08T09:33Z: work in progress
- 2026-12-08T10:13:11.188Z: lease heartbeat 2026-12-08T10:13Z: work in progress
- 2026-12-08T10:53:11.419Z: lease heartbeat 2026-12-08T10:53Z: work in progress
- 2026-12-08T11:33:11.634Z: lease heartbeat 2026-12-08T11:33Z: work in progress
- 2026-12-08T11:54:42.413Z: 2026-12-08 11:55Z: Segment B finished SEGMENT B: OK at 11:34Z to 11:35Z (tick T 2026-12-08; the 2026-12-04 run SUCCESS; conflicts_resolved 2 for VIIRS_NOAA20), and both reviews approved it. lux then rebooted at about 11:50Z during segment C. The reboot cleared the session scratchpad, so the readings files were recovered from the segment C agent transcript. Segment C will be rerun.
- 2026-12-08T12:35:47.140Z: Lease heartbeat: segment C build running in the orchestrator session.
- 2026-12-08T13:15:47.439Z: Lease heartbeat: segment C build running in the orchestrator session.
- 2026-12-08T13:55:47.692Z: Lease heartbeat: segment C build running in the orchestrator session.
- 2026-12-08T14:02:09.440Z: Records committed as c1e3c74 on story/st-34c7: ops-log section, walkthrough 63 and the records test (red in a HEAD worktree, then 29 passed). Build verification: 1371 passed, 1 skipped, 3 deselected; ruff, format and mypy clean; scan-identity silent. Not in the ops log: a first segment B launch at 2026-12-08 04:37Z could not reach luminosity because Tailscale was stopped on lux, and it took no readings. Tailscale was started at Jarrod's go-ahead, and the readings were taken at 11:34Z to 11:35Z. Running story done.
