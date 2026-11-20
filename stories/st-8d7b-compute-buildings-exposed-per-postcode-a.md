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
updated: 2026-11-20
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
