---
id: st-7547
title: Rebuild the heat mask on luminosity and recompute the masked dates
type: chore
priority: P1
depends_on: [st-06f9]
discovered_from: st-06f9
touches: [docs/ops-log.md, docs/walkthroughs/46-heat-mask-live.md]
exclusive: false
created: 2026-11-23
updated: 2026-11-23
---

## Description

st-06f9 (S28) merged the static heat-source mask code: fire_exposure.heat_mask, the shared SQL sql/transforms/static_heat_cells.sql, the CLI fire-exposure ref build-heat-mask, and the Dagster asset static_heat_source with heat_mask_job (no schedule). It needs no new migration because ref.static_heat_source exists from 1601_exposure_mart.sql. By design st-06f9 wrote nothing on luminosity, so ref.static_heat_source there is still empty and every figure in mart.exposure_current was computed without the mask. The S28 spec says that after the rebuild on luminosity the mart is recomputed for the backfill range so that history records the change; that live step is out of scope for st-06f9 and is this story. Walkthrough 28 predicts about 60 masked cells (31 with SP type 2 evidence) on the history held at 2026-11-23 (2020-07-01 to 2021-06-30 SP plus NRT dates from 2026-11-17); the count can grow slightly as daily NRT dates are added. Steps: ship the current main commit to luminosity through deploy/ship.sh (code reaches luminosity only that way); confirm migrations are current; materialize heat_mask_job once (or run the CLI in the code container) and record the cell count and checksum; then recompute only the exposure step (no FIRMS refetch and no raw-file changes) for 2020-07-01 to 2021-06-30 and for every NRT date already in mart.exposure_current, so that mart.exposure_history gains a version wherever figures change. Run outside the 02:10Z to 04:00Z daily window, never stop daily_refresh or run_failure_alert, leave osm_monthly, sp_catchup and verify_dea_weekly as they are, and follow the shared-host rules (no daemon restarts, no other stacks, no secrets in logs). st-3b92 tunes the advisory thresholds and should measure the post-mask mart, so it depends on this story.

## Acceptance Criteria

- [ ] ref.static_heat_source on luminosity holds the cells built by heat_mask_job and docs/ops-log.md records the cell count and the checksum the build printed
- [ ] Rebuilding the mask a second time on luminosity prints the same checksum and the ops-log records both runs
- [ ] Every date from 2020-07-01 to 2021-06-30 and every NRT date already in mart.exposure_current has a successful exposure recompute after the rebuild with no FIRMS fetch requests made
- [ ] docs/ops-log.md records how many dates changed and how many mart.exposure_history versions the recompute added
- [ ] docs/ops-log.md records the Wooroloo POA 6558 1 km building count on 2021-02-01 before and after the recompute and names the masked cell responsible if it changed
- [ ] docs/walkthroughs/<NN>-heat-mask-live.md exists with the H2 sections What changed and Why and How to check and Likely questions
- [ ] scripts/scan-identity adds no lines beyond the accepted baseline

## Implementation Plan

## Verified against the worktree and luminosity (read-only, 2026-11-23 about 02:38Z)

- Worktree `.worktrees/st-7547` is at e8d95bb = `main`. `git diff 32287f6 e8d95bb` over src/deploy/pyproject/uv.lock: only the st-06f9 files (heat_mask.py, sql/transforms/static_heat_cells.sql, cli/ref_build_heat_mask.py, orchestration steps.py and definitions.py, profiles.toml `[heat_mask]`, checks.toml). No new migration, no deploy/ change.
- Luminosity: `current` -> release 32287f67e43279d62b8da9ac53dab3b47be407f9; 4 containers up 9 h; 12 migrations applied; `ref.static_heat_source` has 0 rows; `mart.exposure_current` holds 371 dates (365 of 2020-07-01..2021-06-30 plus 6 NRT dates 2026-11-17..2026-11-22; the 02:17Z tick added 2026-11-22); `mart.exposure_computed` has 371 rows, all profile `default` (only profile in profiles.toml and the only one `steps.compute_daily` uses); `mart.exposure_history_version` 371 rows, `mart.exposure_history` 46939 rows; no Dagster run in an active state at 02:38Z.
- `compute_exposure` (src/fire_exposure/exposure.py) replaces the date's `mart.exposure_daily` rows and appends a `mart.exposure_history_version` + `mart.exposure_history` version only when the content hash changed. So "dates changed" = dates that gained a version, and "versions added" = growth of `mart.exposure_history_version`. The mask is read from `ref.static_heat_source` by `exposure_daily.sql` (`ST_Intersects`, `apply_static_mask = true`).
- The only profile is `default`, so the recompute is one `fire-exposure exposure --date D --profile default` per date.
- `meta.run` records kind, partition_date, status, counts (the mask build writes `counts.static_heat_source = {cells, checksum, min_days, min_months}`). `meta.fetch_log` is the raw landing log; FIRMS fetch evidence is "no new meta.fetch_log rows, no new files under the raw tree, no new meta.run fetch steps".
- The CLI `fire-exposure exposure` is chosen over a Dagster partition backfill: sequential (no queue contention with daily_refresh, no run_failure_alert noise from failed dates), no GraphQL, one meta.run row of kind manual per date, easy per-date retry. It reaches the DSN from the code container environment and prints no secret.

## Decision points the plan encodes

- No code change in src/, no tests, no migration. A code defect found live: stop and report, do not fix.
- Live steps only between 04:00Z and 02:10Z, with no Dagster run active. The next daily tick (02:17Z on 2026-11-24) is the hard stop for the recompute; the runner script refuses to start a date between 02:05Z and 04:00Z.
- A mask count of 0 or a checksum mismatch between the two builds stops everything. A count other than about 60 is a reported result.
- Scratch files live on luminosity in `~/projects/fire-exposure/load-checks/st-7547/` (never in the repo). Every live task appends facts to `results.txt` there; the docs task reads it.

## Steps

1. Batch 1, task `t1-preflight-snapshot-ship`: wait for 04:00Z and for terminal Dagster runs, take the before snapshot (dates list, per-row figures, per-date digests, history counts, fetch_log count, raw file count, Wooroloo figure, schedule and sensor state), dry-run then real ship of the 40-character main sha, verify the release, migrations, containers and schedule state.
2. Batch 2, task `t2-mask-build-twice`: launch `heat_mask_job` once via Dagster, read cells and checksum from the newest meta.run row; run `fire-exposure ref build-heat-mask` in the code container; confirm the same checksum; record both with run ids. Proves AC1 and AC2.
3. Batch 3, task `t3-recompute-and-after-snapshot`: run the sequential per-date recompute runner for every date in `dates.txt` (retry once), then the after snapshot and the comparisons: dates changed, history versions added, Wooroloo before and after with the responsible masked cell if it changed, no-fetch evidence. Proves AC3 to AC5.
4. Batch 4, task `t4-docs-and-gates`: write the new dated section in `docs/ops-log.md` and `docs/walkthroughs/46-heat-mask-live.md`, then run the gates and `scripts/scan-identity` (baseline 6 lines). Proves AC1 to AC7 are documented and AC6 and AC7 hold.

What the checks prove: checksum equality across two builds shows the mask is deterministic from the held history; per-date digests before and after, together with the history version delta, show exactly which dates the mask changed and that history gained a version for each; the unchanged fetch_log count and raw file count show no FIRMS fetch; the Wooroloo before and after figure answers whether the mask touches a real exposure case.

## Orchestrator adjustments

- The four tasks run as four sequential build-flow batches (the planner had grouped t1 to t3 in one batch).
- t1 no longer lists other containers on the host; t2 checks the checksum with the exact `_CHECKSUM_SQL` from heat_mask.py; t2 and t3 first check results.txt for the previous step's success and stop if it is missing.

## Implementation Notes

- 2026-11-23T03:14:52.766Z: Heartbeat 03:14Z: planning or build-flow in progress.
- 2026-11-23T03:54:52.989Z: Heartbeat 03:54Z: planning or build-flow in progress.
- 2026-11-23T04:34:53.190Z: Heartbeat 04:34Z: planning or build-flow in progress.
- 2026-11-23T05:14:53.518Z: Heartbeat 05:14Z: planning or build-flow in progress.

## Questions
