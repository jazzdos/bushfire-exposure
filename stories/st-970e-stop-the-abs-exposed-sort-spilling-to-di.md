---
id: st-970e
title: Stop the abs_exposed sort spilling to disk in the exposure query
type: chore
priority: P2
complexity: hard
depends_on: [st-845d]
discovered_from: st-845d
touches: [docs/research/2026-12-04-abs-exposed-sort-spill.md, docs/walkthroughs/54-abs-exposed-sort-spill.md, src/fire_exposure/sql/transforms/exposure_daily.sql, tests/exposure_plan_helpers.py, tests/test_exposure_dwellings.py, tests/test_exposure_plan.py]
exclusive: false
created: 2026-11-28
updated: 2026-12-04
---

## Description

On luminosity on 2026-11-17 (4294 passing hotspots) the abs_exposed branch of src/fire_exposure/sql/transforms/exposure_daily.sql takes 4.1 to 5.8 s per warm run, 70 to 85 percent of the statement's Execution Time. In every plan it is an Incremental Sort with 2 pre-sorted groups that spills to disk (external merge, peak about 419 MB) under a GroupAggregate that runs st_covers per mesh block against a dissolved buffer, about 2,531 mesh blocks per radius. Its run-to-run range (1.7 s) is larger than the whole saving from st-845d, which made st-845d's whole-statement timing criterion fail on that date. st-845d changes only the building-count side (nearby, exposed, hit) and leaves buffer_union and abs_exposed untouched, so this is out of scope there. Depends on st-845d because both edit the same transform file; Jarrod may drop the dependency if st-845d is closed as won't do. Measurements: st-845d timing runs of 2026-11-28 on release d6e082b, building version 1, default profile.

## Acceptance Criteria

- [ ] Three warm EXPLAIN (ANALYZE BUFFERS) runs on luminosity for 2026-11-17 show no disk spill in the abs_exposed branch
- [ ] The median whole-statement Execution Time of those runs on 2026-11-17 and 2021-02-02 is lower than the release in production at measurement time
- [ ] A read-only diff on luminosity shows abs_dwellings_exposed and osm_buildings_per_dwelling identical to production on every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current
- [ ] uv run pytest -q passes and the story walkthrough exists with the four H2 sections

## Implementation Plan

## st-970e execution plan (2026-12-04): stop the abs_exposed sort carrying geometry

### Pointers verified on 2026-12-04 (worktree `.worktrees/st-970e`, branch story/st-970e at 46802e7, same as main)

- `src/fire_exposure/sql/transforms/exposure_daily.sql` at 46802e7 has sha256 93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627, which is st-845d's version. `abs_exposed` is still `sum(m.dwellings * CASE WHEN ST_Covers(u.geom, m.geom) ... END ORDER BY m.mb_code_2021)`, grouped by (radius, Postal Area), over `buffer_union u JOIN ref.mesh_block m`.
- Cause, reproduced locally with `EXPLAIN (VERBOSE, FORMAT JSON)` on the PostgreSQL 17 / PostGIS 3.5 test DB:
  - The aggregate's argument is evaluated in the GroupAggregate after its input is sorted. With presorted aggregates (PG16+) the input sort is keyed on (r.radius_m, m.poa_code_2021, m.mb_code_2021).
  - The Incremental Sort's Output therefore carries `m.geom` and the whole `(st_unaryunion(st_collect(st_buffer(...))))` dissolved buffer on every row.
  - On 2026-11-17 that was 7,593 rows, each with a copy of its radius's union, which explains the 419 MB external merge.
- Options weighed, with local evidence:
  - (chosen) A new `abs_share AS MATERIALIZED` CTE computes `m.dwellings * CASE ... END` per (radius, mesh block). `abs_exposed` then runs `sum(dwellings_exposed ORDER BY mb_code_2021)` over it. The sort then carries only radius, Postal Area, the term and the code, and results were identical on a local fixture.
  - Without MATERIALIZED, the planner inlines the CTE and the geometry comes back into the sort, so MATERIALIZED is load-bearing.
  - `SET enable_presorted_aggregate = off` is not a fix: the Incremental Sort keyed on (radius, Postal Area) still outputs `m.geom` and the union.
  - Dropping the ORDER BY to allow a HashAggregate would make float summation order depend on the plan. Results would no longer be bit-identical (AC3) and history hashes would churn. Rejected.
  - A work_mem raise is rejected. It would need more than the 419 MB peak for each sort, the need grows with hotspot count (2021-04-24 had 7552 passing), and shared_buffers is 512MB on a host shared with media services. No setting is changed, and none lives in the SQL.
- Exactness argument for the chosen form:
  - Each term is the same expression on the same inputs.
  - Each mesh block appears once per radius, so `ORDER BY mb_code_2021` is a total order within each group.
  - sum(float8) is sequential float8pl, so every total is bit-identical.
  - Residual risk: GEOS prepared versus unprepared predicates (ST_Covers, ST_Intersects) now run in a different row order. The AC3 diff checks this on real data.
  - The `buffer_union` and `passing` text stay byte-identical, so the union's input order is unchanged.
- Production on luminosity at 2026-12-04 07:33Z:
  - Release c238c99 (code image tag c238c9939c5d...).
  - The deployed exposure_daily.sql has sha256 5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec. This is the pre-st-845d SQL, so against production the new SQL carries both st-845d and st-970e.
  - The timings therefore add a third, informational form: `main` (46802e7, st-845d only). It isolates st-970e.
- Building versions loaded:
  - 1: extract 2026-11-21, 388,631 rows.
  - 2: extract 2026-12-01, 390,197 rows.
- `mart.exposure_current`:
  - Version 1 for 2020-07-01 to 2026-11-28 (376 dates).
  - Version 2 for 2026-11-29 to 2026-12-03 (5 dates).
  - 17 dates outside the season (2026-11-17 to 2026-12-03).
- Server settings: work_mem 32MB, enable_presorted_aggregate on. luminosity local time is AEDT (+11).
- Schedules (UTC):
  - daily_refresh: 02:17 daily.
  - verify_dea_weekly: Monday 03:13.
  - osm_monthly: day 3 at 03:41.
  - sp_catchup: Sunday 04:23.
  - Backup timer (pg_dump): 15:30Z daily.
  - Logrotate: 13:00Z.
  - Restore-test: 2027-01-01 13:00Z.
- Harness windows: no run from 01:50Z to 04:30Z or from 15:20Z to 16:10Z, and none while a Dagster run is active.
- The data disk is `sdb` (`/mnt/data`, ext4, rotational, USB). The code container can read the host's `/proc/pressure/io` and `/proc/diskstats`, and `iostat` exists on the host.
- Documentation names:
  - Walkthrough 54 is free.
  - The research note name is fixed now as `docs/research/2026-12-04-abs-exposed-sort-spill.md`, because the SQL header cites it and the SQL is frozen before measurement.
- `scripts/scan-identity` prints 8 baseline lines, all under `stories/`. Its output must not change.
- The hand-off dir is `outputs/st-970e/` in the worktree, which `.gitignore` covers through `outputs/`.

### Steps

1. **Task A: SQL change and tests (local, batch 1).**
   - `tests/exposure_plan_helpers.py`:
     - `_explain` and `explain_exposure` gain `verbose=False`.
     - New `sorts_keyed_on(plan, column)` and `geometry_outputs(node)`: an Output entry that is a bare `alias.geom` or starts with `(st_unaryunion(`.
   - `tests/test_exposure_plan.py::test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum`, the red test:
     - Proves the plan still has a sort keyed on mb_code_2021 (the ordered sum).
     - Proves that no sort keyed on poa_code_2021 or mb_code_2021 outputs a geometry or the buffer union.
     - It fails before the change, listing `m.geom` and the st_unaryunion expression.
   - `tests/test_exposure_dwellings.py::test_dwellings_sum_follows_mesh_block_code_order`, a guard that passes before and after:
     - Fixture: 12 mesh blocks of 6001 straddling a 1000 m buffer, inserted in reverse code order.
     - Precondition: the terms' sequential sum in code order differs from their reversed-order sum.
     - It asserts that the mart value equals the code-order sum exactly. This proves that the deterministic summation order, and so bit identity, is kept.
   - `exposure_daily.sql`:
     - Add `abs_share AS MATERIALIZED` and rewrite `abs_exposed` to sum over it.
     - Add a header paragraph that cites the research note.
     - Everything else stays byte-identical.
   - Capture the local evidence for the options (base, new, new without MATERIALIZED, base with presorted aggregates off) in `outputs/st-970e/local-plans.md`.
   - Gates: pytest, ruff, mypy.
   - Record the new SQL sha256.
2. **Task B: AC1 and AC2 timings on luminosity (read-only, batch 2).**
   - Preflight:
     - Clock, release, image and the deployed SQL sha.
     - Schedules and timers.
     - Active Dagster runs.
     - Building versions.
     - Data disk.
     - Server settings.
   - `explain.py` is st-845d's timing script with these changes:
     - Forms prod (deployed), main and new, each with a bound sha.
     - The pg_dump window in the guard.
     - A pinned building version 1, the version production holds for both dates and the one st-845d used.
     - PSI and diskstats read just before and after the EXPLAIN.
   - For each date (2026-11-17, then 2021-02-02) there is one warm-up per form and then 3 counted rounds in a Latin-square order (P M N / M N P / N P M). `iostat -x` runs before and after each set.
   - A guard trip mid-set discards that date's set and reruns it in full.
   - `summarise_timings.py` parses:
     - Execution Time.
     - abs branch time (`Subquery Scan on s`).
     - Spill lines in the abs subtrees (`Subquery Scan on s` and `CTE abs_share`).
     - Whole-plan temp blocks.
     - Changed-branch and `CTE nearby` times.
     - JIT.
     - IO stall share and MB written per run.
   - Gates, declared in advance:
     - AC1: no `Disk:`, `external` or `temp read/written` in the abs subtrees of all 3 counted `new` runs on 2026-11-17.
     - AC2: on both dates the median Execution Time of `new` is below that of `prod`.
     - If either fails: escalate with the figures, and change no SQL or criterion.
3. **Task C: AC3 diff on luminosity (read-only, batch 3, after B so the runs never overlap).**
   - `diff.py` is st-845d's diff script with these changes:
     - Bound shas.
     - The pg_dump window in the guard.
     - (date, version) pairs.
   - Dates are 2020-07-01 to 2021-06-30 plus every date in `mart.exposure_current` outside that range.
   - Each date uses the building version that `mart.exposure_current` uses for it, and the newest loaded version if no computed row exists.
   - All 6 columns are compared exactly, plus whole-list equality, digests and informational mart equality.
   - A resumable driver on lux runs chunks of 20, sleeps 300 s on a guard trip, and stops on any difference or sha mismatch.
   - Gate:
     - Every pair compared.
     - 0 differing `abs_dwellings_exposed` and `osm_buildings_per_dwelling`.
     - 0 one-sided rows.
     - Any difference in `buildings_exposed` or `hotspots` also escalates.
4. **Task D: docs and gates (batch 4).**
   - New `docs/research/2026-12-04-abs-exposed-sort-spill.md`:
     - The question and decision.
     - The cause, with local plan evidence.
     - The options rejected.
     - The change.
     - Exactness.
     - The diff (setup, `diff.py` verbatim, dates, results).
     - Timings (setup, `explain.py` verbatim, run order, per-run and median tables for prod, main and new, branch and spill fields, PSI, iostat, verdicts).
     - The median-run plans.
     - Limits.
   - New `docs/walkthroughs/54-abs-exposed-sort-spill.md` with What changed, Why, How to check and Likely questions.
   - Gates:
     - `uv run pytest -q`.
     - `uv run ruff check && uv run ruff format --check && uv run mypy`.
     - `scripts/scan-identity` output byte-identical to the Task A baseline.
     - No em dashes in the new docs.
     - The SQL sha unchanged since Task A.

### What each test proves

- `test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum`: the root cause is gone. No grouping or ordering sort carries a mesh block geometry or a dissolved buffer, so a dense date cannot spill on geometry width. It also fails if someone drops MATERIALIZED, because inlining puts the geometry back.
- `test_dwellings_sum_follows_mesh_block_code_order`: `abs_dwellings_exposed` is still the sequential float sum in mb_code_2021 order. That is the property that makes the result bit-identical to production and keeps history hashes stable. It fails if a HashAggregate or unordered sum is introduced.
- The existing dwellings, golden-run and rerun-byte-identical tests: behaviour is unchanged on the other fixtures.
- On luminosity, AC1 and AC2 come from the timing runs and AC3 from the diff. They are the real-data checks.

### Rules for all tasks

- No commits; the orchestrator commits.
- After Task A, nothing edits `exposure_daily.sql`, not even a comment, because the timings and the diff are bound to its sha.
- luminosity is read-only:
  - Reach it with `ssh luminosity`.
  - No file writes, scp or mkdir there.
  - No DB writes, setting changes, restarts, Dagster runs or `deploy/ship.sh`.
  - Never print FIRE_EXPOSURE_DSN.
  - Never cancel anything that is not ours.
- Tracked files carry no container names or ids, IPs, home paths, ssh usernames, emails or the MAP_KEY. Find the code container in docs by its compose labels.
- Out of scope: `stories/`, `deploy/`, the design doc, migrations, `docs/ops-log.md`, and any ship.

## Implementation Notes

- 2026-12-04T08:23:08.000Z: Claim kept alive at 08:23Z: build-flow run for st-970e is in progress.
- 2026-12-04T09:03:08.263Z: Claim kept alive at 09:03Z: build-flow run for st-970e is in progress.
- 2026-12-04T09:43:08.706Z: Claim kept alive at 09:43Z: build-flow run for st-970e is in progress.
- 2026-12-04T10:23:09.139Z: Claim kept alive at 10:23Z: build-flow run for st-970e is in progress.
- 2026-12-04T11:03:09.432Z: Claim kept alive at 11:03Z: build-flow run for st-970e is in progress.
- 2026-12-04T11:26:36.758Z: Build done (wf_e449c1ca-2ed), all four batches reviewed clean. AC1: no spill in 3 counted runs on 2026-11-17. AC2: median 4077.3 vs 5455.0 ms (2026-11-17) and 3412.0 vs 11247.2 ms (2021-02-02) against production c238c99; against main 771.5 and 14.6 ms lower. AC3: 382 of 382 dates, 40,355 rows each side, 0 differences. SQL sha d65e3fb3 matches the measured one. Full suite 1146 passed, lint clean, scan-identity unchanged. Committed on story/st-970e; running story done.

## Questions
