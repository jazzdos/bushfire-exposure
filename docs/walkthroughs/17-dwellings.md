# 17 Dwellings

## What changed

- `src/fire_exposure/sql/migrations/1701_abs_dwellings.sql` (new) widens the mart.
  - It first deletes every row of `mart.exposure_daily` and `mart.exposure_computed`. The mart is derived and nothing is published yet, so each date is recomputed with the `exposure` command.
  - It adds `abs_dwellings_exposed double precision NOT NULL CHECK (abs_dwellings_exposed >= 0)` and `osm_buildings_per_dwelling double precision CHECK (osm_buildings_per_dwelling >= 0)` to `mart.exposure_daily`. The ratio is nullable. The primary key and the foreign key to `mart.exposure_computed` are unchanged.
  - It replaces the view `mart.exposure_current` so it ends with the two new columns. The version choice is unchanged.
  - Its header comment supersedes the 1601 rule that a row needs one exposed building. A row now exists for a Postal Area with exposed buildings or exposed dwellings.
- `src/fire_exposure/sql/transforms/exposure_daily.sql` (changed) gains three CTEs and a new final select.
  - `buffer_union` builds one geometry per radius: `ST_UnaryUnion(ST_Collect(ST_Buffer(p.geom, r.radius_m)))` over the passing hotspots. A radius with no passing hotspot produces no row.
  - `abs_exposed` joins each union to `ref.mesh_block` where the geometry is not NULL and intersects the union, for blocks with `dwellings > 0` and `ST_Area(geom) > 0`. Each block adds `dwellings` times a share. The share is 1.0 when `ST_Covers(union, block)` is true and otherwise `ST_Area(ST_Intersection(block, union)) / ST_Area(block)`. The sum is grouped by radius and Postal Area, uses `ORDER BY m.mb_code_2021` inside the `sum`, is cast to `double precision`, and groups with a sum of 0 are dropped.
  - `counted` is the old result (the `exposed` and `hit` CTEs joined), unchanged in meaning.
  - The final select is a `FULL OUTER JOIN` of `counted` and `abs_exposed` on radius and Postal Area (`IS NOT DISTINCT FROM`, so a NULL Postal Area still matches). Missing building counts become 0, missing hotspot counts become 0, and missing dwellings become 0. The ratio is `buildings_exposed / abs_dwellings_exposed` when dwellings are above 0 and NULL otherwise. Rows are ordered by Postal Area with NULLs first, then radius.
  - The caller still drops any row with a NULL Postal Area and counts it as unassigned in `meta.run.counts`.
- `src/fire_exposure/exposure.py` (changed).
  - The insert into `mart.exposure_daily` now writes the two new columns, so each result row is a six-tuple `(poa, radius, buildings, hotspots, dwellings, ratio)`.
  - The unassigned count loop unpacks `poa, radius, n, *_` so the extra columns do not matter there.
  - The module docstring gains the dwellings rule as item 4, and the byte-identical rerun rule is now item 5.
- `tests/exposure_helpers.py` (changed).
  - `add_mesh_block` takes keyword arguments `dwellings` (default 1) and `geom` (WKT in EPSG:9473, NULL by default), so existing callers still get a block with no geometry.
  - `add_mesh_block_sql` inserts a block whose geometry is a SQL expression with parameters. The tests use it for a block built from two discs.
  - `abs_rows` reads back `(poa, radius, buildings, hotspots, dwellings, ratio)` for a date and profile.
- `tests/test_exposure_schema.py` (changed). The `add_daily` helper writes the new columns. The column list and the view rows include them. Two new tests are listed below.
- `tests/test_exposure_dwellings.py` (new, 8 tests). Every block here uses a far-away building version unless the test needs buildings, and the tolerance is 1e-6 dwellings.
  - `test_half_the_block_inside_the_buffer`: a block made of two discs, 10 dwellings, with a hotspot at the first disc. At 1000 m exactly half the block is inside, so the result is 5.0. At 5000 m and 10000 m it is covered, so the result is 10.0.
  - `test_overlapping_buffers_count_a_block_once`: two hotspots 200 m apart over one 100 m block of 8 dwellings. Every radius gives 8.0, not 16.0.
  - `test_partial_overlap_matches_postgis_union_share`: a 3000 m block of 7 dwellings and two hotspots 1500 m apart. For each radius the result equals an independent PostGIS expression, the intersection area with a union of two buffers over the block area times dwellings. The 1000 m result is strictly between 0 and 7.
  - `test_ratio_is_null_without_mapped_dwellings`: a block with 5 dwellings and no geometry, plus one exposed building. The rows have 1 building, 0.0 dwellings and a NULL ratio.
  - `test_ratio_is_buildings_over_dwellings`: four buildings in a block of 2 dwellings. The ratio is 2.0 at every radius.
  - `test_dwelling_only_postal_area_gets_a_row`: a block in a Postal Area with no building. The rows have 0 buildings, 0 hotspots, 6.0 dwellings and a ratio of 0.0.
  - `test_no_row_when_nothing_is_exposed`: a block out of range, a block with 0 dwellings and a block with no geometry. No rows are written.
  - `test_rerun_is_byte_identical_with_fractional_shares`: two blocks with non-integer shares. The mart checksum is the same after a second compute, and the test checks that at least one dwelling figure is fractional so the check is not vacuous.
- Tests added to `tests/test_exposure_schema.py` (2): `test_dwelling_columns_constraints` shows a negative dwelling figure and a negative ratio violate their CHECKs, a NULL dwelling figure violates NOT NULL, and a NULL ratio is accepted. `test_exposure_current_ends_with_dwelling_columns` checks the last four view columns.
- `tests/test_exposure.py` is unchanged. Its 31 tests still pass because the hand fixture has mesh blocks with no geometry, so no dwelling-only rows appear.

## Why

- ABS publishes dwellings per mesh block, not per building or per point. The check assumes dwellings are spread evenly within a block, so a block's exposed dwellings are `dwellings` times the share of its area inside the buffers. This is an estimate and the note says so.
- One union of buffers per radius, not a sum over hotspots. A per-hotspot sum would count a block once for each hotspot buffer that touches it, so a fire front with many hotspots would inflate dwellings in the same way a building-hotspot pair count inflates buildings. The union covers each part of the plane once, so overlapping buffers do not double-count area.
- The `ST_Covers` shortcut. A block fully inside the union has a share of exactly 1, so it skips `ST_Intersection` and the division. This is cheaper, and it avoids a rounding result such as 0.9999999 for a covered block.
- The ordered `sum` (`ORDER BY m.mb_code_2021`). Floating-point addition depends on order, and PostgreSQL gives no order guarantee for an aggregate without one. Ordering the input makes the sum the same on every rerun, so the mart stays byte-identical, which the design requires.
- `ST_Buffer` is a polygon approximation of a circle (8 segments per quarter circle by default), and the polygon sits inside the true circle. The buffer area is therefore slightly under the true circle. Building exposure uses exact `ST_DWithin` distance. So dwellings are marginally under-counted relative to buildings at the same radius. The difference is small against the input uncertainty of a hotspot location, and the S20 comparison can revisit the buffer form.
- The output is a ratio, not a completeness figure. OSM buildings include sheds, garages and commercial buildings, while ABS counts dwellings. A ratio of 3 does not mean 3 buildings per home is complete or incomplete. It is a number to compare across Postal Areas and dates. S19 sets the flags.
- Dwelling-only rows (`buildings_exposed` 0, `hotspots` 0) show where OSM coverage is missing. ABS says homes are inside a buffer and OSM has no building there. Dropping those rows would hide the gap the check exists to find.
- A mesh block with a NULL geometry contributes nothing, because there is no area to take a share of. Its dwellings are never counted, and the ratio can be NULL as a result.
- A Postal Area code with no boundary, such as a non-spatial code like 9797, still appears as a row when its mesh blocks have geometry inside a buffer. The Postal Area comes from `ref.mesh_block.poa_code_2021`, so no Postal Area polygon is needed.
- The migration deletes the derived mart rows, because nothing is published and each date is recomputed. Rows computed before 1701 have no dwelling figure, and a default of 0 would look like a real answer. An applied migration is not edited, so the delete sits in 1701.
- `double precision` for both figures. The share is a ratio of areas, so the dwelling figure is fractional, and `numeric` would suggest exact decimal precision the estimate does not have.

## How to check

Colima must be running. `scripts/db-up` is safe to repeat.

```
scripts/db-up
```

Expected: no output, exit 0.

```
uv run pytest -q tests/test_exposure_dwellings.py tests/test_exposure.py tests/test_exposure_schema.py
```

Expected output:

```
.............................................                            [100%]
45 passed in 143.18s (0:02:23)
```

The timing varies. The count is 8 + 31 + 6, where `tests/test_exposure.py` has 19 test functions that expand to 31 cases.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected output:

```
All checks passed!
148 files already formatted
Success: no issues found in 28 source files
```

```
scripts/scan-identity
```

Expected: no output, exit 0.

## Likely questions

- Why a union and not a per-hotspot sum? Each hotspot buffer is a disc, and discs of nearby hotspots overlap. Summing per hotspot counts the overlap once per disc, so the figure follows hotspot density. The union counts each piece of area once. The overlap test puts two hotspots over one block of 8 dwellings and expects 8.0.
- Why `double precision`? The dwelling figure is a count multiplied by an area share, so it is fractional. The share is an estimate from a polygon approximation, and decimal exactness would add no meaning. It also keeps the ordered sum fast.
- Why is the ratio NULL and not 0 when there are no dwellings? Zero would say "no buildings per dwelling", which is a measurement. With no mapped dwellings the denominator is 0, so there is no ratio. NULL says it is undefined, and the CHECK still allows it. A ratio of 0.0 is a real value that appears in a dwelling-only row, where there are dwellings and no buildings.
- Why are there rows with zero buildings? They are Postal Areas where ABS places dwellings inside a buffer and OSM has no exposed building. They show missing OSM coverage. Without them the mart would show nothing for that area.
- What does a ratio below some threshold mean? A low ratio means few OSM buildings for the dwellings in range, which may mean OSM is incomplete there. A high ratio can mean sheds and commercial buildings. The note sets no threshold. S19 sets the flag thresholds later.
- What happens to hotspots on dwelling-only rows? The `hotspots` column is 0. It counts distinct passing hotspots within the radius of at least one counted building, and a row with no counted building has none. A fire can still be near the dwellings in that row. The row says only that no OSM building was found.
- Does an existing mart survive the migration? No. 1701 deletes all rows of `mart.exposure_daily` and `mart.exposure_computed`. Run `fire-exposure exposure --date YYYY-MM-DD` for each date to refill it.
- What does the union cost at 10000 m? The union geometry grows with the number of hotspots and the radius, and the mesh block join and the intersection run on it. This note has no measured figure. S20 compares query forms with `EXPLAIN ANALYZE`, and this transform is the baseline for the dwellings part as well.
- Why are dwellings slightly low compared with buildings? Buildings use exact `ST_DWithin` distance. Dwellings use a polygon buffer that sits just inside the true circle, so a block near the edge of the radius gets a slightly smaller share. The effect is small at 8 segments per quarter and is smaller than the location error of a hotspot.
- What if two hotspots are at the same point? Their buffers are identical, so the union equals one buffer. The result is the same as with one hotspot, and `hotspots` still counts both.
