---
id: st-e4bd
title: Keep FIRMS brightness temperatures on hotspot rows
type: feature
epic: st-dde4
priority: P2
depends_on: [st-c3de]
discovered_from: st-c3de
touches: [docs/plans/2026-11-20-story-refs.md, docs/walkthroughs/38-hotspot-brightness.md, src/fire_exposure/load/hotspots.py, src/fire_exposure/sources/firms_parse.py, src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql, tests/test_firms_parse.py, tests/test_load_hotspots.py]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
---

## Description

Design section 5 says core.hotspot keeps the raw FIRMS columns. st-c3de (S10) stored every raw column except the brightness temperatures, because Hotspot in src/fire_exposure/sources/firms_parse.py reads them only for the header check. Jarrod reviewed this gap at the S10 walkthrough on 2026-11-21 and asked for this story. Planning ref S38.
- Parser: Hotspot gains bright_ti4, bright_ti5, brightness and bright_t31, each float | None, in kelvin as FIRMS gives them. VIIRS rows fill bright_ti4 and bright_ti5 and leave the MODIS pair None; MODIS rows fill brightness and bright_t31 and leave the VIIRS pair None. Values parse with _parse_float, so a bad cell raises FirmsRowError naming the line and column. The hotspot_id inputs do not change.
- Migration src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql adds the four columns to core.hotspot as nullable double precision (the type of frp), plus a CHECK that a row never carries a value in both the VIIRS pair and the MODIS pair. 1001_hotspot.sql is applied and is not edited.
- Loader: copy_rows in src/fire_exposure/load/hotspots.py stages and inserts the four columns. Duplicate detection already compares every Hotspot field, so it covers the new ones.
- Add the S38 row to docs/plans/2026-11-20-story-refs.md and write docs/walkthroughs/38-hotspot-brightness.md.

## Acceptance Criteria

- [ ] Parsing the VIIRS NRT and VIIRS SP fixtures gives bright_ti4 and bright_ti5 equal to the CSV values and None for brightness and bright_t31; the MODIS SP fixture gives the reverse.
- [ ] A non-numeric bright_ti4 cell raises FirmsRowError naming the line and bright_ti4.
- [ ] The pinned hotspot_id tests in tests/test_firms_parse.py pass unchanged.
- [ ] After replace_slice
- [ ] core.hotspot holds the four brightness values for one VIIRS slice and one MODIS slice
- [ ] equal to the parsed rows (db test).
- [ ] Loading the same body twice leaves the md5(string_agg(h::text
- [ ] '|' ORDER BY hotspot_id)) checksum over core.hotspot unchanged with the new columns present (db test).
- [ ] Two rows with the same hotspot_id that differ only in bright_ti4 raise DuplicateHotspotError naming bright_ti4.
- [ ] An INSERT into core.hotspot with a value in both bright_ti4 and brightness fails with a check violation (db test).
- [ ] Migrations apply from empty with 3801 after 1001
- [ ] and 1001_hotspot.sql is byte-identical to main.
- [ ] docs/plans/2026-11-20-story-refs.md has an S38 row for this story
- [ ] and docs/walkthroughs/38-hotspot-brightness.md exists with the four walkthrough headings.

## Implementation Plan

# st-e4bd plan: keep FIRMS brightness temperatures on hotspot rows

Verified in the worktree `.worktrees/st-e4bd` (based on main, clean). All pointers in the story hold:
- `Hotspot` in `src/fire_exposure/sources/firms_parse.py` is a frozen, slots dataclass. Its last field is `hotspot_id` and it has no defaults. The only constructors are `parse_hotspots` and `make_row` in `tests/test_load_hotspots.py`.
- `required_columns` already requires `bright_ti4`/`bright_ti5` for VIIRS and `brightness`/`bright_t31` for MODIS, so no schema-check change is needed.
- `copy_rows` in `src/fire_exposure/load/hotspots.py` stages through the temp table `hotspot_stage`. `validate_slice` compares every dataclass field via `dataclasses.fields(Hotspot)`, so duplicate detection already covers new fields.
- Migrations in the worktree are 0001, 0801 and 1001. `tests/test_db_migrate.py` derives versions from `discover_migrations`, so it needs no edit.
- Fixtures: `tests/fixtures/firms/viirs_noaa20_nrt.csv`, `viirs_noaa20_sp.csv` and `modis_sp.csv`. All have the brightness columns populated.
- Tests in `tests/test_firms_parse.py` and `tests/test_load_hotspots.py` use `FIXTURES`, `SP`, `NRT`, `MODIS`, `read`, `make_csv` and `make_row`. `make_csv` already emits all four brightness columns.

Design choice: the four new fields go after `type` and before `hotspot_id`, with no defaults. `hotspot_id` stays last, so `test_hotspot_field_order` is updated. The `hotspot_id` inputs and the pinned id tests are untouched (AC3).

## Steps

1. Parser tests first (`tests/test_firms_parse.py`):
   - `test_viirs_fixtures_brightness`: parse `VIIRS_NOAA20_NRT` from `NRT` and `VIIRS_NOAA20_SP` from `SP`. For each row, `bright_ti4` and `bright_ti5` equal the float of the CSV `bright_ti4` and `bright_ti5` cells (read with `csv.DictReader` in the test), and `brightness` and `bright_t31` are None. This proves AC1 for VIIRS.
   - `test_modis_fixture_brightness`: parse `MODIS_SP`. `brightness` and `bright_t31` equal the CSV values and `bright_ti4` and `bright_ti5` are None. This proves AC1 for MODIS.
   - `test_bad_bright_ti4_raises`: `make_csv("VIIRS_NOAA20_SP", bright_ti4="hot")` raises `FirmsRowError` and the message contains the line (`line 2`) and `bright_ti4`. Add a parametrised variant for the other three columns on their families (`bright_ti5`, `brightness`, `bright_t31`). This proves AC2.
   - Update `test_hotspot_field_order` to the new order: lon, lat, acquired_at, instrument, satellite, confidence_pct, confidence_raw, frp, scan, track, daynight, version, type, bright_ti4, bright_ti5, brightness, bright_t31, hotspot_id. Keep the `# fmt: skip`.
2. Parser implementation (`src/fire_exposure/sources/firms_parse.py`):
   - Add `bright_ti4: float | None`, `bright_ti5: float | None`, `brightness: float | None` and `bright_t31: float | None` to `Hotspot`, after `type` and before `hotspot_id`.
   - In `parse_hotspots`, when `family == "VIIRS"`, set `bright_ti4` and `bright_ti5` via `_parse_float(line, col, get(col))` and the MODIS pair to None. When `family == "MODIS"`, do the reverse. Pass all four to `Hotspot(...)`.
   - Update the module docstring only if needed. Run `uv run pytest -q tests/test_firms_parse.py`, which must pass. The existing pinned `hotspot_id` tests must pass unchanged (AC3).
3. Migration (`src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql`). Use a header comment in the style of 1001: kelvin as FIRMS gives them, VIIRS pair vs MODIS pair, and nullable because only one pair applies per row. Do not edit 1001. Content:
   - `ALTER TABLE core.hotspot ADD COLUMN bright_ti4 double precision, ADD COLUMN bright_ti5 double precision, ADD COLUMN brightness double precision, ADD COLUMN bright_t31 double precision;`
   - `ALTER TABLE core.hotspot ADD CONSTRAINT hotspot_brightness_family_check CHECK (NOT ((bright_ti4 IS NOT NULL OR bright_ti5 IS NOT NULL) AND (brightness IS NOT NULL OR bright_t31 IS NOT NULL)));`
4. Loader tests (`tests/test_load_hotspots.py`):
   - Extend `make_row` with kwargs `bright_ti4`, `bright_ti5`, `brightness` and `bright_t31`. When none are given, default by `instrument`: VIIRS gives ti4=330.0 and ti5=300.0 with the MODIS pair None. MODIS gives brightness=340.0 and t31=295.0 with the VIIRS pair None. Pass them to `Hotspot(...)`.
   - Pure test `test_validate_slice_names_bright_ti4_in_conflict` (AC6): `make_row(1, bright_ti4=330.0)` against `make_row(1, bright_ti4=331.0)` raises `DuplicateHotspotError`. The message contains the hotspot_id and `bright_ti4`, and does not name `frp`.
   - db test `test_brightness_round_trips` (AC4): `replace_slice` one VIIRS slice (sensor `VIIRS_SNPP`, 3 rows with distinct brightness values, `nrt_meta`) and one MODIS slice (sensor `MODIS`, `instrument="MODIS"`, satellite `Terra`, `nrt_meta("m", sensor="MODIS")`, same DAY). Select `hotspot_id, bright_ti4, bright_ti5, brightness, bright_t31` from `core.hotspot` and compare, per hotspot_id, to the input rows' fields. VIIRS rows have None in the MODIS pair and MODIS rows have None in the VIIRS pair.
   - db test `test_brightness_checksum_stable_on_reload` (AC5): load a mixed VIIRS and MODIS set. Record `checksum(conn)`. Replay the same body (`unchanged`). Then replace with the same rows under a new sha, which is a real replace. The checksum is unchanged both times. Also assert the `core.hotspot` column list includes the four new columns, so the checksum covers them.
   - db test `test_check_rejects_both_pairs` (AC7): after `replace_slice` of one row so the slice exists, run a raw `INSERT INTO core.hotspot` with the same sensor/date (copy of an existing row via `INSERT ... SELECT` with a new 40-hex hotspot_id, `bright_ti4=1`, `brightness=1`). Expect `psycopg.errors.CheckViolation` with the constraint name `hotspot_brightness_family_check` in the message. Use a connection and a savepoint or transaction block, since `conn` is autocommit. Also assert that a row with VIIRS pair only, and a row with all four NULL, are accepted.
   - db test `test_brightness_migration_order` (AC8): read `SELECT version FROM meta.schema_migrations ORDER BY version` and assert 1001 and 3801 are both present and 1001 precedes 3801. Use a loop over the discovered versions if the table's version column is an integer, as in `tests/test_db_migrate.py::recorded_versions`.
5. Loader implementation (`src/fire_exposure/load/hotspots.py`):
   - Add `bright_ti4 float8, bright_ti5 float8, brightness float8, bright_t31 float8` to the `hotspot_stage` CREATE.
   - Add the four names to the COPY column list and the `write_row` tuple, after `type` (`r.bright_ti4, r.bright_ti5, r.brightness, r.bright_t31`).
   - Add the four names to the INSERT column list and the SELECT list, after `type`, before `geom`.
   - Update the module docstring only if a rule changes. None does.
   - Run `scripts/db-up`, then `uv run pytest -q tests/test_load_hotspots.py tests/test_db_migrate.py tests/test_firms_parse.py`.
6. Story refs: in `docs/plans/2026-11-20-story-refs.md`, insert `| S38 | st-e4bd | Keep FIRMS brightness temperatures on hotspot rows |` directly after the S11 row, in the E1 block.
7. Walkthrough `docs/walkthroughs/38-hotspot-brightness.md` with H2 sections What changed, Why, How to check and Likely questions, in that order, in flat prose with no em dashes. Follow `docs/walkthroughs/10-slice-replace.md`.
   - What changed: the four `Hotspot` fields, the 3801 migration with its columns and the check constraint, the loader's staging, copy and insert changes, and the tests.
   - Why: the design section 5 raw columns, and why a new migration instead of editing the applied 1001. Also why nullable per family, and why the CHECK, and why raw kelvin is stored unchanged. Also say that duplicate detection needed no code change.
   - How to check: `scripts/db-up`, targeted pytest runs, the full `uv run pytest -q`, the lint/format/type command, `scripts/scan-identity` (prints nothing), and `git diff main -- src/fire_exposure/sql/migrations/1001_hotspot.sql` (prints nothing). Do not paste expected test counts unless measured by running them.
   - Likely questions: why not a column per family table, why the CHECK allows all-NULL, what an empty or non-numeric cell does (`FirmsRowError`), why 10-slice-replace.md still says the columns are absent (a historical note, not edited), and whether `hotspot_id` changes (no).
   - Do not mention any absolute home path, email, IP or ssh username.
8. Final gates, all must be clean: `uv run pytest -q` (Colima running, `scripts/db-up` done), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (no output), and `git diff main --stat -- src/fire_exposure/sql/migrations/1001_hotspot.sql` (empty, AC8). Do not edit anything under `stories/`.

## Acceptance coverage
- AC1: the two fixture tests in step 1.
- AC2: `test_bad_bright_ti4_raises`.
- AC3: the existing pinned tests, unchanged.
- AC4: `test_brightness_round_trips`.
- AC5: `test_brightness_checksum_stable_on_reload`.
- AC6: `test_validate_slice_names_bright_ti4_in_conflict`.
- AC7: `test_check_rejects_both_pairs`.
- AC8: `test_brightness_migration_order`, the existing from-empty migrate tests, and the empty diff on 1001.
- AC9: steps 6 and 7.

## Implementation Notes

## Questions
