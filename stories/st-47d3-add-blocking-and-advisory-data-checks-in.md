---
id: st-47d3
title: Add blocking and advisory data checks in SQL
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-c9f1]
touches: [docs/walkthroughs/19-checks.md, src/fire_exposure/checks.py, src/fire_exposure/checks.toml, src/fire_exposure/cli/check.py, src/fire_exposure/sql/checks/buildings_exposed_above_poa_buildings.sql, src/fire_exposure/sql/checks/exposure_change_vs_previous_date.sql, src/fire_exposure/sql/checks/hotspot_count_above_p99.sql, src/fire_exposure/sql/checks/low_buildings_per_dwelling.sql, src/fire_exposure/sql/checks/nrt_slice_after_sp_fetch.sql, src/fire_exposure/sql/checks/srid_not_9473.sql, tests/test_checks.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 7 (Data checks). Each check is a SQL file in `src/fire_exposure/sql/checks/` that returns violating rows; `checks.toml` declares its severity and thresholds.

- Blocking: a geometry column with an SRID other than 9473; `buildings_exposed` above the Postal Area's building count for that version. Duplicate mart keys and negative counts cannot be stored (S16 and S17 constraints), so they are covered by schema assertions, not seeded rows.
- Advisory: a `core.hotspot_slice` with product NRT for a sensor-day that has an SP fetch in `meta.fetch_log` (S36's `nrt_overdue` covers the same gap from the other side).
- Advisory: a date's hotspot count above the 99th percentile of that sensor's history; a Postal Area whose `buildings_exposed` in `mart.exposure_current` changed by more than 10 times and by more than 500 against the previous date (pattern: accu-tracker `warn_*` dbt tests); `osm_buildings_per_dwelling` below 0.3 (initial value; S28 resets it from WA history).
- `fire-exposure check --date` prints a table and exits 0 when clean, 3 on any blocking failure, 4 when only advisories fail. The blocking and advisory split follows swan-wetland-change ADRs 0008 and 0012, but the exit code 4 does not: there 4 means nothing was scored and advisories never change the exit code. This project uses 4 for advisory-only on purpose, so the S22 sensor and the S30 job can tell the cases apart; record that in the walkthrough. S22 wraps these as Dagster asset checks.

## Acceptance Criteria

- [ ] For each blocking check, a db test seeds one violation and asserts the check returns it, and asserts it returns nothing on clean data.
- [ ] A schema test asserts the `mart.exposure_daily` primary key on the five key columns and a `CHECK` constraint on each count column (db test).
- [ ] The same for each advisory check.
- [ ] `fire-exposure check` exits 0 on clean data, 3 with a blocking violation and 4 with only an advisory violation (db test).
- [ ] `docs/walkthroughs/19-checks.md` exists with the four walkthrough headings.

## Implementation Plan

# st-47d3 plan: blocking and advisory data checks in SQL

Verified in the worktree (.worktrees/st-47d3, HEAD a065aa3). S16, S17 and S18 are merged, so these exist: `mart.exposure_daily` (PK on utc_date, filter_profile, building_version_id, poa_code_2021, radius_m; CHECKs on buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling), `mart.exposure_current`, `ref.building` partitioned by version_id, `ref.mesh_block` (mb_code_2021 to poa_code_2021), `core.hotspot_slice`, `core.hotspot`, `meta.fetch_log`. No migration is needed. The story's "touches" list has no migrations, and every check reads existing tables and views.

Facts the SQL depends on:
- `meta.fetch_log` rows for FIRMS have `dataset = 'firms_<source lower>'`, for example `firms_viirs_noaa20_sp`. `path` is `raw/<dataset>/<as_of>/<SENSOR>_SP_<YYYY-MM-DD>.csv`. `cli/hotspots.py::_find_landed` matches on the dataset plus the path suffix `/<sensor>_SP_<date>.csv`; reuse that rule. Verify `landing.record_fetch` stores `relative_path` in `path` before relying on it.
- `tests/exposure_helpers.py` has `migrated`, `seed_hand_fixture` (3 POAs: 6001 with 3 buildings, 6002 with 2, 6003 with 1), `add_hotspot`, `add_building_version`, `start_run`, and `DAY` (2026-01-15). `compute_exposure(conn, eh.start_run(conn), eh.DAY)` fills the mart.
- Every CLI command is its own module with `register(app)`, and `cli/__init__.py` discovers them, so `cli/check.py` needs no registration edit.
- Psycopg parses the whole SQL text, so a `%` may appear only inside a `%(name)s` placeholder. Comments follow the same rule. Existing `sql/transforms/exposure_daily.sql` says so.

## Design
- `src/fire_exposure/checks.toml` declares one table per check: `[checks.<name>]` with `severity` ("blocking" or "advisory"), `description`, and an optional `[checks.<name>.params]` table of numeric thresholds.
- `src/fire_exposure/sql/checks/<name>.sql` holds one file per check and returns the violating rows. The file stem must equal the toml key. Named parameters are `%(utc_date)s` plus that check's own params.
- `src/fire_exposure/checks.py` provides `load_checks`, `run_check`, `run_checks`, `exit_code` and the result dataclasses. It validates the toml and SQL files against each other.
- `src/fire_exposure/cli/check.py` provides `fire-exposure check --date YYYY-MM-DD [--dsn]`. It prints a table and exits 0 when clean, 3 on any blocking failure, 4 when only advisories fail, 2 on a usage error and 1 on a database error. It records no `meta.run` row; the checks are read-only.

Checks:
1. `srid_not_9473` (blocking). Reads `geometry_columns` for schemas meta, core, ref and mart where `srid <> 9473`. It is date independent.
2. `buildings_exposed_above_poa_buildings` (blocking). Joins the date's `mart.exposure_daily` rows to a per-(version_id, poa) building count from `ref.building` joined to `ref.mesh_block`. It returns rows where `buildings_exposed > coalesce(count, 0)`.
3. `nrt_slice_after_sp_fetch` (advisory). Finds `core.hotspot_slice` rows with `product = 'NRT'` and `utc_date` equal to the date that have an SP fetch for the same sensor-day in `meta.fetch_log`.
4. `hotspot_count_above_p99` (advisory). Per sensor, counts hotspots on the date and compares them to `percentile_cont(percentile)` of the sensor's daily counts on strictly earlier dates. Daily counts come from `core.hotspot_slice` LEFT JOIN `core.hotspot`, so zero days count. It judges only when the history has at least `min_history_days` days. Params: `percentile = 0.99`, `min_history_days = 30`.
5. `exposure_change_vs_previous_date` (advisory). For each (poa, radius_m) in `mart.exposure_current`, compares the date with `utc_date - 1`, only when both dates have a `filter_profile = 'default'` row in `mart.exposure_computed` (a date that was never computed has no figure to compare against, so a missed day does not flag every large Postal Area; orchestrator amendment); a Postal Area missing from either side of two computed dates counts as 0. It flags a change in either direction when the larger value is more than `min_ratio` times the smaller and the absolute change is more than `min_abs_change`. Params: `min_ratio = 10`, `min_abs_change = 500`. Provenance comment: `-- Adapted from accu-tracker/dbt/tests/warn_mass_change_on_one_column.sql at 00f1396`.
6. `low_buildings_per_dwelling` (advisory). Returns `mart.exposure_current` rows for the date with `osm_buildings_per_dwelling < min_ratio`; NULL is skipped. Param: `min_ratio = 0.3` (initial value; S28 resets it).

Duplicate mart keys and negative counts are covered by a schema test, not seeded rows.

## Steps
1. Batch 1 (core). Write `checks.toml`, the six SQL files, `checks.py` and `tests/test_checks.py` (loader unit tests, schema tests, per-check db tests), test first.
2. Batch 2 (CLI). Write `cli/check.py` and the CLI exit-code db tests, appended to `tests/test_checks.py`, test first.
3. Batch 3 (docs and gates). Write `docs/walkthroughs/19-checks.md` and a heading test, then run the full gates.

## What each test proves
- `test_load_checks_*` (no db): the shipped toml loads to the six named checks with the right severities. A missing SQL file, an unknown severity, an unknown toml key, a SQL placeholder with no param, a stray `%` and an orphan SQL file each raise `ChecksConfigError`.
- `test_exposure_daily_primary_key_and_count_checks` (db): the PK columns on `mart.exposure_daily` are exactly the five key columns, `buildings_exposed` and `hotspots` each have a CHECK, a duplicate key insert raises `UniqueViolation`, and a negative count raises `CheckViolation`. This covers the "cannot be stored" claims.
- One test per check pair (db): `*_returns_seeded_violation` seeds one violation and asserts that exact row, and `*_clean_data_returns_nothing` asserts no rows on clean data. This holds for all six checks, which satisfies blocking AC1 and advisory AC3. The p99 check also has a test that fewer than `min_history_days` of history returns nothing.
- `test_check_command_*` (db): exit 0 on clean data, 3 with a blocking violation, 3 when blocking and advisory both fail, 4 with only an advisory violation, 2 for a bad date or missing DSN. The output table names each check.
- `test_walkthrough_has_required_headings_in_order`: the walkthrough has the four H2 headings once each, in order, and no em dash.

## Implementation Notes

- 2026-11-21T09:31:40.204Z: Plan amended by the orchestrator: exposure_change_vs_previous_date compares a date with the previous date only when both are in mart.exposure_computed (default profile). Without this, a missed day would flag every Postal Area with more than 500 buildings exposed, because a missing side counts as 0.

## Questions
