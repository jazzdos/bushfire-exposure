---
id: st-168e
title: Ship the site publisher and confirm the live site
type: chore
epic: st-074d
priority: P2
depends_on: [st-bd54]
discovered_from: st-bd54
touches: [docs/ops-log.md, docs/walkthroughs/59-site-live.md, docs/walkthroughs/60-emergency-wa-notice.md, src/fire_exposure/publish/render.py, src/fire_exposure/publish/templates/index.html, src/fire_exposure/publish/templates/status.html, stories/st-168e-ship-the-site-publisher-and-confirm-the.md, stories/st-470e-remove-the-old-postgis-data-directory-fr.md, stories/st-550e-point-site-readers-to-emergency-wa-for-c.md, stories/st-bd54-publish-the-site-to-s3-after-each-daily.md, tests/test_emergency_wa_walkthrough.py, tests/test_publish.py, tests/test_site_live_records.py]
exclusive: false
created: 2026-12-06
updated: 2026-12-07
---
## Description

Split from st-bd54 with Jarrod's approval on 2026-12-06. st-bd54 adds the S3 client, the unpartitioned Dagster `site` asset, the `site_after_daily` sensor (registered stopped) and the site-key wiring, but its first acceptance criterion needs a live run on luminosity, and `deploy/ship.sh` ships only commits on main. This story does the live part once st-bd54 is merged.

- Ship main (containing st-bd54) once with `deploy/ship.sh`, inside the ship window 04:30Z to 15:00Z, never from 01:50Z to 04:30Z or 15:20Z to 16:10Z, and never while a Dagster run is in progress.
- Launch the `site` job once from the Dagster UI or CLI on luminosity, then start the `site_after_daily` sensor so later daily ticks publish on their own.
- Check the live site through CloudFront (`dezbazxl8aqhc.cloudfront.net`, distribution `EOI8ASOXCUZUN`) and record it.
- Never print or save the site key, the MAP_KEY, the DSN, POSTGRES_PASSWORD or a container environment. Tracked files get no AWS account id, IP, home path or ssh username.

## Acceptance Criteria

- [ ] After the manually launched `site` run succeeds, `curl -s -o /dev/null -w '%{http_code}' https://dezbazxl8aqhc.cloudfront.net/index.html` prints 200 and `https://dezbazxl8aqhc.cloudfront.net/status.json` shows that run's date.
- [ ] The direct S3 URL for `index.html` in the site bucket still returns 403.
- [ ] The `site_after_daily` sensor is running on luminosity, and after the next `daily_refresh` tick finishes it has requested exactly one `site` run with run key `site:<tick date>`.
- [ ] A dated `docs/ops-log.md` entry records the ship, the site run, both curl results and the sensor state, with no em dash, IP or 12-digit number.
- [ ] `docs/walkthroughs/59-site-live.md` exists with the four walkthrough headings in order.

## Implementation Plan

## Verified against the worktree (main head 6d070698ae23648d11606a09768134a4bd296800, st-bd54 merged)

- `src/fire_exposure/orchestration/definitions.py`: `site` asset (unpartitioned, no config; the run id is the CloudFront invalidation reference), `site_job = define_asset_job("site_job", selection=[site])`, `daily_refresh` tags each RunRequest `fire_exposure/tick_date`, `site_after_daily` sensor (STOPPED by default, 300 s minimum interval, run key `site:<\tick>`, cursor = last requested tick). `complete_tick` ignores runs that lack the tick tag, so today's 2026-12-06 runs (old code) cannot trigger it. First evaluation after start must therefore be a SkipReason ("no daily tick has finished since the last site publish"). Once the 2026-12-07 tick has 5 distinct partitions and all runs finished, it requests exactly one `site` run with key `site:2026-12-07` and cursor `2026-12-07`.
- `deploy/compose.yaml` code service carries `SITE_AWS_*` (from `.env.tpl` via `op run`) and the three `FIRE_EXPOSURE_SITE_*` literals (bucket jazzdos-fire-exposure-site, distribution EOI8ASOXCUZUN, ap-southeast-2). `deploy/workspace.yaml` loads location `fire_exposure` over gRPC from `code`; the webserver container has the instance and serves GraphQL on localhost:3000, which is the proven path (st-2bfd `dagster-q.sh`). `DefaultRunLauncher` runs the run inside the `code` container, which has the site env. Launch method chosen: GraphQL `launchRun` for `site_job` through the webserver container (no CLI, no env exposure, no file left on luminosity). Dagster is 1.13.31; the Definitions repository name is normally `__repository__`, to be confirmed by a read-only query before launching.
- `deploy/ship.sh <sha>` needs main ancestry, runs migrate, switches `current`, restarts `fire-exposure.service`. The image rebuilds (uv.lock and pyproject changed: boto3), so expect a longer build than st-2bfd's.
- `site` publishes via `publish.publish` then `s3.sync_tree` then `s3.invalidate`; `status.json` carries `latest_date` and `last_daily_run`.
- Existing record tests: `tests/test_site_records.py` (H4 ops-log section) and `tests/test_site_walkthrough.py` (walkthrough 33) are the pattern for the new tests. `docs/ops-log.md` ends with the 2026-12-06 H4 section. `docs/walkthroughs/59-site-live.md` does not exist.
- No code or migration changes are needed. The story is ops plus records.

## Two segments (the orchestrator launches batch 0 and batches 1 to 3 separately)

Segment A, batch 0, one task, ops only, no repo edits. Scratch dir `/private/tmp/claude-501/s/467597011005/scratchpad/st-168e/`. Readings in `segment-a-readings.md`, ending `SEGMENT A: OK` or a failure line.
1. Preflight read-only: luminosity clock in 04:30Z to 13:00Z, no timer within 20 min, 0 Dagster runs in progress, stack healthy, release 60e7819, repository name, baseline run counts, 0 runs carrying the tick tag, both direct curls 403. Local: pinned sha is an ancestor of main, `deploy/ship.sh --dry-run` rc 0.
2. Ship the pinned sha once (backgrounded with an rc file so a tool timeout never causes a second ship).
3. Post-ship health poll, names-only check that the code container has the five site variables set, Dagster loads `site_job`, `site` and `site_after_daily` (STOPPED), schedules unchanged. Rollback once only if the stack is unhealthy.
4. Launch `site_job` once through GraphQL `launchRun`, poll to a terminal status, record the run id and the materialization metadata (uploaded, unchanged, deleted, latest_date).
5. AC1 and AC2 curls: index.html 200 (poll up to 5 min for the invalidation), status.json content against the run's latest_date, direct S3 index.html 403.
6. Start `site_after_daily` once, record its first evaluation (must be a skip, no run requested, run count unchanged), sensor state RUNNING.

Segment B, batches 1 to 3, after 2026-12-07 04:30Z.
- Batch 1 (ops readings, read-only): the 2026-12-07 tick finished, exactly one sensor-requested run with run key `site:2026-12-07`, it succeeded, CloudFront status.json shows it, sensor still RUNNING. Readings in `segment-b-readings.md` ending `SEGMENT B READINGS: OK`.
- Batch 2 (red tests): `tests/test_site_live_records.py` pins the new ops-log section heading `## 2026-12-06 Site publisher shipped and live site confirmed` (shipped sha, `deploy/ship.sh`, `site_job`, `site_after_daily`, `site:2026-12-07`, `dezbazxl8aqhc.cloudfront.net`, `status.json`, `index.html`, `200`, `403`, "exactly one", identity safety: no em dash, 12-digit number, IP other than 127.0.0.1, `/Users/`, `/home/`, `@`, AWS key pattern) and `docs/walkthroughs/59-site-live.md` (title `# 59 Site live`, the four H2 headings in order, same safety checks, mentions `site:2026-12-07`). The tests fail first because the records do not exist.
- Batch 3 (green and gates): write the ops-log entry and walkthrough 59 from both readings files, then run `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy` and `scripts/scan-identity`.

## What each test proves
- Ops-log tests: the entry exists once under the pinned heading, records the ship sha, both curl codes, the sensor state and the run key, and leaks no identity data.
- Walkthrough tests: the file exists with the four walkthrough headings in order and is identity safe.
- The live acceptance criteria themselves are proved by the readings files, not by pytest.

## Implementation Notes

- 2026-12-06T06:27:11.265Z: Lease: still working (heartbeat 1).
- 2026-12-06T07:04:47.265Z: Segment A done 2026-12-06: shipped main 6d07069 once (rc 0, stack healthy); site_job run succeeded (388 files uploaded, latest_date 2026-12-05); CloudFront index.html 200, direct S3 403, status.json matches; site_after_daily started, first tick skipped. Segment B runs after 2026-12-07 04:30Z to confirm the sensor's site:2026-12-07 run, then records, tests and gates.
- 2026-12-06T07:07:11.485Z: Lease: still working (heartbeat 2).
- 2026-12-06T07:47:11.718Z: Lease: still working (heartbeat 3).
- 2026-12-06T08:27:11.941Z: Lease: still working (heartbeat 4).
- 2026-12-06T09:07:12.164Z: Lease: still working (heartbeat 5).
- 2026-12-06T09:47:12.361Z: Lease: still working (heartbeat 6).
- 2026-12-06T10:27:12.600Z: Lease: still working (heartbeat 7).
- 2026-12-06T11:07:12.822Z: Lease: still working (heartbeat 8).
- 2026-12-06T11:47:13.007Z: Lease: still working (heartbeat 9).
- 2026-12-06T12:27:13.223Z: Lease: still working (heartbeat 10).
- 2026-12-06T13:07:13.447Z: Lease: still working (heartbeat 11).
- 2026-12-06T13:47:13.658Z: Lease: still working (heartbeat 12).
- 2026-12-06T14:27:13.878Z: Lease: still working (heartbeat 13).
- 2026-12-06T15:07:14.100Z: Lease: still working (heartbeat 14).
- 2026-12-06T15:47:14.286Z: Lease: still working (heartbeat 15).
- 2026-12-06T16:27:14.504Z: Lease: still working (heartbeat 16).
- 2026-12-06T17:07:14.728Z: Lease: still working (heartbeat 17).
- 2026-12-06T17:47:14.921Z: Lease: still working (heartbeat 18).
- 2026-12-06T18:27:15.145Z: Lease: still working (heartbeat 19).
- 2026-12-06T19:07:15.336Z: Lease: still working (heartbeat 20).
- 2026-12-06T19:47:15.520Z: Lease: still working (heartbeat 21).
- 2026-12-06T20:27:15.741Z: Lease: still working (heartbeat 22).
- 2026-12-06T21:07:15.964Z: Lease: still working (heartbeat 23).
- 2026-12-06T21:47:16.153Z: Lease: still working (heartbeat 24).
- 2026-12-06T22:27:16.366Z: Lease: still working (heartbeat 25).
- 2026-12-06T23:07:16.561Z: Lease: still working (heartbeat 26).
- 2026-12-06T23:47:16.758Z: Lease: still working (heartbeat 27).
- 2026-12-07T00:27:16.953Z: Lease: still working (heartbeat 28).
- 2026-12-07T01:07:17.173Z: Lease: still working (heartbeat 29).
- 2026-12-07T01:47:17.425Z: Lease: still working (heartbeat 30).
- 2026-12-07T02:27:17.665Z: Lease: still working (heartbeat 31).
- 2026-12-07T03:07:17.915Z: Lease: still working (heartbeat 32).
- 2026-12-07T03:47:18.135Z: Lease: still working (heartbeat 33).
- 2026-12-07T04:27:18.376Z: Lease: still working (heartbeat 34).
- 2026-12-07T05:07:18.716Z: Lease: still working (heartbeat 35).
- 2026-12-07T05:47:19.028Z: Lease: still working (heartbeat 36).
- 2026-12-07T06:27:19.336Z: Lease: still working (heartbeat 37).
- 2026-12-07T06:55:08.740Z: Segment B done 2026-12-07 04:45Z (read-only): tick 2026-12-07 had 5 partitions, 2026-12-04 FAILURE at step hotspots (run 67843bd7, counts as finished for the sensor). Sensor requested exactly one run site:2026-12-07 (857d644b, SUCCESS, uploaded 7, unchanged 382, deleted 0). CloudFront index.html 200, status.json latest_date 2026-12-06, S3 direct 403. Build verification: 1285 passed, 1 skipped, 3 deselected; ruff, format, mypy clean. Committed on story/st-168e.
