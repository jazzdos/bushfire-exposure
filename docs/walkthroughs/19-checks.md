# 19 Checks

## What changed

- `src/fire_exposure/checks.toml` (new) declares the six checks. Each `[checks.<name>]` has `severity` (`blocking` or `advisory`) and a one-sentence `description`, and some have a `[checks.<name>.params]` table of numeric thresholds.
- `src/fire_exposure/checks.py` (new) loads, validates and runs the checks.
  - `load_checks()` reads `checks.toml` and the SQL files, and returns `Check` objects in toml order. It raises `ChecksConfigError` for a missing or unknown key, a bad severity, an empty description, a param that is not an int or float, a missing SQL file, a SQL file with no toml entry, a placeholder that is not `utc_date` or a declared param, and a stray percent sign.
  - `run_check(conn, check, utc_date)` runs one query with `%(utc_date)s` and the check's params, and returns a `CheckResult` with the column names and the violating rows. It rejects a `datetime`.
  - `run_checks(conn, utc_date, checks=None)` runs all declared checks.
  - `exit_code(results)` returns 0 when nothing failed, 3 when a blocking check returned rows, and 4 when only advisory checks did.
- `src/fire_exposure/sql/checks/` (new) holds one SQL file per check. Each returns the violating rows, so no rows means pass. There is no migration: the checks read existing tables and views.
  - `srid_not_9473.sql` (blocking, no params) returns one row per geometry column in the `meta`, `core`, `ref` and `mart` schemas whose SRID is not 9473: `table_schema`, `table_name`, `column_name`, `srid`. It does not depend on the date.
  - `buildings_exposed_above_poa_buildings.sql` (blocking, no params) returns the `mart.exposure_daily` rows for the date, in every filter profile, whose `buildings_exposed` is greater than the number of `ref.building` rows of the same version in that Postal Area. It counts buildings per Postal Area and version through `ref.mesh_block`, and a Postal Area with no buildings counts as 0. Columns: the mart key, `buildings_exposed` and `poa_buildings`.
  - `nrt_slice_after_sp_fetch.sql` (advisory, no params) returns one row per sensor whose `core.hotspot_slice` row for the date is still `NRT` although `meta.fetch_log` has an SP fetch for that sensor and date. It uses the newest matching fetch. Columns: `sensor`, `utc_date`, `slice_sha256`, `sp_as_of`.
  - `hotspot_count_above_p99.sql` (advisory, params `percentile` 0.99 and `min_history_days` 30) returns each sensor whose hotspot count for the date is above the percentile of its daily counts on strictly earlier dates. Columns: `sensor`, `utc_date`, `hotspots`, `history_percentile`, `history_days`.
  - `exposure_change_vs_previous_date.sql` (advisory, params `min_ratio` 10 and `min_abs_change` 500) returns the Postal Area and radius pairs in `mart.exposure_current` where the date and the previous date differ by more than `min_ratio` times and by more than `min_abs_change` buildings, in either direction. Columns: `poa_code_2021`, `radius_m`, `previous_buildings_exposed`, `buildings_exposed`.
  - `low_buildings_per_dwelling.sql` (advisory, param `min_ratio` 0.3) returns the date's `mart.exposure_current` rows whose `osm_buildings_per_dwelling` is below the minimum. A NULL ratio is skipped. Columns: the key, `buildings_exposed`, `abs_dwellings_exposed` and `osm_buildings_per_dwelling`.
- `src/fire_exposure/cli/check.py` (new) adds `fire-exposure check --date YYYY-MM-DD`, with `--dsn` or the `FIRE_EXPOSURE_DSN` env var. It prints a table of check, severity, status and violation count, then up to 10 violating rows per failed check, then a one-line summary. Exit codes: 0 clean, 3 blocking failure, 4 advisory failures only, 1 on a database or config error, 2 on a usage error (bad date or no DSN). It never prints the DSN.
- `tests/test_checks.py` (new, 61 tests). Most are database tests.
  - Config: `test_load_checks_reads_the_six_shipped_checks`, `test_load_checks_accepts_a_minimal_config`, `test_load_checks_rejects_a_malformed_config` (16 cases), `test_load_checks_allows_declared_params_and_utc_date`, `test_run_check_rejects_a_datetime`, `test_check_result_failed_follows_its_rows`.
  - Exit codes: `test_exit_code_is_zero_when_nothing_failed`, `test_exit_code_is_four_when_only_advisory_checks_failed`, `test_exit_code_is_three_when_a_blocking_check_failed`, `test_exit_code_prefers_blocking_over_advisory`.
  - Schema assertions: `test_exposure_daily_primary_key_columns`, `test_exposure_daily_counts_have_check_constraints`, `test_exposure_daily_rejects_duplicates_and_negative_counts`.
  - SRID: `test_srid_check_flags_a_table_in_another_srid`, `test_srid_check_passes_on_a_migrated_database`.
  - Buildings above Postal Area buildings: `test_poa_buildings_check_flags_an_impossible_count`, `test_poa_buildings_check_passes_on_computed_data`.
  - NRT after SP: `test_nrt_slice_check_flags_a_slice_still_nrt_after_the_sp_fetch`, `test_nrt_slice_check_gives_one_row_for_repeated_sp_fetches`, `test_nrt_slice_check_passes_with_only_an_nrt_fetch`, `test_nrt_slice_check_passes_when_the_sp_fetch_is_another_date`.
  - Hotspot count: `test_p99_check_flags_a_spike_after_enough_history`, `test_p99_check_passes_when_the_day_is_within_history`, `test_p99_check_skips_a_sensor_with_short_history`, `test_p99_check_counts_zero_detection_days_in_the_history`.
  - Change against the previous date: `test_change_check_flags_a_large_rise`, `test_change_check_flags_a_large_drop`, `test_change_check_ignores_a_ratio_under_the_threshold`, `test_change_check_ignores_a_small_absolute_change`, `test_change_check_counts_a_key_missing_on_one_side_as_zero`, `test_change_check_counts_a_computed_empty_date_as_zero`, `test_change_check_returns_nothing_when_the_previous_date_is_not_computed`, `test_change_check_returns_nothing_when_the_current_date_is_not_computed`.
  - Buildings per dwelling: `test_low_ratio_check_flags_only_low_non_null_ratios`, `test_low_ratio_check_passes_on_healthy_ratios`.
  - Run all: `test_run_checks_runs_every_check_and_leaves_the_data_alone`.
  - CLI: `test_help_lists_check`, `test_check_missing_dsn_exits_2`, `test_check_bad_date_exits_2`, `test_check_clean_data_exits_0`, `test_check_blocking_violation_exits_3`, `test_check_blocking_wins_over_advisory`, `test_check_advisory_only_exits_4`, `test_check_reads_dsn_from_env`, `test_check_prints_no_dsn`.
  - `test_walkthrough_has_required_headings_in_order`: this note has the four headings in order and no em dash.

## Why

- Blocking versus advisory follows swan-wetland-change ADRs 0008 and 0012. A blocking check means the figures are wrong, so a run must stop. An advisory check means the figures may be right but deserve a look.
- The exit codes differ from swan-wetland-change on purpose. There, 4 means nothing was scored and advisories never change the exit code. Here 0 is clean, 3 is a blocking failure and 4 is advisory failures only. This is recorded explicitly so nobody aligns the two later. The code lets a person or script running `fire-exposure check` tell advisory-only runs from clean ones, and a code that stays 0 for advisories would hide that. Dagster does not read the exit code and evaluates the checks through the asset checks in `orchestration/asset_checks.py`.
- Duplicate mart keys and negative counts are schema assertions, not seeded rows. The primary key on `mart.exposure_daily` (S16) and the `CHECK` constraints on its counts (S17) make those rows unstorable, so a check query could never find one. The tests assert that the constraints exist and that an insert is refused. The design doc lists them as enforced by the schema rather than checked.
- SQL files plus toml thresholds. S22 can wrap each SQL file as a Dagster asset check, since each one already returns the violating rows. S28 can reset the 0.3 buildings-per-dwelling ratio from WA history by editing `checks.toml`, without touching SQL. Params are numeric only and every placeholder is validated against them at load time.
- The change check compares the date with `utc_date` minus one, and only when both dates have a default-profile row in `mart.exposure_computed`. If a day was missed, the previous date has no figures, and every Postal Area with more than `min_abs_change` buildings exposed would look like a jump from 0. When either date is not computed the check returns nothing. When both are computed, a Postal Area missing on one side counts as 0, because a computed date with no row for that key means no exposure. The pattern is the accu-tracker `warn_*` tests (`warn_mass_change_on_one_column`).
- The hotspot count history uses strictly earlier dates, so the day being judged does not shift its own threshold. It starts from `core.hotspot_slice`, so a day with no detections counts as 0 and does not vanish from the history, which would raise the percentile. It needs `min_history_days`, because a percentile over a few days flags ordinary days.
- Check 2 counts buildings per Postal Area from `ref.building` through `ref.mesh_block`, per building version, and only for versions that appear in the date's mart rows.
- The checks are read-only, and the command writes no `meta.run` row.

## How to check

Colima must be running. `scripts/db-up` is safe to repeat.

```
scripts/db-up
```

Expected: no output, exit 0.

```
uv run pytest -q tests/test_checks.py
```

Expected summary line:

```
61 passed
```

The earlier test files are unchanged and still pass.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: the full suite passes and the lint, format and type checks report no problems.

```
scripts/scan-identity
```

Expected: no output, exit 0.

To run the checks against a database, pass a DSN of the form `postgresql://USER@HOST:PORT/DB`, or set `FIRE_EXPOSURE_DSN`.

```
uv run fire-exposure check --date 2026-01-15 --dsn postgresql://USER@HOST:PORT/DB
echo $?
```

Expected: a six-row table, then the line `check 2026-01-15: 0 blocking and 0 advisory failed` on clean data. The exit code means:

- 0: every check passed.
- 3: a blocking check returned rows. The violating rows are listed.
- 4: no blocking check failed, but an advisory check did.
- 1: a database or config error. 2: a bad `--date` or no DSN.

## Likely questions

- Why exit 4? So a person or script can tell advisory-only runs from clean ones without parsing output. Dagster does not use exit codes; it uses the asset checks in `orchestration/asset_checks.py`. swan-wetland-change uses 4 for nothing scored and leaves advisories at 0. The difference is deliberate and is stated in the module docstring of `checks.py` and `cli/check.py`.
- How is a new check added? Add a `[checks.<name>]` entry to `checks.toml` with a severity and description, and a same-named `<name>.sql` file in `sql/checks/` that returns the violating rows. Declare any threshold under `params` and use it as `%(name)s`. The loader refuses a toml entry with no SQL file, a SQL file with no entry, and an undeclared placeholder. A test that lists the shipped checks will need the new name.
- Why is there no `meta.run` row? The checks only read, so there is nothing to merge counts into or to roll back. A run row would also be written for every check run, including repeats. Recording check results is left to the later Dagster stories.
- Why does blocking win over advisory? The exit code is one number. If a run has both kinds of failure, the more serious one must show, because it stops the run. The output still lists every failed check.
- What can the SRID check not see? It reads `geometry_columns`, so it does not see `geography` columns, and it looks only at the `meta`, `core`, `ref` and `mart` schemas, not at others. A column declared without an SRID shows as SRID 0 and is flagged.
- What happens when the date has no mart rows? The mart-based checks return nothing and pass. The change check returns nothing because the date is not in `mart.exposure_computed`. The SRID check does not depend on the date, and the hotspot and NRT checks read the slice and fetch tables, which do not depend on the mart. The design's freshness check on the age of the newest hotspot is what catches a missing day.
- Why does the 0.3 ratio threshold live in toml? It is a placeholder to be reset from WA history after the backfill (S28). Keeping it in `checks.toml` means that is a one-line change and a reviewable diff.
