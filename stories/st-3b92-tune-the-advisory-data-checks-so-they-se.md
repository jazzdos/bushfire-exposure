---
id: st-3b92
title: Tune the advisory data checks so they separate normal from odd dates
type: task
priority: P2
depends_on: [st-06f9, st-7547]
discovered_from: st-a4a6
touches: [docs/ops-log.md, docs/walkthroughs/47-advisory-check-thresholds.md, src/fire_exposure/checks.toml, src/fire_exposure/sql/checks/exposure_change_vs_previous_date.sql, src/fire_exposure/sql/checks/low_buildings_per_dwelling.sql, tests/test_checks.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-23
---

## Description

The st-a4a6 backfill ran `fire-exposure check --date` for all 365 dates from 2020-07-01 to 2021-06-30 on luminosity (raw output under load-checks/st-a4a6/attempt3/checks/). No blocking check failed, but the advisory checks fail so often that the advisory count carries no signal. low_buildings_per_dwelling (min_ratio 0.3) failed on 365 of 365 dates, because OSM building coverage per Postal Area is static and is re-reported every date. exposure_change_vs_previous_date (min_ratio 10, min_abs_change 500) failed on 343 of 365 dates. hotspot_count_above_p99 (percentile 0.99, min_history_days 30) failed on 17 dates, which looks reasonable. The 2026-11-17 to 2026-11-21 load showed the same pattern (ops-log entry for st-83f8). Out of scope for st-a4a6, which only loads and documents the season. The fix is a threshold or reporting change in checks.toml and checks.py, for example reporting static coverage gaps once per building version, or using conditions that a quiet day does not meet.

## Acceptance Criteria

- [ ] For each advisory check
- [ ] docs/ops-log.md records the number of dates in 2020-07-01 to 2021-06-30 on which it fails
- [ ] before and after the change.
- [ ] low_buildings_per_dwelling and exposure_change_vs_previous_date each fail on fewer than 183 of those 365 dates
- [ ] or the ops-log entry gives the reason a higher rate is intended.
- [ ] fire-exposure check exits 0 or 4
- [ ] never 1 or 3
- [ ] for every date from 2020-07-01 to 2021-06-30 after the change.
- [ ] Unit tests cover each changed threshold or reporting rule
- [ ] and uv run pytest -q passes.
- [ ] docs/walkthroughs/<NN>-advisory-check-thresholds.md exists with the H2 sections What changed
- [ ] Why
- [ ] How to check and Likely questions.

## Implementation Plan

## Planner findings (verified in `.worktrees/st-3b92`, base 20afff0)

- `fire-exposure check --date D` is `src/fire_exposure/cli/check.py`. It runs `load_checks()` and `run_checks()` from `src/fire_exposure/checks.py`, prints a table plus violations, and exits 0 (clean), 3 (blocking failed), 4 (advisory only), 1 (db or config error), 2 (usage). It is read-only and writes nothing (no `meta.run` row), so it is safe to replay.
- Each check is `src/fire_exposure/sql/checks/<name>.sql` plus a `[checks.<name>]` entry in `src/fire_exposure/checks.toml`. `checks.py` already accepts any numeric params and rejects undeclared placeholders and stray percent signs (a `%` may only appear inside a `%(name)s` placeholder, comments included). So `checks.py` needs no code change; only the two SQL files, `checks.toml` and tests change. No migration.
- Present state: `low_buildings_per_dwelling` has `min_ratio = 0.0` (disabled, set by st-06f9). `exposure_change_vs_previous_date` has `min_ratio = 10`, `min_abs_change = 500`. `hotspot_count_above_p99` is left alone.
- `mart.exposure_current` is the view over `mart.exposure_daily` joined to the newest building version computed per date (profile default). luminosity has exactly one building version (id 1, extract 2026-11-21) and 371 computed dates.

## Planner measurements (read-only on luminosity, release e8d95bb, 2026-11-23 about 11:15Z)

These set the design; the implementer must reproduce them in the scratch replay (step 3) and the replay must match exactly.

- `exposure_change_vs_previous_date` before (ratio 10, abs 500): 316 of the 364 dates that have a computed previous date fail (2020-07-01 has no computed previous date so it never fails; 316 of 365 overall). 6511 violating rows, of which 3122 are a key absent the day before (prev 0, current above 500) and 3115 a key absent the day after. Those are fires starting and ending, the normal signal, not faults. Rows with both days positive: 274, on 109 dates. Requiring both sides to be at least 50 buildings (keeping ratio 10 and abs 500): 50 dates.
- `low_buildings_per_dwelling`: of 38516 non-null ratio rows in the season, 20113 are exactly 0 (zero OSM buildings, median exposed dwellings about 1.2, p90 about 17). A per-date threshold rule alone leaves 176 or more dates at any sensible ratio, because the gap is a static property of a Postal Area under one building version and is re-reported on every date it is exposed. Reporting a gap once per (Postal Area, radius, building version), on the first date it appears as a gap, with min_ratio 0.1 and min_dwellings 250: 116 dates, 266 rows (min_dwellings 100 gives 143 dates, 50 gives 156).
- Context (not the before figure): the pre-mask st-a4a6 attempt 3 figures were 365/365, 343/365 and 17/365.
- Disclosure: one exploration psql session on luminosity ran with `default_transaction_read_only` off to create a session-local TEMP table. It disappeared when the session ended and no persistent object was created. All other queries ran with read-only on. The implementer must keep read-only on for every luminosity call.

## Design

1. `exposure_change_vs_previous_date`: new param `min_base = 50`. A Postal Area and radius is returned only when it has a row on both dates, both figures are at least `min_base`, the larger is more than `min_ratio` times the smaller, and the absolute change is more than `min_abs_change`. A key present on one side only (a fire starting or ending) is no longer reported. The both-dates-computed gate stays. Trade-off to state in the walkthrough: a whole computed date collapsing to no rows is no longer flagged here.
2. `low_buildings_per_dwelling`: new param `min_dwellings = 250`, `min_ratio = 0.1`. A row qualifies as a gap when `osm_buildings_per_dwelling < min_ratio` and `abs_dwellings_exposed >= min_dwellings` (NULL ratio skipped). It is returned only on the first date, up to and including the checked date, on which that (poa, radius, building version) qualified as a gap. Rows of later dates are not considered, so a date computed out of order is judged on earlier dates only. Output columns are unchanged.
3. `hotspot_count_above_p99`: unchanged. Its before and after figures are recorded and should be identical.

## Steps

1. Batch 1, task `code-and-tests` (TDD): write the failing tests in `tests/test_checks.py` first, then change `src/fire_exposure/checks.toml`, `src/fire_exposure/sql/checks/exposure_change_vs_previous_date.sql` and `src/fire_exposure/sql/checks/low_buildings_per_dwelling.sql`. Tests and what they prove:
   - `EXPECTED` pins the new params (`min_base` 50; `min_ratio` 0.1 and `min_dwellings` 250), so the shipped thresholds cannot drift silently.
   - Change check: a rise 100 to 2000 and a drop 2000 to 100 still flag; a key present only today or only yesterday returns nothing; a computed empty date returns nothing; a base of 49 does not flag and a base of 50 does (boundary of `min_base`, inclusive); ratio and abs-change guards still hold; the not-computed gates still hold.
   - Low-ratio check, run with the shipped params (no more pinned 0.3): flags ratio 0.05 with 300 dwellings; ignores ratio 0.5, NULL ratio, ratio 0.05 with 249 dwellings (below `min_dwellings`), ratio exactly 0.1; flags exactly 250 dwellings. Once-per-version: a gap already seen on an earlier date under the same version is not reported again; the same gap under a newer building version is reported again; a different radius of the same Postal Area is its own first report; a gap seen only on a later date does not suppress the checked date; a row healthy earlier and low later is reported on the first low date.
   - The existing `test_run_checks_runs_every_check_and_leaves_the_data_alone` and the CLI exit-code tests must still pass (hand fixture dwellings are far below 250).
2. Batch 2, task `replay-measure`: read-only copy from luminosity into a scratch database on the local test server, then run `fire-exposure check --date D` for all 365 dates with the base code (before) and the worktree code (after). Record per check the failing-date count and the exit-code distribution. Expected: exposure_change before 316, after 50; low_buildings before 0 (disabled), after 116; hotspot_count_above_p99 same before and after; after exit codes only 0 or 4. Stop and report if the replay disagrees with these figures or cannot reproduce a luminosity behaviour. No code runs on luminosity and nothing ships.
3. Batch 3, task `docs-and-gates`: add `docs/walkthroughs/47-advisory-check-thresholds.md` (four H2 sections) and a new section at the end of `docs/ops-log.md` after "2026-11-23 Static heat-source mask built and mart recomputed", add a walkthrough-heading test, then run all gates (`uv run pytest -q`, ruff check, ruff format --check, mypy, `scripts/scan-identity` must print exactly the 6 existing lines in stories/ files).

The change reaches luminosity only at the next ship after merge; the walkthrough and ops-log say so. Implementation agents do not commit, push, merge, ship or run story CLI commands.

## Implementation Notes

- 2026-11-22T23:19:34.868Z: st-06f9 (S28) resets the low_buildings_per_dwelling min_ratio in checks.toml to the 5th percentile of osm_buildings_per_dwelling over the 2020-21 range and rebuilds the heat mask. Measure the before figures for this story after st-06f9 lands, and tune from there.
- 2026-11-22T23:47:37.965Z: 2026-11-23 from st-06f9: the 5th percentile of non-null osm_buildings_per_dwelling over 2020-07-01 to 2021-06-30 on luminosity is exactly 0 (21348 of 46143 rows are 0), so st-06f9 sets low_buildings_per_dwelling min_ratio to 0.0 as its spec says, which disables the check. This story should choose a threshold that fires (for example a percentile over non-zero ratios, or a rule for postcodes with dwellings but no OSM buildings) and state the reason.
- 2026-11-23T02:34:05.739Z: 2026-11-23: now also depends on st-7547 (live heat-mask rebuild and recompute), so the thresholds are tuned against the post-mask mart.
- 2026-11-23T11:17:28.439Z: Planner disclosure 2026-11-23: one exploratory psql session on luminosity ran with default_transaction_read_only off to create a session-local TEMP table, which disappeared when the session ended. No persistent object was created and all other planner queries were read-only. The build prompts require PGOPTIONS read-only on every luminosity call.
- 2026-11-23T11:52:28.341Z: Worker active: planning and build in progress (11:52Z).
- 2026-11-23T12:32:51.089Z: Worker active: planning and build in progress (12:32Z).
- 2026-11-23T13:13:13.602Z: Worker active: planning and build in progress (13:13Z).

## Questions
