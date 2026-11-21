---
id: st-8d7b
title: Compute buildings exposed per postcode and radius
type: feature
epic: st-bbd0
priority: P1
complexity: hard
depends_on: [st-c3de, st-5337, st-f743]
touches: [docs/walkthroughs/16-exposure.md, pyproject.toml, src/fire_exposure/cli/exposure.py, src/fire_exposure/exposure.py, src/fire_exposure/profiles.toml, src/fire_exposure/runlog.py, src/fire_exposure/sql/migrations/1601_exposure_mart.sql, src/fire_exposure/sql/transforms/exposure_daily.sql, tests/exposure_helpers.py, tests/test_cli_exposure.py, tests/test_exposure.py, tests/test_exposure_config.py, tests/test_exposure_oracle.py, tests/test_exposure_schema.py, tests/test_runlog.py, uv.lock]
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

# st-8d7b (S16): compute buildings exposed per postcode and radius

Worktree: `.worktrees/st-8d7b` (branch `story/st-8d7b`, at 275a459, with S11 merged).

## Prerequisites checked against the code

- `meta.run` exists (`sql/migrations/1101_run.sql`, `counts jsonb NOT NULL DEFAULT '{}'`). `src/fire_exposure/runlog.py` has `Run`, `start`, `step`, `finish` and `fail`. `finish` overwrites `counts` with `run.counts`. The module has no merge function yet.
- `core.hotspot` (1001, 3801) has `utc_date`, `instrument` (`VIIRS`/`MODIS`), raw `confidence` (`l`/`n`/`h` for VIIRS, a number for MODIS), `confidence_pct`, nullable `type` (set on SP rows only) and `geom geometry(Point, 9473)` with a GiST index. Product (NRT/SP) lives only on `core.hotspot_slice`, keyed by (sensor, utc_date).
- `date_lock_key(utc_date)` is in `src/fire_exposure/load/hotspots.py` and returns `(0x46455850, ordinal)`.
- `ref.building` (1501) is list-partitioned by `version_id`, with a nullable `mb_code_2021`. Partitions are named `ref.building_v<id>` and each has its own GiST index. `ref.building_version.row_count` is set only after a load finishes. `ref.building_current` orders by `extract_date DESC, version_id DESC`.
- `ref.mesh_block.poa_code_2021` is NOT NULL and has no FK. Mesh block `geom` is nullable.
- Migrations present: 0001, 0801, 1001, 1101, 1301, 1401, 1501, 3801. `1601` is free.
- The CLI discovers `src/fire_exposure/cli/<module>.py` modules that expose `register(app)`.
- The accu-tracker STRtree code is at `src/accu_tracker/offsets.py` lines 700-702, commit e4ab580 (HEAD).
- `uv.lock` has no shapely, pyproj or numpy. mypy runs on `src` only.

## Design decisions made at planning time

1. Mart column names follow S31 (st-df13): `utc_date`, `poa_code_2021`, `radius_m`, `building_version_id`, `filter_profile`, `buildings_exposed`, `hotspots`. PK order is (utc_date, filter_profile, building_version_id, poa_code_2021, radius_m), which suits the per-key delete.
2. A small marker table `mart.exposure_computed (utc_date, filter_profile, building_version_id)` records every computation, including one that wrote no rows. `mart.exposure_daily` has a composite FK to it. `mart.exposure_current` chooses the newest computed version per date from this table, ordered by `extract_date DESC, version_id DESC` as in `ref.building_current`. Without the marker, a newer building version that finds no exposed building would let the older version's rows show through as "current". The table has no timestamps, so reruns stay byte-identical.
3. `runlog.merge_counts(conn, run_id, counts)` (new) runs `counts = counts || $1` inside the caller's transaction and raises `LookupError` for an unknown run. `compute_exposure` calls it inside the mart transaction. After commit it updates `run.counts`, so a later `runlog.finish` keeps the key. `compute_exposure` therefore takes the `runlog.Run`, which carries the run_id from the implementation note.
4. The transform is one SELECT statement in `sql/transforms/exposure_daily.sql`, because psycopg server-side binding cannot run several statements with parameters. It returns (poa_code_2021 or NULL, radius_m, buildings_exposed, hotspots). Python deletes and inserts the mart rows. The NULL-poa rows become `unassigned_buildings_exposed`. A building is unassigned if its `mb_code_2021` is NULL or is missing from `ref.mesh_block`. The `passing` and `version_building` CTEs are `NOT MATERIALIZED`, so the EXISTS probe can use the GiST indexes. The SQL file must contain no `%` outside `%(name)s` placeholders.
5. VIIRS passes on `lower(btrim(confidence))` in the profile's categories. MODIS passes on `confidence_pct >=` the profile minimum. Any other instrument fails. The SP filter is `type IS NULL OR type <> ALL(excluded)`. The mask is `NOT EXISTS (... ST_Intersects(cell, hotspot))` and applies to NRT and SP alike.
6. `profiles.toml` holds a top-level `radii_m` and a `[profiles.<name>]` table per profile, with exactly four keys. The loader ignores other top-level tables, because S28 adds its mask thresholds to this file.
7. The CLI is `fire-exposure exposure --date YYYY-MM-DD [--profile default] [--dsn]`. It runs on the newest loaded building version and records a `manual` run, with step `exposure`.

## Touches drift (update the board's `touches`)

Add `src/fire_exposure/runlog.py`, `tests/test_runlog.py`, `tests/exposure_helpers.py`, `tests/test_exposure_config.py`, `tests/test_exposure_schema.py` and `tests/test_cli_exposure.py`. No other open story touches these files.

## Steps

1. **runlog.merge_counts** (`src/fire_exposure/runlog.py`, `tests/test_runlog.py`). The tests show four things: top-level keys merge and replace; a caller-transaction rollback undoes the merge; an unknown run raises `LookupError`; `finish` keeps the merged keys once `run.counts` holds them.
2. **Migration and profile config** (`src/fire_exposure/sql/migrations/1601_exposure_mart.sql`, `src/fire_exposure/profiles.toml`, the config part of `src/fire_exposure/exposure.py`, `tests/test_exposure_schema.py`, `tests/test_exposure_config.py`).
   - The schema tests check `ref.static_heat_source` (SRID 9473, type Polygon, a GiST index, empty). They check the exposure_daily PK on the five key columns, the CHECK on both counts, the column list (no timestamp or run id), the FK to exposure_computed, and the exposure_current semantics with direct inserts (AC3).
   - The config tests check the packaged values literally and reject malformed profiles.
3. **Transform and compute** (`src/fire_exposure/sql/transforms/exposure_daily.sql`, `compute_exposure` in `src/fire_exposure/exposure.py`, `tests/exposure_helpers.py`, `tests/test_exposure.py`). The tests cover:
   - the hand fixture with literal rows (AC1)
   - the NULL mesh block counted only in `meta.run.counts` (AC2)
   - exposure_current through compute (AC3)
   - distinct building counting (AC4)
   - polygon edge versus centroid (AC5)
   - each profile exclusion and inclusion, including SP type 2 (AC6, AC7)
   - the checksum on rerun and stale-row removal (AC8)
   - other-date isolation
   - version selection
   - profile key isolation
   - a newer empty version hiding older rows
   - the date advisory lock
   - rollback on failure
   - connection guards
   - wheel contents
   - the percent-sign guard on the SQL file
4. **CLI** (`src/fire_exposure/cli/exposure.py`, `tests/test_cli_exposure.py`). The tests cover the success output, a `manual` run recorded as succeeded with the unassigned counts, exit 1 with a failed run at step `exposure` when no building version is loaded, and exit 2 for a bad date, an unknown profile or a missing DSN.
5. **Oracle and CRS cross-checks** (`pyproject.toml` and `uv.lock` dev group shapely and pyproj, `tests/test_exposure_oracle.py`). On 300 random buildings and 30 random hotspots, the counts and the unassigned counts must equal the shapely STRtree oracle exactly (AC9). On 1000 random point pairs, `ST_DWithin` in 9473 must agree with geography outside the 1.5% band, and the planar/geodesic ratio must stay within 1.5% (AC10).
6. **Walkthrough and close-out** (`docs/walkthroughs/16-exposure.md` with What changed, Why, How to check, Likely questions; AC11). This step runs the full gates and `scripts/scan-identity` and records the real outputs.

## Hand fixture (EPSG:9473 metres, origin X0 = -1500000, Y0 = -3600000, about 115.92 E 32.16 S)

- Mesh blocks: 50000000001 is in POA 6001, 50000000002 in POA 6002, 50000000003 in POA 6003.
- Hotspots (VIIRS NRT, confidence n):
  - H1 at (0, 0)
  - H2 at (20000, 0)
  - H3 at (0, 30000)
- Buildings:
  - B1: point (500, 0), POA 6001
  - B2: 10 m square centred (3000, 0), POA 6001
  - B3: point (12000, 0), POA 6001
  - B4: point (20000, 700), POA 6002
  - B5: point (20000, 50000), POA 6002 (never exposed)
  - B6: point (0, 26000), POA 6003

Expected rows (poa, r, buildings, hotspots):

- (6001,1000,1,1)
- (6001,5000,2,1)
- (6001,10000,3,2)
- (6002,1000,1,1)
- (6002,5000,1,1)
- (6002,10000,1,1)
- (6003,5000,1,1)
- (6003,10000,1,1)

After deleting H2:

- (6001,1000,1,1)
- (6001,5000,2,1)
- (6001,10000,2,1)
- (6003,5000,1,1)
- (6003,10000,1,1)

## Gates

`scripts/db-up`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (prints nothing).

## Implementation Notes

- 2026-11-21T06:11:37.971Z: Answer 2026-11-21: Jarrod chose option (a). st-8d7b now depends on st-f743 (S11, merged), which ships meta.run (migration 1101_run.sql) and src/fire_exposure/runlog.py. exposure.py takes a run_id and merges {"unassigned_buildings_exposed": {"1000": n, "5000": n, "10000": n}} into that run's meta.run.counts through the runlog API, inside the mart transaction. The exposure CLI starts and finishes a manual run (runlog.start, step, finish, fail). S18 (st-c9f1) reaches S11 through S16, so it gets run_id the same way.

## Questions

- 2026-11-21T05:16:41.410Z: Story st-8d7b (S16) needs `meta.run`, and that table does not exist yet. The description says unassigned buildings are "counted per radius in `meta.run.counts.unassigned_buildings_exposed`", and acceptance criterion 2 asserts "the run's `counts.unassigned_buildings_exposed` for r is 1". In the st-8d7b worktree, no migration creates `meta.run`: the migrations present are 0001, 0801, 1001, 1301, 1401, 1501 and 3801. There is also no `src/fire_exposure/runlog.py`. Both are delivered by S11 (st-f743, "Add fetch and load CLI commands with run records"; touches `sql/migrations/11*` and `runlog.py`). S11 is still `todo` and is not in st-8d7b's `depends_on: [st-c3de, st-5337]`. S11 is ready now, since st-c36a, st-7f84 and st-c3de are all done. Which option should S16 follow? (a) Add st-f743 to st-8d7b's depends_on and park S16 until S11 merges. Then `exposure.py` takes a `run_id` and merges `{"unassigned_buildings_exposed": {"1000": n, "5000": n, "10000": n}}` into that run's `meta.run.counts` through S11's runlog API, inside the mart transaction, and the `exposure` CLI starts and finishes a `manual` run. This also closes the same gap in S18 (st-c9f1), which needs `run_id` for `mart.exposure_history` but reaches S11 only through S17 and S16. (b) Keep S16 independent of S11. `exposure.py` returns the per-radius unassigned counts in its result object and the CLI prints them, and criterion 2 is reworded to assert the returned `counts["unassigned_buildings_exposed"][r] == 1`. Writing the counts into `meta.run.counts` then moves to S11 or S21 (st-b2da), and that story's text needs a line added. (c) S16 creates a minimal `meta.run` in its own 1601 migration. This is not recommended because it takes over S11's migration and runlog scope and collides with S11's planned columns. Everything else in the story checks out against the code. `core.hotspot` has `confidence`, `confidence_pct`, `instrument` and a nullable `type`. `date_lock_key()` is in `load/hotspots.py`. `ref.building` is list-partitioned by version_id, with nullable `mb_code_2021`. `ref.mesh_block.poa_code_2021` exists. The accu-tracker STRtree code is at `offsets.py` lines 700-702 (a535a7d). The planner can write the full plan as soon as one option is chosen.
