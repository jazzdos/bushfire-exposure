# Exposure method

This document explains how the pipeline computes the number of buildings exposed to active fire in Western Australia, and what the figures can and cannot say; the README section "Exposure method and limits" is the short version.

## Summary

The pipeline counts buildings in Western Australia that lie within a set distance of at least one passing satellite hotspot. The count is made per Postal Area, per radius and per UTC day. A hotspot passes when it meets the filter profile `default` and is not inside a cell of the static heat-source mask. The radii are 1 km, 5 km and 10 km.

The flow, in the order the data moves:

1. FIRMS hotspot files are fetched, landed unchanged and loaded into `core.hotspot`, one slice per sensor and UTC day (`core.hotspot_slice`).
2. ABS mesh blocks, Postal Areas and dwelling counts, and OSM buildings, are loaded as reference data. Each building is given its mesh block once, at load.
3. For one UTC date, `src/fire_exposure/sql/transforms/exposure_daily.sql` finds the passing hotspots, counts the distinct buildings within each radius of them, and weights the ABS dwellings by area. `src/fire_exposure/exposure.py` writes the result to `mart.exposure_daily` and appends it to the history when it changed.
4. The site publisher reads `mart.exposure_current` and writes CSV and GeoJSON files (see [Lineage](#lineage)). Only per-postcode aggregates are published, as set out in [ADR 0004](decisions/0004-publish-per-postcode-aggregates-only.md).

The outputs are:

- Per Postal Area, radius and UTC date: `buildings_exposed`, `hotspots`, `abs_dwellings_exposed` and `osm_buildings_per_dwelling`.
- A history of every reported version of those rows, kept in the database (`mart.exposure_history_version` and `mart.exposure_history`).
- The published files `data/exposure_latest.csv`, `data/exposure_latest.geojson`, `data/buffers_latest.geojson`, `data/postal_areas.geojson` and one `data/history/YYYY-MM-DD.csv` per date.

The rest of the repository is described in [architecture](architecture.md). The figures are counts of mapped buildings near detections. They are not estimates of damage or of people at risk.

## Inputs

### FIRMS hotspots

Hotspots come from NASA FIRMS. The sensors, the bounding box and the ABS state are set in `src/fire_exposure/areas.toml`, area `wa`:

- The bounding box is west 112.5, south -35.5, east 129.1 and north -13.5 (degrees, EPSG:4326).
- VIIRS_SNPP is requested until 2026-11-02 inclusive. The `until` and `from` dates of a sensor are inclusive UTC dates.
- VIIRS_NOAA20, VIIRS_NOAA21 and MODIS have no date limit.
- The ABS state code is 5 (Western Australia).

Each sensor has two FIRMS products, near real time (NRT, `<sensor>_NRT`) and standard processing (SP, `<sensor>_SP`). SP is published two to five months after the detection and replaces NRT. The rules are in code:

- `src/fire_exposure/sources/firms.py` routes a sensor-day to the SP source when the FIRMS data availability table says SP covers the day, and to NRT otherwise.
- `src/fire_exposure/catchup.py` lists the NRT slices whose sensor was active on that day and whose SP source now covers the day, so they can be fetched again as SP.
- `src/fire_exposure/load/hotspots.py` replaces a whole sensor-day slice at a time. An SP body replaces an NRT slice. An NRT body never overwrites an SP slice. The same body again changes nothing.

Only SP rows carry a `type` (0 presumed vegetation fire, 1 active volcano, 2 other static land source, 3 offshore or water). NRT rows have `type` NULL.

`src/fire_exposure/sources/firms_parse.py` reads VIIRS confidence as the class l, n or h and stores it with a percentage (25, 50 and 90) as a convention of this repository, since FIRMS defines the classes and not the numbers. MODIS confidence is a percentage. The filter uses the VIIRS class itself and the MODIS percentage.

A hotspot has an id that is the sha1 of its longitude and latitude (rounded to 5 decimal places), UTC minute, instrument and satellite. Rows that share an id but differ in value are separate detections that FIRMS reports at the same place and minute. The loader keeps the one with the higher confidence, then the higher FRP, then the first seen, and counts the others as `conflicts_resolved` ([ADR 0006](decisions/0006-same-id-hotspot-conflict-rule.md)).

`core.hotspot` keeps every detection. The filters apply when the mart is built, under a named filter profile. Profile settings are in `src/fire_exposure/profiles.toml`. The default profile is:

- `viirs_confidence` = n, h
- `modis_min_confidence_pct` = 30
- `sp_excluded_types` = 1, 3

The profile also sets `apply_static_mask = true`, which is covered under [Static heat-source mask](#static-heat-source-mask). SP type 2 is kept on purpose. The MODIS user guide says type 2 includes detections in urban land-cover pixels, which are exposure cases, and VIIRS SP files before May 2025 mislabelled type 2 (comment in `src/fire_exposure/profiles.toml`). `filter_profile` is part of the mart key, so profiles never overwrite each other.

### ABS mesh blocks, Postal Areas and dwellings

`src/fire_exposure/load/abs.py` loads one ASGS edition (2021 Mesh Blocks, Postal Areas and the allocation of mesh blocks to Postal Areas) for the configured state. Mesh blocks carry a dwelling count, a person count and the code of the Postal Area they are allocated to. Both boundary files must declare EPSG:7844 and are stored in EPSG:9473. `ref.abs_edition` records the edition and the checksums of the four source files.

### OSM buildings

`src/fire_exposure/load/buildings.py` loads a filtered OpenStreetMap extract into one partition of `ref.building` per extract. `ref.building_version` has one row per extract with its date and checksums. A building is a way or relation outline (polygon) or a node (point), stored in EPSG:9473. Earlier versions are kept.

## Distance bands and buffers

All layers are stored and joined in EPSG:9473 (GDA2020 Australian Albers, metres). The decision and its consequences are in [ADR 0003](decisions/0003-epsg-9473-for-storage-and-distance.md). FIRMS and OSM data are reprojected from EPSG:4326 on load, and the ABS boundaries from EPSG:7844.

The radii are the top-level key `radii_m` of `src/fire_exposure/profiles.toml`, shared by every filter profile. The storage SRID is set by `src/fire_exposure/sql/migrations/0001_base.sql`, which registers it in `spatial_ref_sys` and checks it.

- `radii_m` = 1000, 5000, 10000
- `srid` = 9473

The exposure rule is, for a radius r and a UTC date: a building is exposed when any part of its footprint is within r metres of a passing hotspot of that date. The test is `ST_DWithin` in EPSG:9473 between the building geometry and the hotspot point, so it measures the shortest distance from the point to the outline, or to the building's interior when the hotspot lies inside it. A building mapped as an OSM node is a point and is tested as a point.

The bands are cumulative circles, not rings. Each radius is evaluated on its own against all passing hotspots, so a building within 1 km of a hotspot is also counted at 5 km and at 10 km.

The distance is measured on the projection, not on the spheroid. [ADR 0003](decisions/0003-epsg-9473-for-storage-and-distance.md) records a scale error of 0.9 percent at Perth and 1.4 percent at the northern edge of WA (13.5 degrees S), computed on 2026-11-20 with pyproj, which is about 140 m at 10 km. That is below the 375 m VIIRS pixel size at nadir. A test compares a sample of `ST_DWithin` results with `geography` on the spheroid at a tolerance of 1.5 percent.

The radius includes geolocation error. A hotspot is the centre of a satellite pixel, 375 m across for VIIRS and 1 km for MODIS, so the point is not the fire's exact position.

The dwellings figure does not use `ST_DWithin`. It builds a circle of radius r around each passing hotspot with `ST_Buffer` and takes the union (see [Buildings and dwellings](#buildings-and-dwellings)). `ST_Buffer` approximates a circle with a polygon whose vertices lie on the circle, so the polygon sits slightly inside the ideal circle and shares are close to, not exactly, the ideal. The query is written without a segment-count argument. [ADR 0005](decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md) records that a dissolved-buffer count with the default segments missed buildings in the sliver at the circle edge that `ST_DWithin` counts, which is why the building count uses `ST_DWithin` pairs and not the buffer.

## Mesh blocks to postcodes

Each building gets its mesh block once, when it is loaded. `src/fire_exposure/load/buildings.py` sets `mb_code_2021` from the mesh block that contains the building's representative point (`ST_PointOnSurface`), and takes the lowest mesh block code when several touch the point. The value is written by the insert and never updated.

The ABS allocation then gives the Postal Area of the mesh block (`poa_code_2021` in `ref.mesh_block`), so the exposure query does no second spatial join. The query joins `ref.mesh_block` only after taking the distinct buildings (see [research note](research/2026-11-28-exposure-join-order.md)).

ABS Postal Areas approximate postcodes. They are built from mesh blocks and not from Australia Post's postcode boundaries, so a count for a Postal Area can differ from a count for the postcode with the same number. Postal Area boundaries are in `ref.postal_area`, and `ref.abs_edition` records the loaded edition.

A building with no mesh block (`mb_code_2021` NULL, or a code missing from `ref.mesh_block`) has no Postal Area. It is counted per radius under `unassigned_buildings_exposed` in `meta.run` counts and is never written to the mart. On the 2026-11-22 load of building version 1, 387 of 388,631 buildings (0.100 percent) had no mesh block ([ops log](ops-log.md#2026-11-22-first-full-wa-load-on-luminosity)). On the 2026-12-04 date loaded on 2026-12-08 the count of unassigned exposed buildings was 0 at all three radii ([ops log](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded)).

## Buildings and dwellings

### Buildings exposed

`buildings_exposed` counts distinct buildings. The query finds each (radius, building, hotspot) match with `ST_DWithin` in a materialized step called `nearby`, takes DISTINCT over (radius, building), and then counts the buildings per Postal Area. A building near many hotspots is counted once per radius. The pair form was chosen over a dissolved buffer for exactness and speed on dense dates ([ADR 0005](decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md), [research note](research/2026-11-28-exposure-join-order.md)). An earlier comparison on one date is in [research/2026-11-23-exposure-query-plans.md](research/2026-11-23-exposure-query-plans.md) and is marked superseded for the production decision.

`hotspots` is the number of distinct passing hotspots within r metres of at least one building counted in that row. A passing hotspot with no building within r metres is counted in no row. A hotspot with buildings in two Postal Areas counts once in each, so `hotspots` must not be summed across Postal Areas to get a hotspot total.

### Dwellings and the ratio

`abs_dwellings_exposed` is the sum over mesh blocks of the mesh block's dwellings multiplied by the share of the mesh block's area that lies inside the union of the day's hotspot buffers at radius r. The union keeps overlapping buffers from counting a block twice. The weighting assumes dwellings are spread evenly within a mesh block. A mesh block with a NULL geometry contributes nothing, and the sum for a Postal Area is taken in mesh block code order, so the float total does not depend on the query plan ([research note](research/2026-12-04-abs-exposed-sort-spill.md)).

`osm_buildings_per_dwelling` is `buildings_exposed` divided by `abs_dwellings_exposed`, and is NULL when the denominator is 0. It is a ratio. It is not a measure of how complete the OSM mapping is, because OSM buildings include sheds and commercial buildings and one building can hold several dwellings.

A row exists for a Postal Area and radius with at least one exposed building or some exposed dwellings. A dwelling-only row has `buildings_exposed` 0 and `hotspots` 0.

### Building versions

Each OSM extract is a building version (`ref.building_version`, `ref.building`), and old versions are kept. `compute_exposure` takes the newest loaded version by default, and the mart key includes `building_version_id`. A past date is therefore computed with the buildings of the version used at the time of the compute, which for old seasons are current buildings and not the buildings that stood then.

## Static heat-source mask

Some hotspots come from fixed heat sources such as gas flares, refineries and power stations. SP rows carry a `type` that could flag them, but NRT rows have no `type`, and the SP flag is not reliable on its own (see [Inputs](#inputs)). The pipeline therefore builds the mask from detection frequency, and applies it to NRT and SP rows alike.

The rule is in `src/fire_exposure/sql/transforms/static_heat_cells.sql` and is run by `src/fire_exposure/heat_mask.py`:

- A cell is a 1 km square of EPSG:9473, named `ix_iy` from the floor of its corner coordinates divided by the cell size.
- Every `core.hotspot` row counts: NRT and SP, every sensor, every SP type and every confidence. Rows reduce to distinct (cell, UTC date) pairs, so many detections on one day count once.
- A window starts on a detection day and covers that day and the next 364. It qualifies when it holds at least `min_days` distinct days spread over at least `min_months` distinct calendar months. Both tests use the same window.
- A cell is masked when any window qualifies.
- The SP type 2 flag does not trigger a mask by itself. Type 2 detections count toward the distinct days like any other row, and their count per cell over the whole history also goes into the `reason` text. A cell with only type 2 detections can therefore be masked, on frequency alone.

The values, from the `[heat_mask]` table of `src/fire_exposure/profiles.toml` and from the constants `CELL_SIZE_M` and `WINDOW_DAYS` in `src/fire_exposure/heat_mask.py`:

- `min_days` = 16
- `min_months` = 3
- `window_days` = 365
- `cell_size_m` = 1000

The thresholds are initial values from the design (section 6), to be tuned and not the result of a calibration. The comment in `src/fire_exposure/profiles.toml` says a change needs a reason stated in the walkthrough of the story that makes it.

The mask is rebuilt whole and never edited: one transaction takes its own advisory lock, deletes every row of `ref.static_heat_source`, inserts the masked cells and records the cell count and a sha256 of the table's content (cell id, geometry and reason, not the build time) in `meta.run` counts. A rebuild from the same history has the same checksum. The mask grows with the history, so it is rebuilt after a backfill and the affected dates are recomputed.

The filter applies when the mart is built. With `apply_static_mask = true`, a hotspot is dropped when it intersects a cell of `ref.static_heat_source`, whether it came from NRT or SP. The publisher's hotspot and buffer queries copy the same filter.

Observed state: on 2026-11-23 the mask was built twice from 359,324 hotspot rows with the same checksum, giving 60 cells at `min_days` 16 and `min_months` 3, and the mart was recomputed for 371 dates ([ops log](ops-log.md#2026-11-23-static-heat-source-mask-built-and-mart-recomputed)). Summed over Postal Area rows at 1000 m, buildings exposed fell from 210,572 to 111,582 across those dates.

## Reported and final figures

`mart.exposure_daily` has one row per date, filter profile, building version, Postal Area and radius. It carries no timestamp or run id, so a rerun on the same inputs is byte-identical.

`compute_exposure` in `src/fire_exposure/exposure.py` replaces the rows of one (date, profile, building version) in one transaction, under the same per-date advisory lock the hotspot loader takes, so a load and a compute for one date never interleave. Other profiles and versions are untouched. `mart.exposure_computed` records each key computed, including keys that wrote no rows.

`mart.exposure_current` gives one answer per date: profile `default` under the newest building version computed for that date, ordered by extract date and then version id. Because it reads `mart.exposure_computed`, a newer version that found nothing hides the older rows.

The history keeps every distinct result of a key:

- In the same transaction as the replace, the compute appends the key's rows to `mart.exposure_history`, with a row in `mart.exposure_history_version`, only when the content hash differs from the latest version for the key. `version_no` starts at 1.
- The hash is the sha256, as lower-case hex, of the text of the key's rows. Each row is the record text of (`poa_code_2021`, `radius_m`, `buildings_exposed`, `hotspots`, `abs_dwellings_exposed`, `osm_buildings_per_dwelling`), the rows are joined with `|` in order of `poa_code_2021` and then `radius_m`, and an empty set hashes the empty string (`src/fire_exposure/sql/migrations/1801_exposure_history.sql`).
- An empty result is a version with zero rows, so a recompute that finds nothing is recorded.
- The history tables refuse updates, deletes and truncation through triggers.

`mart.exposure_first_reported` and `mart.exposure_latest` show filter profile `default` only, with one building version per date (`src/fire_exposure/sql/migrations/7301_first_reported_latest_views.sql`, approved 2026-12-11; `1801_exposure_history.sql` first created them without these limits). First reported takes the building version of the date's header in `mart.exposure_history_version` with the earliest `computed_at` and shows its lowest version, the figure reported on the day. Latest takes the newest building version, ordered by extract date and then version id as `mart.exposure_current` orders them, and shows its highest version. When a new building version is loaded, a date recomputed under it starts again at version 1 under the new key. First reported keeps showing the building version first computed for the date, and latest moves to the new one.

Versions arise as follows:

- Version 1 is the first compute of a date, at the 02:17 UTC tick after the date (`daily_refresh`, cron `17 2 * * *`, in `src/fire_exposure/orchestration/definitions.py`).
- `DAILY_LOOKBACK` is 5 in the same file. Each tick requests the five previous UTC dates, so each date is recomputed on five ticks in a row. The next four ticks re-pull the date and add a version when its NRT rows changed.
- SP replaces NRT months later, which can add another version.
- A rebuilt mask adds a version to each date whose result it changes.
- A monthly OSM load (`osm_monthly`, the 3rd of the month) can add a building version, and the lookback then computes up to five recent dates under the new key, each starting at version 1 under that key. The new building version's rows show in `mart.exposure_latest` and `mart.exposure_current`, not in `mart.exposure_first_reported`.

A rerun on the same bytes gives the same hash and adds nothing. On 2026-11-23 the mask rebuild added a version to 368 of 371 dates and left 3 on version 1 ([ops log](ops-log.md#2026-11-23-static-heat-source-mask-built-and-mart-recomputed)).

The published files read `mart.exposure_current` (`src/fire_exposure/publish/sql/exposure_rows.sql`). `mart.exposure_first_reported` and `mart.exposure_latest` are database views and are not published as files, and neither are the history tables. The files named `data/history/YYYY-MM-DD.csv` hold the current rows for one date, not the version history.

## Lineage

Each published file is traced to its source. The files are listed in `LAYOUT_FILES` and `HISTORY_PATTERN` in `src/fire_exposure/publish/site.py`. `src/fire_exposure/publish/queries.py` reads everything in one read-only snapshot, so the files agree with each other. The SQL is in `src/fire_exposure/publish/sql/` and the renderers are in `src/fire_exposure/publish/render.py`.

| File | Built by | Reads | Source |
|---|---|---|---|
| `data/exposure_latest.csv` | `exposure_csv` in `src/fire_exposure/publish/render.py`, rows from `src/fire_exposure/publish/sql/exposure_rows.sql` | `mart.exposure_current`, the latest date only | `mart.exposure_daily`, computed from `core.hotspot` with `ref.static_heat_source`, `ref.building` and `ref.mesh_block` |
| `data/exposure_latest.geojson` | `exposure_geojson` in `src/fire_exposure/publish/render.py`, rows from `src/fire_exposure/publish/sql/poa_features.sql` | `mart.exposure_current` for the latest date, joined to `ref.postal_area` | The same mart rows, with Postal Area outlines from the ABS boundary file |
| `data/buffers_latest.geojson` | `buffers_geojson` in `src/fire_exposure/publish/render.py`, rows from `src/fire_exposure/publish/sql/buffers.sql` | `core.hotspot` for the latest date, filtered as in the compute, and `ref.static_heat_source`; no building data | FIRMS hotspots, via `core.hotspot_slice` and `core.hotspot` |
| `data/postal_areas.geojson` | `postal_areas_geojson` in `src/fire_exposure/publish/render.py`, rows from `src/fire_exposure/publish/sql/postal_areas.sql` | `ref.postal_area` | The ABS Postal Area boundary file (`ref.abs_edition` records its checksum) |
| `data/history/YYYY-MM-DD.csv` | `exposure_csv`, once per date in `mart.exposure_current` | `mart.exposure_current` | The same as `data/exposure_latest.csv`, for each date |

The mart rows come from `src/fire_exposure/sql/transforms/exposure_daily.sql` through `compute_exposure`:

- `mart.exposure_daily` is built from `core.hotspot` (filtered by profile and mask), `ref.building` (one `ref.building_version`), `ref.mesh_block` and `ref.static_heat_source`. `mart.exposure_current` selects from it with `mart.exposure_computed` and `ref.building_version`.
- `core.hotspot` and `core.hotspot_slice` are loaded from FIRMS CSV files by `src/fire_exposure/load/hotspots.py`.
- `ref.static_heat_source` is built from `core.hotspot` by `src/fire_exposure/heat_mask.py`.
- `ref.building` is loaded from the OSM extract by `src/fire_exposure/load/buildings.py`, with `mb_code_2021` taken from `ref.mesh_block`.
- `ref.mesh_block` and `ref.postal_area` are loaded from the ABS files by `src/fire_exposure/load/abs.py`.

`index.html` also embeds the day's passing hotspots (`src/fire_exposure/publish/sql/hotspots.sql`), and `status.json` and `status.html` read `meta.run` and `meta.verify_latest`. Those are not data files.

The raw side:

- FIRMS CSV bodies are landed under `raw/` after validation, with a leading byte order mark removed, and never overwritten. `meta.fetch_log` records each file with its sha256, and `core.hotspot_slice` records the sha256 of the body each slice was loaded from.
- ABS files (two boundary files and two workbooks) are landed the same way. `ref.abs_edition` records the four checksums used by the load.
- The OSM extract and the filtered file derived from it are landed and recorded in `meta.fetch_log`, and `ref.building_version` records the checksums of both.

## Known limits

- **Distance CRS.** Distances are measured in EPSG:9473, not on the spheroid. The scale error is 0.9 percent at Perth and 1.4 percent at the northern edge of WA, about 140 m at 10 km ([ADR 0003](decisions/0003-epsg-9473-for-storage-and-distance.md)).
- **Sensor mix over time.** VIIRS_SNPP is requested until 2026-11-02 inclusive (`src/fire_exposure/areas.toml`), and the other sensors continue. Counts for the 2020-21 season and for current days are not made by the same sensors, so they are not like for like. NRT days and SP days are also different products, and a day can change from one to the other (see [Reported and final figures](#reported-and-final-figures)).
- **Geolocation error.** The radius includes it. A hotspot is a pixel centre, 375 m (VIIRS) or 1 km (MODIS) across.
- **Circle edge.** The building count uses exact distance, while the dwellings figure uses buffer polygons, so the two use slightly different circles. The published buffer outlines are also simplified to a tolerance of 100 m (`BUFFER_SIMPLIFY_M` in `src/fire_exposure/publish/queries.py`) and are for display only. Postal Area outlines are simplified the same way (`POA_SIMPLIFY_M`).
- **Even-spread dwellings.** `abs_dwellings_exposed` assumes dwellings are spread evenly within a mesh block. A large rural mesh block with dwellings in one corner gives a share that has no link to where they stand.
- **Postal Areas versus postcodes.** A count for a Postal Area can differ from a count for the postcode with the same number.
- **Postal Areas without a boundary.** `ref.mesh_block.poa_code_2021` can be a non-spatial code such as 9797 that has no row in `ref.postal_area` (comment in `src/fire_exposure/sql/migrations/1301_abs_reference.sql`; `src/fire_exposure/load/abs.py` reports such codes as skipped). On 2026-11-22 the load skipped 9494 and 9797, 385 of 387 selected postal areas ([ops log](ops-log.md#2026-11-22-first-full-wa-load-on-luminosity)). A row for such a code reaches the mart and the CSV files. In `data/exposure_latest.geojson` it is a feature with a null geometry, because `src/fire_exposure/publish/sql/poa_features.sql` joins `ref.postal_area` with a left join, and `data/postal_areas.geojson` holds only the codes that have an outline. `tests/test_poa_nonspatial.py` seeds a mesh block whose `poa_code_2021` is 9797 and which has no `ref.postal_area` row, runs the compute and publish steps, and confirms this: the code gets rows in `mart.exposure_daily` and `mart.exposure_current` at each radius, the same rows appear in `data/exposure_latest.csv` and the dated history file, the feature in `data/exposure_latest.geojson` has a null geometry, and `data/postal_areas.geojson` does not list it. The test uses seeded data, so the repository still records no real mart row carrying 9494 or 9797.
- **Uneven OSM coverage.** Coverage in rural WA is uneven. Building counts there are lower bounds, and an unmapped building is not counted.
- **The ratio is not completeness.** `osm_buildings_per_dwelling` compares buildings with dwellings. Outbuildings and sheds count as buildings and one building can hold several dwellings.
- **Unassigned buildings.** Buildings with no mesh block are counted in `meta.run` counts and not in the mart, so the mart can sum to slightly fewer buildings than the query matched.
- **Past seasons use current buildings.** The 2020-21 figures use the OSM extract of the building version computed for them, not the buildings that stood then.
- **Mask thresholds.** `min_days` 16 and `min_months` 3 are initial values. The cell `-1490_-3684` stayed unmasked at 15 days, one below the threshold ([ops log](ops-log.md#2026-11-23-static-heat-source-mask-built-and-mart-recomputed)). Any 1 km cell with detections on 16 distinct days across 3 calendar months within 365 days is masked, whatever the source of the detections.
- **Same-id hotspots.** Two detections with one id are collapsed to one row. Exposure filters on confidence class and position, not on FRP or brightness, and position is part of the id, so either row gives the same exposure ([ADR 0006](decisions/0006-same-id-hotspot-conflict-rule.md)).
- **Hotspots are not fire warnings.** They include stubble, prescribed and industrial burns, and cloud or smoke can hide a fire. Data are loaded once a day, so the newest figure is about a day old.
