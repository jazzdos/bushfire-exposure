---
id: st-f5e9
title: Add ABS dwellings and the OSM-per-dwelling ratio to the mart
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-8d7b]
touches: [docs/walkthroughs/17-dwellings.md, src/fire_exposure/exposure.py, src/fire_exposure/sql/migrations/1701_abs_dwellings.sql, src/fire_exposure/sql/transforms/exposure_daily.sql, tests/exposure_helpers.py, tests/test_exposure_dwellings.py, tests/test_exposure_schema.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 6 (ABS check). Add `abs_dwellings_exposed` and `osm_buildings_per_dwelling` to `mart.exposure_daily`.

- `abs_dwellings_exposed`: the sum over mesh blocks of dwellings times the share of the mesh block's area inside the union of that day's buffers at r (EPSG:9473). This assumes dwellings are spread evenly within a mesh block; the walkthrough says so.
- `abs_dwellings_exposed` gets `CHECK (>= 0)`. Mesh blocks with NULL geometry contribute nothing.
- `osm_buildings_per_dwelling` = buildings_exposed / abs_dwellings_exposed, NULL when the denominator is 0. It is a ratio, not completeness, because OSM buildings include sheds and commercial buildings.
- Rows are also written for Postal Areas with `buildings_exposed = 0` and `abs_dwellings_exposed > 0`, because those show where OSM coverage is missing.

## Acceptance Criteria

- [ ] A mesh block with 10 dwellings and half its area inside the buffer contributes 5.0 within 1e-6 (db test).
- [ ] Two overlapping buffers over one mesh block do not double-count its area (db test).
- [ ] The ratio is NULL when `abs_dwellings_exposed` is 0 (db test).
- [ ] A Postal Area with exposed dwellings and no OSM buildings gets a row with `buildings_exposed = 0` (db test).
- [ ] Running a date twice leaves the mart checksum unchanged (db test).
- [ ] `docs/walkthroughs/17-dwellings.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (branch story/st-f5e9, S16 merged)

- S16 is in: `src/fire_exposure/sql/migrations/1601_exposure_mart.sql`, `src/fire_exposure/sql/transforms/exposure_daily.sql`, `src/fire_exposure/exposure.py`, `tests/exposure_helpers.py`, `docs/walkthroughs/16-exposure.md`. The ABS loader (S13b) is in: `ref.mesh_block(mb_code_2021, dwellings, poa_code_2021, geom MultiPolygon 9473 NULLable)` and `ref.postal_area`.
- Next migration number is `1701_` (story NN uses `NN01_`). Last existing is `3801_`; the runner orders by number, so 1701 applies before 3801 on a fresh DB and after it on a DB that already ran 3801 (check `src/fire_exposure/db.py` `migrate` accepts out-of-order, as 1601 vs 3801 already do).
- Current mart: `mart.exposure_daily` has `buildings_exposed`, `hotspots`; `mart.exposure_current` is a view listing those columns explicitly. `exposure.py::compute_exposure` unpacks 4-tuples `(poa, radius, n, h)` from the transform and inserts them. Existing tests build mesh blocks with `geom NULL, dwellings 1` (`add_mesh_block` helper), so under the new SQL they contribute 0 and every existing expectation (HAND_EXPECTED, oracle, CLI) stays valid. Do not change those expectations.
- A percent sign may appear in the transform only as a named placeholder, including in comments (`test_transform_sql_percent_signs_are_placeholders`). The placeholder set must stay unchanged.

## Steps

1. `src/fire_exposure/sql/migrations/1701_abs_dwellings.sql` (new). The mart is derived and nothing has been published, so delete existing mart rows first (`DELETE FROM mart.exposure_daily; DELETE FROM mart.exposure_computed;`, daily first because of the FK), with a comment saying dates must be recomputed. Then `ALTER TABLE mart.exposure_daily ADD COLUMN abs_dwellings_exposed double precision NOT NULL CHECK (abs_dwellings_exposed >= 0)` and `ADD COLUMN osm_buildings_per_dwelling double precision CHECK (osm_buildings_per_dwelling >= 0)` (NULL allowed). `CREATE OR REPLACE VIEW mart.exposure_current` with the same SELECT plus the two new columns appended at the end. Header comment states the dwellings-spread-evenly assumption, that a row now exists for a Postal Area with exposed buildings OR exposed dwellings, and that 1601's "row only if one exposed building" comment is superseded. Never edit 1601.
   Tests (`tests/test_exposure_schema.py`): update the column-order assertion; make the `add_daily` helper supply `abs_dwellings_exposed` (default 0.0) and optional ratio; update the `SELECT *` expectations of the view test (two extra trailing values); add a test that `abs_dwellings_exposed = -1` raises CheckViolation, NULL raises NotNullViolation, ratio NULL is allowed, ratio -1 raises CheckViolation, and the view exposes both columns.
2. `src/fire_exposure/sql/transforms/exposure_daily.sql`. Keep `radius`, `passing`, `version_building`, `exposed`, `hit` as they are. Add:
   - `buffer_union`: per radius, `ST_UnaryUnion(ST_Collect(ST_Buffer(p.geom, r.radius_m)))` over `passing p` cross join `radius r`, grouped by radius_m (HAVING at least one passing hotspot). A single union per radius is what stops two overlapping buffers double-counting a mesh block.
   - `abs_exposed`: join `buffer_union u` to `ref.mesh_block m` on `m.geom IS NOT NULL AND ST_Intersects(m.geom, u.geom)` and `m.dwellings > 0 AND ST_Area(m.geom) > 0`; share = `CASE WHEN ST_Covers(u.geom, m.geom) THEN 1.0 ELSE ST_Area(ST_Intersection(m.geom, u.geom)) / ST_Area(m.geom) END`; `sum(m.dwellings * share ORDER BY m.mb_code_2021)` grouped by `u.radius_m, m.poa_code_2021`, keeping rows where the sum is greater than 0. The ordered aggregate makes float summation deterministic so reruns are byte-identical. Mesh blocks with NULL geom contribute nothing.
   - Final SELECT: FULL OUTER JOIN of the existing `exposed`+`hit` result with `abs_exposed` on `radius_m` and `poa_code_2021 IS NOT DISTINCT FROM`. Output columns: `poa_code_2021, radius_m, buildings_exposed` (COALESCE 0, integer), `hotspots` (COALESCE 0, integer), `abs_dwellings_exposed` (COALESCE 0, double precision), `osm_buildings_per_dwelling` = `CASE WHEN abs > 0 THEN buildings::double precision / abs END`. Order by `poa NULLS FIRST, radius_m`. NULL-poa rows (unassigned buildings) have abs 0 and stay unassigned.
   - Update the header comment (rows now for buildings or dwellings, `hotspots` 0 for dwelling-only rows, the even-spread assumption, ST_Buffer polygon approximation of the circle), no percent signs.
3. `src/fire_exposure/exposure.py`: unpack 6-tuples, insert the two new columns, keep `rows_written` and the unassigned logic (`poa is None` rows use the buildings count), update the module docstring (rows widened, dwellings weighting). `ExposureResult` unchanged.
4. `tests/exposure_helpers.py`: extend `add_mesh_block` with keyword-only `dwellings: int = 1` and `geom: str | None = None` (WKT, EPSG 9473, wrapped with `ST_Multi` when inserting); add `abs_rows(conn, day=DAY, profile="default")` returning `(poa, radius, buildings, hotspots, abs_dwellings_exposed, ratio)` ordered by poa, radius. Include the new columns in `mart_checksum` only if it already covers `d::text` (it does, whole row), so no change there.
5. `tests/test_exposure_dwellings.py` (new, all `@pytest.mark.db`, use `eh.migrated`). Mesh-block geometry for the half-area test is built so the answer is exact: with the hotspot at (X0, Y0) and radius 1000, take `B = ST_Buffer(ST_SetSRID(ST_MakePoint(X0,Y0),9473), 1000)` and set the mesh block to `ST_Multi(ST_Union(B, ST_Translate(B, 2500, 0)))` (two disjoint copies, so exactly half the area lies inside the 1000 m buffer; build it in SQL in the test, not WKT). Tests:
   - half area: 10 dwellings, one building in it, hotspot at origin: row (poa, 1000) has `abs_dwellings_exposed` within 1e-6 of 5.0; at radii 5000 and 10000 the share is 1.0 so the value is 10.0 (proves ST_Covers branch).
   - overlap: a 100 m square mesh block with 8 dwellings fully inside two hotspots 200 m apart at radius 1000: value is 8.0, not 16.0.
   - partial overlap of two buffers over one block still equals the area of the union share (block straddling; expected computed in the test with `ST_Area(ST_Intersection(block, ST_Union(ST_Buffer(h1,r),ST_Buffer(h2,r))))/ST_Area(block)*dwellings` queried from PostGIS, compared within 1e-6).
   - ratio NULL: a building exposed in a postal area whose mesh block has NULL geom gives `abs_dwellings_exposed = 0` and ratio IS NULL; a postal area with 4 buildings and 2.0 dwellings exposed gives ratio 2.0.
   - dwelling-only row: a mesh block with dwellings inside the buffer and no buildings in the version yields a row with `buildings_exposed = 0`, `hotspots = 0`, `abs_dwellings_exposed > 0`, ratio 0.0.
   - no row for a postal area whose mesh blocks are outside every buffer and has no exposed buildings.
   - NULL-geom mesh block with 50 dwellings contributes nothing and no row appears.
   - rerun: compute the date twice with a non-trivial fixture (fractional shares); `eh.mart_checksum` is unchanged.
   - dwellings > 0 filter: a mesh block with 0 dwellings adds no row.
6. `docs/walkthroughs/17-dwellings.md` (new) with H2 sections What changed, Why, How to check, Likely questions, matching the style of `16-exposure.md` (flat factual prose, no em dashes, no home paths). It states the even-spread assumption, the ST_Buffer polygon approximation (default 8 segments per quarter, area slightly under the true circle while ST_DWithin used for buildings is exact distance, so dwellings are marginally under-counted relative to buildings), ratio not completeness, dwelling-only rows showing missing OSM coverage, `hotspots = 0` on those rows, mesh blocks with NULL geom ignored, non-spatial postal codes such as 9797 appear as rows if their mesh blocks have geometry inside a buffer, and that the migration clears derived mart rows. Include exact commands and the actual test counts after running.
7. Gates: `scripts/db-up`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (prints nothing).

## What each test proves
- half-area/overlap tests: area share and union semantics (acceptance 1 and 2).
- ratio-NULL: denominator 0 handled (acceptance 3).
- dwelling-only row: Postal Area with dwellings and no buildings gets `buildings_exposed = 0` (acceptance 4).
- rerun checksum: determinism including float aggregation (acceptance 5).
- schema tests: CHECK constraints, view columns.

## Implementation Notes

## Questions
