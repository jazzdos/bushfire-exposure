---
id: st-5b19
title: Find and fix the daily hotspots step failure for partition 2026-12-04
type: bug
priority: P1
depends_on: []
discovered_from: st-168e
touches: [docs/ops-log.md, docs/walkthroughs/10-slice-replace.md, docs/walkthroughs/62-hotspots-partition-failure.md, src/fire_exposure/cli/hotspots.py, src/fire_exposure/load/hotspots.py, tests/test_hotspots_partition_failure_records.py, tests/test_load_hotspots.py]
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

## Implementation Plan

# st-5b19 plan: daily hotspots failure for partition 2026-12-04

## Findings from planning (read-only, verified on luminosity 2026-12-07 11:05Z to 11:15Z, outside the no-touch windows, 0 changes made)

Failed daily_refresh runs since 2026-12-05 00:00Z (Dagster GraphQL through the webserver container, read-only): exactly three, all job `daily_assets`, partition 2026-12-04, all failure_reason STEP_FAILURE at step `hotspots` (`firms_raw` SUCCESS, every downstream step skipped: five `hotspots_*` checks, `exposure_daily` and its three checks):

| Tick | Run id | Start to end (UTC) |
|---|---|---|
| 2026-12-05 | 38f45ecf-6202-4bcd-9c0d-2538697c93c9 | 02:20:18Z to 02:20:32Z |
| 2026-12-06 | e97a3489-b924-442d-8160-b8938f1fe4de | 02:18:53Z to 02:19:22Z |
| 2026-12-07 | 67843bd7-740d-4b44-a5a6-a47c670fde7a | 02:18:58Z to 02:19:13Z |

All three carry the same error: class `dagster._core.definitions.events.Failure` (raised by `steps.failures_scrubbed`, which wraps the original), message `DuplicateHotspotError: hotspot_id 02f31f308eabc918696743d05696ddf618c78ab2 appears twice with different values in: frp, bright_ti4, bright_ti5`. No MAP_KEY or DSN is in the text. (The other FAILURE runs, 9 in all, are the six 2026-11-17 to 2026-11-21 backfill/golden-run failures and are before 2026-12-05.)

Root cause, in this repo's code: `src/fire_exposure/load/hotspots.py::validate_slice` refuses the whole body when two rows share a `hotspot_id` (sha1 of lon and lat at 5 dp, UTC minute, instrument, satellite) but differ in any value (design rule 5, walkthrough 10). The landed body `raw/firms_viirs_noaa20_nrt/<\tick stamp>/VIIRS_NOAA20_NRT_2026-12-04.csv` (2468 data lines, identical across the three ticks) holds two such pairs, both N20 at 16:28Z, same lon/lat to 5 dp, same scan, track, confidence `n`, version 2.0NRT, daynight N, but different brightness and FRP:

- lat -19.5337, lon 123.60883: bright_ti4 343.33 / 345.04, bright_ti5 266.53 / 268.81, frp 5.38 / 4.43 (id 02f31f30...). This is the id in the error.
- lat -19.52851, lon 123.61006: bright_ti4 346.7 / 349.99, bright_ti5 273.06 / 274.28, frp 10.42 / 11.2 (id 18edda61...). Not named in the error because the first conflict aborts validation.

A scan of all 1398 landed FIRMS CSVs on luminosity found conflicts in this one file only, so the failure is rare but it is upstream data the loader has no policy for. Effect: the loader validates before the transaction, NOAA20 comes before NOAA21 and MODIS in the sensor list (SNPP ended 2026-11-02), so `core.hotspot_slice` holds no slice at all for 2026-12-04 and the exposure mart has no 2026-12-04 rows. `core.hotspot_slice` has all three sensors for 12-02, 12-03, 12-05 and 12-06. The NOAA21 and MODIS 12-04 bodies have no conflicts.

Why the failure is not "correct": the check is deliberate, but one pair of near-identical detections at one location blocks three sensors for a whole day, and the exposure result does not depend on which of the two rows is kept (exposure filters on confidence class and position, not FRP or brightness). The fix keeps the failure loud (a logged warning, a count in run metadata) but stops it blocking the day.

## Fix design (needs Jarrod's approval at the walkthrough, because it reverses design rule 5)

In `validate_slice`, a same-id row with different values no longer raises. The row with the higher `confidence_pct` is kept, ties broken by higher `frp`, remaining ties by first seen. The kept row stays at the first-seen position. Each discarded conflicting row is counted as `conflicts_resolved` and logged at WARNING with the id and the differing field names. `DuplicateHotspotError` is removed (dead code afterwards). Identical duplicates still collapse as before.

## Steps

1. Batch 1, task A (TDD): code fix and tests.
   - Write failing tests first in `tests/test_load_hotspots.py`:
     - `test_validate_slice_resolves_conflicting_duplicates_by_confidence_then_frp`: differing frp keeps the higher-frp row; differing confidence_pct keeps the higher-confidence row even with lower frp; winner position is the first-seen position; result third element equals 1.
     - `test_validate_slice_conflict_resolution_is_order_independent`: both input orders give the same kept row.
     - `test_validate_slice_logs_conflict_warning` (caplog): message names the id and `frp`.
     - A parse-through-load reproduction using the four real N20 rows from the 2026-12-04 body (inline CSV text, header `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight`, plus one ordinary row) via `parse_hotspots("VIIRS_NOAA20_NRT", text)` then `replace_slice`. Marked `@pytest.mark.db`. Before the fix it raises `DuplicateHotspotError` (proves the production failure). After the fix: `conflicts_resolved == 2`, 3 rows stored, the stored rows for the two ids have frp 5.38 and 11.2. Because DuplicateHotspotError is removed, write this test against the current code first (run it, see the DuplicateHotspotError failure), then proceed.
     - Replace the old conflict assertions at lines around 213, 221 and 394 (they expect `DuplicateHotspotError`) with the new behaviour; update the `== ((row,), 1)` style assertions to the three-tuple.
   - Implement in `src/fire_exposure/load/hotspots.py`: `validate_slice` returns `(unique, collapsed, conflicts_resolved)`; `SliceLoadResult` gains `conflicts_resolved: int = 0` (last field, default 0); `_replace_in_transaction` and `replace_slice` pass it through (including the `unchanged` return); remove `DuplicateHotspotError`; update the module docstring rule 5.
   - `src/fire_exposure/cli/hotspots.py::_load`: add `"conflicts_resolved": result.conflicts_resolved` to the `loaded` counts and extend the echo line to `... (N duplicates collapsed, M conflicts resolved)`. Add or adjust a test in `tests/test_cli_hotspots.py` only if one asserts the old echo text (none found by grep, but run the suite).
   - Gates: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`.
2. Batch 2, task B: records (after A lands, so the gates run alone against the test database).
   - Append `## 2026-12-07 Daily hotspots failure for partition 2026-12-04` to `docs/ops-log.md` (end of file, no earlier section edited) with the readings above, root cause, the repair path and the approvals.
   - Create `docs/walkthroughs/62-hotspots-partition-failure.md` with title `# 62 Daily hotspots failure for partition 2026-12-04` and exactly the four H2 sections.
   - Append a pointer sentence to the "How are duplicates handled?" bullet in `docs/walkthroughs/10-slice-replace.md` naming `62-hotspots-partition-failure.md` (history otherwise unchanged).
   - New `tests/test_hotspots_partition_failure_records.py`, modelled on `tests/test_old_pg_dir_records.py`: heading appears once and after the 2026-12-07 removal heading; section needles (the three run ids, the hotspot id prefix 02f31f308eabc918696743d05696ddf618c78ab2, `DuplicateHotspotError`, `STEP_FAILURE`, `VIIRS_NOAA20_NRT`, `confidence`, `conflicts_resolved`, `ship`, `single partition`, `Jarrod`, `### Acceptance criteria`); identity-safe checks (no em dash, no 12-digit run, no IP other than 127.0.0.1, no home path, no `@`, no secret strings); walkthrough title and exact H2 tuple; walkthrough ssh lines quote the remote command; walkthrough 10 points to 62.
   - Gates and `scripts/scan-identity` (must print nothing).
3. No ship, no manual run, no Dagster launch, nothing left on luminosity. The repair path for 2026-12-04 is recorded, not executed.

## Repair path to record (for Jarrod to approve)

- Today is 2026-12-07 about 11:15Z. The 2026-12-08 tick (about 02:15Z) covers 2026-12-03 to 2026-12-07 and retries 2026-12-04. If this fix is merged and shipped with `deploy/ship.sh` before 01:50Z on 2026-12-08, that tick repairs 12-04 with no manual run (the refetched NRT body still has the pairs, and the fixed loader keeps one row of each). Jarrod approves the merge after the walkthrough and the ship.
- If the ship comes on 2026-12-08 (after 04:30Z), the 12-08 tick fails once more the same way and the 12-09 tick, which covers 2026-12-04 to 2026-12-08, repairs it with no manual run. The 12-10 tick is the first that no longer covers 12-04; only a ship after the 12-09 tick would need a single-partition run, which needs Jarrod's approval.
- The ship also carries st-6e43's needs as noted by the orchestrator.

## Orchestrator update (2026-12-07 about 11:30Z)

- Jarrod chose the fix design above (keep the higher-confidence, then higher-FRP row, with a WARNING and a `conflicts_resolved` count) and approved shipping main once as soon as this story merges, inside 04:30Z to 15:00Z with no run in progress, with no manual partition run.
- Corrected retry window: the daily tick covers the five days before the tick date, so the 12-08 and 12-09 ticks both cover 2026-12-04; the 12-10 tick is the first that does not.
- The ship and the check that 2026-12-04 loaded are a follow-up story, because `deploy/ship.sh` ships only main.

## Implementation Notes

- 2026-12-07T11:12:00.774Z: 2026-12-07: Jarrod chose 'keep best row' (higher confidence, then higher FRP, WARNING plus conflicts_resolved count) over dropping the id or refusing per sensor, and approved shipping main once as soon as this merges. Retry window corrected: the 12-08 and 12-09 ticks both cover 2026-12-04.
- 2026-12-07T11:44:35.756Z: lease heartbeat 2026-12-07T11:44Z: work in progress
- 2026-12-07T12:24:36.086Z: lease heartbeat 2026-12-07T12:24Z: work in progress
- 2026-12-07T12:59:03.223Z: Build done: real NOAA-20 rows test failed with DuplicateHotspotError before the fix and passes after; full suite 1342 passed, 1 skipped, 3 deselected; ruff, format, mypy clean; scan-identity clean. Committed on story/st-5b19. Ship and live check follow in st-34c7.
