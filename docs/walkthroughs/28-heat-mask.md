# 28 Static heat-source mask

## What changed

- `src/fire_exposure/heat_mask.py` (new): `load_heat_mask_config` reads the thresholds, `build_heat_mask` rebuilds `ref.static_heat_source` and `mask_checksum` hashes the result so a rebuild from the same history has the same checksum.
- `src/fire_exposure/sql/transforms/static_heat_cells.sql` (new): one SELECT that returns per-cell statistics (`cell_id`, `ix`, `iy`, `total_days`, `sp_type2`, `max_days`, `window_start`, `window_days`, `window_months`, `masked`, `reason`). Named parameters are `cell_size_m`, `window_days`, `min_days`, `min_months` and `cell_filter` (a text array or NULL). The build embeds it as a subquery and the read-only check below runs the same text.
- `src/fire_exposure/profiles.toml`: new `[heat_mask]` table with `min_days = 16` and `min_months = 3`. These are the initial values from design section 6, unchanged. No reason is needed because nothing was tuned.
- `src/fire_exposure/cli/ref_build_heat_mask.py` (new): `fire-exposure ref build-heat-mask`, one `meta.run` row of kind `manual`, prints the cell count, thresholds and checksum.
- `src/fire_exposure/orchestration/steps.py` and `src/fire_exposure/orchestration/definitions.py`: the Dagster asset `static_heat_source` and the job `heat_mask_job` (selection is that asset only). There is no schedule. Run it after backfills.
- `src/fire_exposure/checks.toml`: `low_buildings_per_dwelling.params.min_ratio` goes from 0.3 to 0.0. The value is the 5th percentile of the ratio over 2020-07-01 to 2021-06-30, rounded down to 0.05, and that percentile is 0. See the flag under How to check.
- `tests/test_checks.py`: `EXPECTED` pins `min_ratio` 0.0. The two low-ratio SQL cases now set `min_ratio` 0.3 on the check they run, because with the shipped value at 0 the check cannot fire and they would no longer test the SQL.
- `tests/test_heat_mask.py` and `tests/test_cli_ref_build_heat_mask.py` (new), plus three cases added to `tests/test_orchestration.py` for the asset and job.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: one sentence in section 6 (False positives) naming `[heat_mask]` in `profiles.toml` and stating that both thresholds are judged on the same window.
- No migration. `ref.static_heat_source` already exists.

## Why

- The rule. A cell is 1 km square in EPSG:9473, named `ix_iy` from `floor(x / 1000)` and `floor(y / 1000)`. Every row of `core.hotspot` counts, NRT and SP, every sensor and type, because NRT rows have no `type`. Rows reduce to distinct (cell, UTC day) pairs. A cell is masked when some 365-day window holds detections on at least 16 distinct days that fall in at least 3 calendar months.
- The month spread guards against one long fire. A single fire can burn on one spot for 3 weeks and clear 16 days, but it sits in one or two months. A flare, refinery or power station burns across the year.
- Both thresholds are judged on the same window. If 16 days came from one window and 3 months from another, a cell with a burst in one month and a lone detection in each of two other months a year apart would pass, which is the case the month test exists to stop. The SQL picks each cell's window by qualifying first, so a cell is masked whenever any one window meets both.
- SP type 2 counts go into `reason` only. MODIS type 2 includes detections in urban land-cover pixels, which are exposure cases, and VIIRS SP files before the May 2025 reprocessing labelled some type 2 as 0. A type flag would mask real urban fires and miss static sources, so it is evidence for the reader, never a trigger.
- One SQL text serves the build and the report. The read-only walkthrough query below is the file the build runs, so the table in this note cannot drift from what the build would write.
- DELETE and INSERT run in one transaction under an advisory lock. A reader of the mart transform sees the old mask or the new one, never an empty or half-built table, and two builds cannot interleave.
- The threshold reset uses the 5th percentile. The advisory check should flag the low tail of the WA-wide history, so its minimum is set from the history, as the design doc says. The percentile is taken on the mart as computed before the mask. After the live rebuild and mart recompute it may move.

## How to check

Gates and targeted tests (Colima running, `scripts/db-up` run):

```
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
uv run pytest -q tests/test_heat_mask.py tests/test_cli_ref_build_heat_mask.py tests/test_orchestration.py tests/test_checks.py tests/test_exposure_config.py
```

Everything below ran read-only on luminosity on 2026-11-22 at about 23:40Z to 23:50Z, with no exposure statement active. The scratch files are in `~/projects/fire-exposure/load-checks/st-06f9/` on luminosity: `ro.py` and a copy of `static_heat_cells.sql`. `ro.py` reads SQL from stdin, takes the named parameters as a JSON argument, connects with `FIRE_EXPOSURE_DSN` from the container environment, runs in one transaction with `SET TRANSACTION READ ONLY` that is always rolled back, and prints rows tab separated.

History used: `core.hotspot` holds 356916 rows. That is two disjoint blocks: the 2020-21 season (365 dates, 2020-07-01 to 2021-06-30, 337067 rows from the SP backfill) and 5 dates in November 2026 (2026-11-17 to 2026-11-21, 19849 rows). There is nothing between 2021-06-30 and 2026-11-17, so every 365-day window sees at most one season.

### Site coordinates

| Site | lat, lon | Datum | Source |
|---|---|---|---|
| Alcoa Pinjarra alumina refinery | -32.64676, 115.94665 | unstated | https://en.wikipedia.org/wiki/Pinjarra_Power_Station (infobox; the article says the station is located in Alcoa's Pinjarra Alumina Refinery, so this is the power station inside the refinery, not the refinery gate) |
| Muja Power Station | -33.4463, 116.307 | unstated | https://en.wikipedia.org/wiki/Muja_Power_Station (infobox) |
| Collie Power Station | -33.342, 116.262 | unstated | https://en.wikipedia.org/wiki/Collie_Power_Station (infobox) |
| Bluewaters Power Station | -33.330601, 116.227816 | unstated | https://en.wikipedia.org/wiki/Bluewaters_Power_Station (infobox) |
| Karratha Gas Plant (Burrup Peninsula) | -20.6007, 116.7765 | unstated | Engineers Australia, North West Shelf Project heritage nomination, location field: https://portal.engineersaustralia.org.au/system/files/engineering-heritage-australia/nomination-title/HRP.North%20West%20Shelf%20Project.Nomination.V6.7%20Oct%202017.pdf |
| Pluto LNG (extra) | -20.610076725443772, 116.77545479576584 | unstated | https://en.wikipedia.org/wiki/Pluto_LNG (infobox) |

The Wikipedia article for the Karratha Gas Plant has no coordinates, and the Alcoa and Woodside pages found gave none. The Wikipedia pages do not name a datum. The points are treated as WGS 84, EPSG:4326, which differs from GDA2020 by about 2 m, far below the 1 km cell size.

### Cell step

```
SELECT name, lat, lon,
  floor(ST_X(p) / 1000)::integer AS ix,
  floor(ST_Y(p) / 1000)::integer AS iy,
  floor(ST_X(p) / 1000)::integer::text || '_' || floor(ST_Y(p) / 1000)::integer::text AS cell_id
FROM (
  SELECT name, lat, lon, ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 9473) AS p
  FROM (VALUES ('Alcoa Pinjarra', -32.64676, 115.94665), ('Muja', -33.4463, 116.307),
    ('Collie', -33.342, 116.262), ('Bluewaters', -33.330601, 116.227816),
    ('Karratha Gas Plant', -20.6007, 116.7765),
    ('Pluto LNG', -20.610076725443772, 116.77545479576584)) v(name, lat, lon)
) s
```

Run with `ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At' < cells.sql`. The cell ids are `-1491_-3654`, `-1447_-3738`, `-1452_-3727`, `-1456_-3726`, `-1575_-2305` and `-1575_-2306`, in the order of the table above.

### Stats step

The shared SQL with the six cells as `cell_filter`, thresholds from `profiles.toml`:

```
cd ~/projects/fire-exposure/load-checks/st-06f9    # on luminosity
docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat ro.py)" \
  '{"cell_size_m":1000,"window_days":365,"min_days":16,"min_months":3,"cell_filter":["-1491_-3654","-1447_-3738","-1452_-3727","-1456_-3726","-1575_-2305","-1575_-2306"]}' \
  < static_heat_cells.sql
```

With `cell_filter` set the SQL returns exactly the named cells that have detections. A cell with none is absent from the output.

| Site | cell_id | total_days | max_days | window_months | sp_type2 | masked |
|---|---|---|---|---|---|---|
| Alcoa Pinjarra | -1491_-3654 | 0 (no detections in the cell) | 0 | n/a | 0 | no |
| Muja | -1447_-3738 | 0 (no detections in the cell) | 0 | n/a | 0 | no |
| Collie | -1452_-3727 | 0 (no detections in the cell) | 0 | n/a | 0 | no |
| Bluewaters | -1456_-3726 | 0 (no detections in the cell) | 0 | n/a | 0 | no |
| Karratha Gas Plant | -1575_-2305 | 266 | 262 | 12 | 462 | yes |
| Pluto LNG | -1575_-2306 | 5 | 3 | 3 | 0 | no |

`max_days` is the highest distinct-day count in any 365-day window. `window_months` is the month spread of the chosen window. `sp_type2` counts rows, not days. For the Karratha cell the chosen window starts 2020-07-03 and holds 262 days over 12 months. For the Pluto cell the chosen window has 3 days, so it is far under 16 days even though it spans 3 months. The `masked` column agrees with the two thresholds for every row returned, in this table and in the full run below.

The four south-west sites have no detections inside their own 1 km cell in the 365 dates of 2020-21 or the 5 dates of November 2026. For context, a read-only count of distinct detection days within a radius of each point:

| Site | within 1 km | within 2 km | within 3 km | within 5 km |
|---|---|---|---|---|
| Alcoa Pinjarra | 1 | 1 | 2 | 8 |
| Muja | 0 | 1 | 1 | 6 |
| Collie | 0 | 0 | 0 | 1 |
| Bluewaters | 0 | 0 | 0 | 1 |
| Karratha Gas Plant | 302 | 316 | 320 | 320 |
| Pluto LNG | 53 | 318 | 320 | 320 |

To rule out a coordinate or transform error, one more read-only query gives the distance from each site point to the nearest `core.hotspot` detection, and the count of detections (rows, not days) within 2 km and 5 km. Distances are in EPSG:9473 metres, taken from the same transform as the cell step.

```
WITH site AS (
  SELECT name, ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 9473) AS p
  FROM (VALUES ('Alcoa Pinjarra', -32.64676, 115.94665), ('Muja', -33.4463, 116.307),
    ('Collie', -33.342, 116.262), ('Bluewaters', -33.330601, 116.227816),
    ('Karratha Gas Plant', -20.6007, 116.7765),
    ('Pluto LNG', -20.610076725443772, 116.77545479576584)) v(name, lat, lon)
)
SELECT s.name,
  round((n.d / 1000.0)::numeric, 2) AS nearest_km,
  (SELECT count(*) FROM core.hotspot h WHERE ST_DWithin(h.geom, s.p, 2000)) AS det_2km,
  (SELECT count(*) FROM core.hotspot h WHERE ST_DWithin(h.geom, s.p, 5000)) AS det_5km
FROM site s
CROSS JOIN LATERAL (
  SELECT ST_Distance(h.geom, s.p) AS d FROM core.hotspot h ORDER BY h.geom <-> s.p LIMIT 1
) n
```

Run with `ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SET default_transaction_read_only = on" -f -' < nearest.sql`. Result:

| Site | nearest detection (km) | detections within 2 km | detections within 5 km |
|---|---|---|---|
| Alcoa Pinjarra | 0.50 | 1 | 49 |
| Muja | 1.05 | 1 | 12 |
| Collie | 3.89 | 0 | 1 |
| Bluewaters | 4.43 | 0 | 1 |
| Karratha Gas Plant | 0.15 | 1748 | 2029 |
| Pluto LNG | 0.04 | 1689 | 2029 |

The Karratha and Pluto points sit on top of thousands of detections, so the transform and the coordinates are right for those two. For Collie and Bluewaters the nearest detection is 3.9 and 4.4 km away with one detection inside 5 km, so the zero in their cells is real for this history (the 2020-21 season plus 5 November 2026 dates, not continuous coverage). For Alcoa Pinjarra and Muja the nearest detection is 0.5 and 1.05 km away, in the next cell over (`-1491_-3653` for Alcoa, `-1446_-3739` for Muja), and each has one detection within 2 km. That is the cell-boundary case, but it is a single detection on one day, so no 1 km cell around either point comes close to 16 days.

The Pluto point is in the cell next to the Karratha cell. Detections within 2 km of it fall on 318 distinct days, and only 5 days fall in its own cell, so the rest are in neighbouring cells.

### Whole-history run

The same SQL with `cell_filter` null:

```
docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat ro.py)" \
  '{"cell_size_m":1000,"window_days":365,"min_days":16,"min_months":3,"cell_filter":null}' \
  < static_heat_cells.sql
```

- 62 candidate cells (`total_days >= 16`), of which 60 are masked.
- 31 of the 60 masked cells have `sp_type2 > 0`.
- The two candidates that are not masked: `-1490_-3684` (max 15 days over 7 months, one day short of the day threshold) and `-1613_-3310` (max 20 days in 2 months, so a single burst fails the month test).
- **Near miss: `-1490_-3684` is a known static source.** Its centre is at about -32.915, 115.916 (GDA2020, from EPSG:9473 centre of the cell). The Alcoa Wagerup alumina refinery is at about -32.9175, 115.912 (exploroz.com/places/62268; also in the Wikipedia list of alumina refineries), within about 300 m of the cell centre. It misses the mask by one day on the 16-day threshold. This bears on the design's "tuned after the 2020-21 backfill": on one season of history the thresholds let at least one real refinery through. It is raised for Jarrod and for the follow-up story (st-3b92 or the live rebuild story) to decide whether `min_days` should drop. This story keeps 16 and 3 as specified. `-1613_-3310` (about -29.461, 115.133) is not matched to a site.
- The 10 masked cells with the most days in their chosen window: `-994_-3402`, `-1741_-2449`, `-1575_-2305`, `-1709_-2343`, `-1741_-2450`, `-1709_-2344`, `-1575_-2304`, `-994_-3401`, `-1576_-2307`, `-1728_-2249`. All 10 hold 217 to 315 days over 12 months, which is a static source and not a fire. Cell centres (GDA2020 lat, lon): `-994_-3402` -30.868, 121.491 (about the Kalgoorlie nickel smelter); `-994_-3401` -30.859, 121.492 (the adjacent cell); `-1741_-2449` -21.692, 115.001 and `-1741_-2450` -21.700, 115.000; `-1575_-2305` -20.597, 116.773, `-1575_-2304` -20.588, 116.774 and `-1576_-2307` -20.614, 116.761; `-1709_-2343` -20.786, 115.444 and `-1709_-2344` -20.795, 115.442; `-1728_-2249` -19.927, 115.379. Only the Kalgoorlie pair has been matched to a named site here.

### Percentile and the check threshold

```
SELECT percentile_cont(0.05) WITHIN GROUP (ORDER BY osm_buildings_per_dwelling) AS p05,
  floor((percentile_cont(0.05) WITHIN GROUP (ORDER BY osm_buildings_per_dwelling))::numeric / 0.05) * 0.05 AS rounded,
  count(*), count(DISTINCT utc_date)
FROM mart.exposure_current
WHERE utc_date BETWEEN '2020-07-01' AND '2021-06-30' AND osm_buildings_per_dwelling IS NOT NULL
```

Result: `p05 = 0`, `rounded = 0.00`, 46143 rows over 365 dates, all radii pooled.

**Flag: the new `min_ratio` is 0.0, which disables `low_buildings_per_dwelling`.** The check selects `osm_buildings_per_dwelling < min_ratio` and the ratio is never negative. The cause is in the data: of 46143 non-null rows, 21348 (46 percent) are exactly 0 and the median is 0.032, so the 5th percentile (and the 1st, 10th and 25th) is 0. The spec was applied as written. The advisory check is therefore off until a later story sets a working threshold. That is st-3b92 (tune the advisory checks), which depends on this story and owns the other advisory thresholds. The value 0.0 is kept here on purpose, as the spec reads.

Dates in the 365-date range with at least one violating row, using the SQL of `low_buildings_per_dwelling.sql` per date (distinct `utc_date` where `osm_buildings_per_dwelling < min_ratio`):

| min_ratio | dates with a violating row | violating rows |
|---|---|---|
| 0.3 (before) | 365 of 365 | 31523 |
| 0.0 (after) | 0 of 365 | 0 |

The story stated 365 for the old value and the query confirms it.

### What did not run

`ref.static_heat_source` on luminosity is still empty: `SELECT count(*) FROM ref.static_heat_source` returned 0 before and after these checks. Nothing was shipped, migrated or written there. Shipping this code, running `fire-exposure ref build-heat-mask` on luminosity and recomputing the mart for 2020-07-01 to 2021-06-30 (so `mart.exposure_history` records the change) follow in a separate live story after merge.

## Likely questions

- The design doc says the mask covers the Collie power stations. Does it? Not on the history held (the 2020-21 season plus 5 dates in November 2026, with nothing in between). The Muja, Collie and Bluewaters cells had no detections at all, and the nearest detections are 1 to 4.4 km away (table above), so that expectation did not hold. The design doc sentence is left unchanged. The Alcoa Pinjarra cell also had none. The cause was not investigated. Either the satellites did not flag these stations, or the single-point coordinates are not where any heat is.
- Why is a named site not masked, for example Pluto LNG? The result is empirical. A flare or boiler only shows up when a satellite overpass sees it and the pixel centre falls in that 1 km cell. The Pluto point is in a cell with 5 detection days, while the cells around it carry the Karratha plant's signal. The four south-west sites have almost no detections in their own cells. A large site can spread its heat over several cells. The coordinates are also single points from public pages (the Alcoa point is the power station inside the refinery), not site boundaries.
- Is there a cell-edge caveat? Yes. A hotspot exactly on a shared cell boundary lies in both cell envelopes (`ST_MakeEnvelope` boundaries are shared), so the mask polygon for one cell can touch a point counted in the next. The counting uses `floor`, which assigns each point to one cell, so this affects only a point on the exact boundary. It was not measured how many stored points sit exactly on a boundary.
- Why not tune the mask to catch the named sites? The thresholds come from the design doc and apply to every cell the same way. Lowering them until the Collie stations pass would also mask cells that burned for a long season or a few separate fires. The named sites are a sanity listing, not a target, and the table above reports whatever the rule gives. A threshold change needs a reason in a story and its walkthrough.
- What happens to the figures after the live rebuild? The mask goes from 0 to 60 cells (on the history held: the 2020-21 season plus 5 dates in November 2026) and the mart transform drops hotspots inside those cells. Counts fall for dates whose detections lay in those cells, which includes the Karratha plant cells. The recompute for 2020-07-01 to 2021-06-30 writes new versions to `mart.exposure_history`, so the reported and final figures keep both the before and after. The percentile may shift too, because it was taken on the mart as computed before the mask.
- Will the mask change as history grows? Yes. Each build uses all of `core.hotspot`, so a cell that gains 16 days across 3 months joins the mask on the next build, and the checksum changes. A cell that leaves one year's window keeps its place only if some other 365-day window qualified. Rebuild after backfills, then recompute the mart for the affected dates.
- Why is `window_days` 365 and the cell size 1000 fixed in code and not in `profiles.toml`? The design doc fixes the rule at 1 km and 365 days. Only the two initial thresholds are marked as tunable.
