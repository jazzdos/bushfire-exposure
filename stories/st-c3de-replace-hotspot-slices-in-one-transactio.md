---
id: st-c3de
title: Replace hotspot slices in one transaction
type: feature
epic: st-dde4
priority: P1
complexity: hard
depends_on: [st-3b45, st-5d9c]
touches: [docs/walkthroughs/10-slice-replace.md, src/fire_exposure/load/__init__.py, src/fire_exposure/load/hotspots.py, src/fire_exposure/sql/migrations/1001_hotspot.sql, tests/test_load_hotspots.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 5 (tables `core.hotspot_slice` and `core.hotspot`; re-run rules 2, 3, 4 and 6). This is the core re-run guarantee. The env-health lesson: about 14 writers ran delete and insert in separate transactions.

- Migration: `core.hotspot_slice` (sensor, utc_date, product, source, version, sha256, row_count, run_id, loaded_at; PK sensor and utc_date) and `core.hotspot` (hotspot_id PK, sensor, utc_date, the raw FIRMS columns, confidence_pct, type, `geom geometry(Point, 9473)` from `ST_Transform` of lon and lat in 4326, a GiST index on geom, an index on sensor and utc_date).
- `src/fire_exposure/load/hotspots.py`: `replace_slice(conn, sensor, utc_date, body_meta, rows, *, allow_empty=False)` in one transaction: take `pg_advisory_xact_lock` keyed on the UTC date; read the existing slice; refuse NRT over SP (`SliceDowngradeError`); refuse empty rows over a non-empty slice unless `allow_empty` (`EmptySliceError`), except that an SP body replacing an NRT slice is authoritative even when empty (SP reprocessing can remove every NRT detection of a day), so it loads with `row_count` 0; reject any row whose UTC `acq_date` differs from the slice date (`SliceDateError`); delete the slice's rows; COPY the new rows; upsert the slice row. The same sha256 and product as the existing slice is a no-op.
- Rows inside one body that share a `hotspot_id` and are identical in every column collapse to one, with a log line giving the count; rows that share a `hotspot_id` but differ raise `DuplicateHotspotError`.

## Acceptance Criteria

- [ ] Loading the same body twice leaves `md5(string_agg(h::text, '|' ORDER BY hotspot_id))` over `core.hotspot` unchanged and one slice row (db test).
- [ ] Loading SP after NRT for the same sensor-day replaces every row and sets `product = 'SP'` (db test).
- [ ] Loading NRT after SP raises `SliceDowngradeError` and leaves the SP rows (db test).
- [ ] Loading an empty NRT body over a non-empty NRT slice raises `EmptySliceError`; with `allow_empty=True` it empties the slice (db test).
- [ ] Loading an empty SP body over a non-empty NRT slice succeeds without `allow_empty`, leaves 0 rows and sets `product = 'SP'`, `row_count = 0` (db test).
- [ ] A body holding one row dated the day after the slice date raises `SliceDateError` and changes nothing (db test).
- [ ] Two identical rows load as one; two rows with the same `hotspot_id` and different `frp` raise `DuplicateHotspotError` (db test).
- [ ] A failure injected during COPY, after the delete, leaves the previous rows intact (db test).
- [ ] `Find_SRID('core', 'hotspot', 'geom')` returns 9473 and a GiST index exists on `geom` (db test).
- [ ] While one connection holds the transaction for a date, a second `replace_slice` for that date blocks until the first commits (db test with a timeout).
- [ ] `docs/walkthroughs/10-slice-replace.md` exists with the four walkthrough headings.

## Implementation Plan

# st-c3de plan: replace hotspot slices in one transaction

Worktree: `.worktrees/st-c3de` (branch `story/st-c3de`, cut from main at 37a0048). All paths below are relative to the worktree root.

## Verified against the worktree

- st-c36a is merged (fabe456). `tests/test_db_migrate.py` derives `SHIPPED_VERSIONS` from `discover_migrations(DEFAULT_MIGRATIONS_DIR)`, and `tests/test_cli_discovery.py` only checks for `applied 0001 base`. A new `1001_hotspot.sql` needs no edit to either file.
- `src/fire_exposure/db.py` has `connect()` (autocommit) and `migrate()`, which raises RuntimeError on a non-autocommit connection or one inside a transaction. Shipped migrations are `0001_base.sql` and `0801_landing.sql`.
- `src/fire_exposure/sources/firms_parse.py` has frozen slots `Hotspot` with fields lon, lat, acquired_at, instrument, satellite, confidence_pct, confidence_raw, frp, scan, track, daynight, version, type, hotspot_id, plus `hotspot_id(...)` and `SOURCES` (the 8 `<sensor>_<NRT|SP>` names). Brightness columns are parsed for the header check only and are not on `Hotspot`, so `core.hotspot` cannot keep them without editing firms_parse.py, which is out of scope.
- psycopg 3.3.9. The test server is up and the baseline suite passes (305 passed, 1 deselected).
- I ran a prototype in a scratch database. The planned migration SQL applies after 0001/0801. A `CREATE TEMP TABLE ... ON COMMIT DROP` staging table, then `cur.copy()` with `write_row`, then `INSERT ... SELECT ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 9473)` works, and the staging table is gone after commit. `Find_SRID('core','hotspot','geom')` returns 9473. The GiST and btree indexes show in `pg_indexes`. The deferred FK and the UTC-date CHECK both fire. `pg_advisory_xact_lock(%s, %s)` with (0x46455850, `date.toordinal()`) works. A second connection blocks on it and returns about 3 ms after the first commits.

## Steps

1. **Migration** `src/fire_exposure/sql/migrations/1001_hotspot.sql` creates two tables.
   - `core.hotspot_slice`, PK (sensor, utc_date). Columns: product (CHECK in NRT/SP), source (CHECK `source = sensor || '_' || product`), version (non-empty), sha256 (CHECK 64 lowercase hex), row_count (>= 0), run_id, loaded_at (default now()).
   - `core.hotspot`. Columns: hotspot_id text PK (CHECK 40 hex), sensor, utc_date, longitude, latitude, acquired_at timestamptz, instrument, satellite, confidence (raw), confidence_pct, frp, scan, track, daynight, version, type smallint, and `geom geometry(Point, 9473)`. Constraints: a CHECK `utc_date = (acquired_at AT TIME ZONE 'UTC')::date`, and an FK (sensor, utc_date) to the slice table that is `DEFERRABLE INITIALLY DEFERRED`. Indexes: GiST on geom and btree on (sensor, utc_date).
   - No load-time column on `core.hotspot`, so reloads produce the same `h::text`.
2. **Package** `src/fire_exposure/load/__init__.py` holds only a docstring.
3. **Loader** `src/fire_exposure/load/hotspots.py` defines:
   - Errors: `HotspotLoadError` base, with subclasses `SliceDowngradeError`, `EmptySliceError`, `SliceDateError` and `DuplicateHotspotError`.
   - Frozen dataclasses: `SliceMeta(product, source, version, sha256, run_id=None)` and `SliceLoadResult(action, row_count, duplicates_collapsed)`.
   - `DATE_LOCK_NAMESPACE = 0x46455850` and `date_lock_key(utc_date) -> (namespace, ordinal)`.
   - Pure `validate_slice(...)`. It checks the meta, the utc_date type, each row's UTC date, and collapses duplicates, logging one INFO line with the count.
   - Module-level seam `copy_rows(conn, sensor, utc_date, rows) -> int`, using the temp staging table, COPY and INSERT...SELECT with the transform.
   - `replace_slice(conn, sensor, utc_date, body_meta, rows, *, allow_empty=False)`. It rejects a connection that is not autocommit or not idle (RuntimeError) and runs `validate_slice` before any SQL. Then, inside one `with conn.transaction():`, in this order:
     1. Take the advisory lock.
     2. Read the slice row `FOR UPDATE`.
     3. Raise `SliceDowngradeError` for NRT over SP.
     4. Return `unchanged` for the same sha256 and product.
     5. Raise `EmptySliceError` for empty rows over a non-empty slice, unless `allow_empty` is set or the body is SP over an NRT slice.
     6. Delete the slice's rows.
     7. Call `copy_rows`, then check the inserted count.
     8. Upsert the slice row with `loaded_at = now()`.
4. **Tests** `tests/test_load_hotspots.py`. "Unchanged" means the `md5(string_agg(h::text,'|' ORDER BY hotspot_id))` checksum and the full slice rows (including loaded_at and run_id) are equal before and after.
   - Pure tests: validate_slice rejects a bad product, uppercase or short sha256, a source/sensor mismatch, an unknown sensor and an empty version (ValueError). A datetime passed as utc_date raises TypeError. A naive acquired_at raises SliceDateError. The UTC date is taken from `astimezone(UTC)`: a +08:00 timestamp that is still the slice day in UTC is accepted, and 00:10 UTC the next day is rejected. Identical rows collapse and differing rows raise. `date_lock_key` is (namespace, ordinal) and fits int4.
   - AC9: `Find_SRID` returns 9473, there is a GiST index on geom and a btree on (sensor, utc_date), and the stored geom equals the 4326 to 9473 transform of lon/lat.
   - AC1: the same body twice gives `unchanged`, the same checksum, one slice row, and `loaded_at`/`run_id` untouched.
   - Rule 4, real path: the same rows under a new sha256 give `replaced` and an identical checksum.
   - AC2: SP after NRT replaces every row (including one sharing a hotspot_id), with product SP and source `VIIRS_SNPP_SP`.
   - AC3: NRT after SP raises SliceDowngradeError and leaves the state unchanged.
   - AC4: an empty NRT body over non-empty NRT raises EmptySliceError with nothing changed. With `allow_empty=True` it leaves 0 rows and row_count 0.
   - AC5: an empty SP body over non-empty NRT succeeds without allow_empty, with 0 rows, product SP and row_count 0.
   - An empty first body creates a 0-row slice.
   - AC6: one row dated the next day raises SliceDateError and changes nothing.
   - AC7: two identical rows give one row, `duplicates_collapsed == 1` and the exact INFO message. The same id with a different frp raises DuplicateHotspotError naming the id and `frp`, with nothing written.
   - AC8: a monkeypatched `copy_rows` checks that the delete ran (count 0), copies one row through the real seam, then raises. The previous rows and slice row are unchanged and the connection is idle.
   - Sensors are independent on the same date.
   - A non-autocommit or in-transaction connection raises RuntimeError.
   - AC10: connection A (non-autocommit) takes `pg_advisory_xact_lock(*date_lock_key(DAY))`. B's thread is still alive after 1 s and finishes within 10 s of A's commit. Control: a different date does not block.
5. **Walkthrough** `docs/walkthroughs/10-slice-replace.md` (AC11) is written from the finished code. It has exactly `## What changed`, `## Why`, `## How to check` and `## Likely questions`. The commands and outputs in it come from real runs.
6. **Gates**: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity` exits 0. Nothing else is edited (db.py, firms_parse.py, conftest.py, test_db_migrate.py, pyproject.toml, uv.lock), and no dependency is added. No task runs `git commit`.

## Batches

- Batch 1: one task for the migration, loader and tests. One implementer, TDD, because the tests drive the loader API.
- Batch 2: the walkthrough, written from the finished code in batch 1.

## Implementation Notes

- 2026-11-20T10:04:00.187Z: Not ready while st-c36a is in review: the CLI treats migrations/08* and migrations/10* as overlapping. That block is useful: cut from a main without st-c36a, a 10xx migration would fail tests/test_db_migrate.py, which pins migrate(conn) == [1]. Claim this after st-c36a merges; test_db_migrate then derives SHIPPED_VERSIONS from discover_migrations and needs no edit here.
- 2026-11-20T23:38:25.071Z: Lease went stale during a network outage (the first build-flow run wf_09f20646-cfb failed with API ENOTFOUND before writing files) and the doctor released the claim to todo while the resumed run was building. Re-claimed by the same session; the existing worktree and its uncommitted build output are unchanged.
- 2026-11-20T23:56:06.120Z: Committed as c135270 on story/st-c3de. build-flow run wf_09f20646-cfb (resumed) finished done: 333 passed, 1 deselected (live). At close: mypy clean (15 files), ruff check and format clean, 37 passed for test_load_hotspots and test_db_migrate, walkthrough has 4 H2s and no dashes, scan-identity and scan-history 0. All 11 ACs map to named tests in tests/test_load_hotspots.py.
- 2026-11-21T02:12:43.062Z: Walkthrough 10 reviewed by Jarrod 2026-11-21 and merge approved. Accepted as built: an empty SP body over an NRT slice is authoritative without allow_empty; the advisory lock covers the whole UTC date across sensors; hotspot_id alone is the primary key. Not accepted as permanent: the missing FIRMS brightness columns, filed as a follow-up story.

## Questions
