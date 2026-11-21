---
id: st-8d7b
title: Compute buildings exposed per postcode and radius
type: feature
epic: st-bbd0
priority: P1
complexity: hard
depends_on: [st-c3de, st-5337]
touches: [src/fire_exposure/exposure.py, src/fire_exposure/profiles.toml, src/fire_exposure/sql/transforms/**, src/fire_exposure/sql/migrations/16*, src/fire_exposure/cli/exposure.py, tests/test_exposure.py, tests/test_exposure_oracle.py, pyproject.toml, uv.lock, docs/walkthroughs/16-exposure.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
parked_complexity: hard
---
## Description

- `src/fire_exposure/profiles.toml`: radii `[1000, 5000, 10000]` and filter profile `default`: VIIRS confidence nominal or high, MODIS confidence 30 or more (the FIRMS nominal band); SP rows with `type` 1 (volcano) or 3 (offshore or water) excluded; every row, NRT or SP, outside `ref.static_heat_source` cells. SP `type = 2` rows are kept on purpose: the MODIS user guide says type 2 includes detections in urban land-cover pixels, which are exposure cases, and VIIRS SP files before May 2025 mislabelled type 2. Static sources are removed by the mask instead (design section 6).
- Migration: `ref.static_heat_source` (cell_id, `geom geometry(Polygon, 9473)`, reason, built_at), empty until S28; `mart.exposure_daily` (the five key columns as PK, buildings_exposed, hotspots, each with `CHECK (>= 0)`); view `mart.exposure_current` (epic E3). No timestamps or run ids in the table, so the same inputs give byte-identical rows; S18 adds them to history.
- `hotspots` is the number of distinct passing hotspots within r of at least one building counted in that row; it is 0 when `buildings_exposed` is 0 (S17's rows).
- Buildings with NULL `mb_code_2021` (outside every mesh block, such as NT and SA buildings in the strip east of 129 E that the bbox covers) are left out of the mart and counted per radius in `meta.run.counts.unassigned_buildings_exposed`, so a NULL never reaches the mart key.
- `src/fire_exposure/sql/transforms/exposure_daily.sql`, parameterised by date, building version and profile, using `EXISTS` with `ST_DWithin` (S20 may replace the form). `src/fire_exposure/exposure.py` runs it in one transaction under the date's advisory lock, replacing that date's rows for the profile and version. Rows are written only for Postal Areas with at least one exposed building (S17 widens this).
- Cross-checks: a shapely STRtree oracle adapted from `~/Documents/accu-tracker/src/accu_tracker/offsets.py` (near line 680) on random data, and EPSG:9473 distances against `geography` on the spheroid (design section 6, CRS). Add `shapely` and `pyproj` to the dev group only.
- CLI: `fire-exposure exposure --date YYYY-MM-DD [--profile default]`.

## Acceptance Criteria

- [ ] A hand-built fixture (3 Postal Areas, 6 buildings, 3 hotspots) produces the literal expected `buildings_exposed` and `hotspots` per Postal Area and radius written in the test (db test).
- [ ] A building with NULL `mb_code_2021` within r of a hotspot adds no mart row, the date's transaction succeeds, and the run's `counts.unassigned_buildings_exposed` for r is 1 (db test).
- [ ] With rows for one date under building versions 1 and 2, `mart.exposure_current` returns only the version 2 rows for profile `default`; a date computed only under version 1 returns its version 1 rows (db test).
- [ ] A building within r of two hotspots is counted once (db test).
- [ ] A polygon whose edge is within r but whose centroid is beyond r is counted (db test).
- [ ] A low-confidence hotspot, an SP hotspot with `type = 3`, and an NRT hotspot and an SP hotspot inside a `ref.static_heat_source` cell are each excluded under `default` (db test).
- [ ] An SP hotspot with `type = 2` outside any mask cell is counted under `default` (db test).
- [ ] Running a date twice leaves the mart checksum unchanged, and rerunning after deleting a hotspot removes the stale rows (db test).
- [ ] On 300 random buildings and 30 random hotspots inside WA, counts equal the STRtree oracle exactly (db test).
- [ ] For 1000 random point pairs inside WA, `ST_DWithin` in EPSG:9473 and on `geography` agree for every pair whose geodesic distance is more than 1.5% away from r (db test).
- [ ] `docs/walkthroughs/16-exposure.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions

- 2026-11-21T05:16:41.410Z: Story st-8d7b (S16) needs `meta.run`, and that table does not exist yet. The description says unassigned buildings are "counted per radius in `meta.run.counts.unassigned_buildings_exposed`", and acceptance criterion 2 asserts "the run's `counts.unassigned_buildings_exposed` for r is 1". In the st-8d7b worktree, no migration creates `meta.run`: the migrations present are 0001, 0801, 1001, 1301, 1401, 1501 and 3801. There is also no `src/fire_exposure/runlog.py`. Both are delivered by S11 (st-f743, "Add fetch and load CLI commands with run records"; touches `sql/migrations/11*` and `runlog.py`). S11 is still `todo` and is not in st-8d7b's `depends_on: [st-c3de, st-5337]`. S11 is ready now, since st-c36a, st-7f84 and st-c3de are all done. Which option should S16 follow? (a) Add st-f743 to st-8d7b's depends_on and park S16 until S11 merges. Then `exposure.py` takes a `run_id` and merges `{"unassigned_buildings_exposed": {"1000": n, "5000": n, "10000": n}}` into that run's `meta.run.counts` through S11's runlog API, inside the mart transaction, and the `exposure` CLI starts and finishes a `manual` run. This also closes the same gap in S18 (st-c9f1), which needs `run_id` for `mart.exposure_history` but reaches S11 only through S17 and S16. (b) Keep S16 independent of S11. `exposure.py` returns the per-radius unassigned counts in its result object and the CLI prints them, and criterion 2 is reworded to assert the returned `counts["unassigned_buildings_exposed"][r] == 1`. Writing the counts into `meta.run.counts` then moves to S11 or S21 (st-b2da), and that story's text needs a line added. (c) S16 creates a minimal `meta.run` in its own 1601 migration. This is not recommended because it takes over S11's migration and runlog scope and collides with S11's planned columns. Everything else in the story checks out against the code. `core.hotspot` has `confidence`, `confidence_pct`, `instrument` and a nullable `type`. `date_lock_key()` is in `load/hotspots.py`. `ref.building` is list-partitioned by version_id, with nullable `mb_code_2021`. `ref.mesh_block.poa_code_2021` exists. The accu-tracker STRtree code is at `offsets.py` lines 700-702 (a535a7d). The planner can write the full plan as soon as one option is chosen.
