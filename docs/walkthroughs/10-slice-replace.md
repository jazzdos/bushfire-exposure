# 10 Slice replace

## What changed

- `src/fire_exposure/sql/migrations/1001_hotspot.sql` creates the two hotspot tables in the `core` schema.
  - `core.hotspot_slice` has one row per (sensor, UTC date). Columns: `sensor`, `utc_date`, `product` (`NRT` or `SP`), `source`, `version`, `sha256`, `row_count`, `run_id` and `loaded_at` (timestamptz, default `now()`). The primary key is `(sensor, utc_date)`.
  - Slice checks: `sensor` and `version` are non-empty, `product` is `NRT` or `SP`, `sha256` matches `^[0-9a-f]{64}$`, `row_count >= 0`, and `source = sensor || '_' || product` (constraint `hotspot_slice_source_check`), so a slice cannot claim a source that disagrees with its sensor and product.
  - `core.hotspot` has one row per detection. `hotspot_id` is the primary key and must match `^[0-9a-f]{40}$`. The raw FIRMS columns kept are `longitude`, `latitude`, `acquired_at` (timestamptz), `instrument`, `satellite`, `confidence` (the raw text), `frp`, `scan`, `track`, `daynight` and `version`. It also has `sensor`, `utc_date`, `confidence_pct` (0 to 100), `type` (smallint, null for NRT) and `geom geometry(Point, 9473)`.
  - Detection checks: longitude within -180 and 180, latitude within -90 and 90, and `utc_date = (acquired_at AT TIME ZONE 'UTC')::date` (`hotspot_utc_date_check`).
  - `hotspot_slice_fkey` is a foreign key from `(sensor, utc_date)` to the slice, `DEFERRABLE INITIALLY DEFERRED`.
  - Indexes: `hotspot_geom_gist` (GiST on `geom`) and `hotspot_sensor_utc_date_idx` (btree on `(sensor, utc_date)`).
  - `core.hotspot` has no load-time column. `run_id` and `loaded_at` live on the slice row only.
  - The number 1001 follows the story numbering (this is story 10), as 0801 did for story 08. `discover_migrations` orders by version, so it applies after 0801.
- `src/fire_exposure/load/__init__.py` is a new package with a docstring only.
- `src/fire_exposure/load/hotspots.py` is the loader. Its public names:
  - `SliceMeta`: frozen dataclass with `product`, `source`, `version`, `sha256` and `run_id` (default None). It describes the body, not the rows.
  - `SliceLoadResult`: frozen dataclass with `action` (`created`, `replaced` or `unchanged`), `row_count` and `duplicates_collapsed`.
  - `HotspotLoadError` is the base class. Its subclasses are `SliceDowngradeError`, `EmptySliceError`, `SliceDateError` (a row on another UTC date, or a naive `acquired_at`) and `DuplicateHotspotError`.
  - `DATE_LOCK_NAMESPACE` (`0x46455850`, ASCII `FEXP`) and `date_lock_key(utc_date)`, which returns `(DATE_LOCK_NAMESPACE, utc_date.toordinal())`. Both parts fit in int4.
  - `validate_slice(sensor, utc_date, body_meta, rows)` is pure and touches no database. It raises `TypeError` for a datetime passed as the date, and `ValueError` for a product that is not NRT or SP, a sha256 that is not 64 lowercase hex characters, a source that is not `<sensor>_<product>`, a source not in `SOURCES` from the FIRMS parser, or an empty version. It then checks each row against the UTC date, collapses identical duplicates (logging the count) and raises on conflicting ones. It returns the unique rows in first-seen order and the number collapsed.
  - `copy_rows(conn, sensor, utc_date, rows)`: the COPY step, kept as a module-level function so a test can replace it and inject a failure.
  - `replace_slice(conn, sensor, utc_date, body_meta, rows, *, allow_empty=False)`.
- `replace_slice` first refuses a connection that is not autocommit (`RuntimeError`) or that is already inside a transaction (`RuntimeError`). It then runs `validate_slice`, outside any transaction. Inside one `conn.transaction()` the rules run in this order:
  1. `pg_advisory_xact_lock(DATE_LOCK_NAMESPACE, ordinal)` on the UTC date.
  2. Read the existing slice row for the sensor and date with `FOR UPDATE`.
  3. Downgrade refusal: an NRT body over an SP slice raises `SliceDowngradeError`.
  4. No-op: the same sha256 and the same product returns `unchanged` with the stored row count. `loaded_at` and `run_id` are not touched.
  5. Empty refusal: no rows, an existing slice with `row_count > 0` and no `allow_empty` raises `EmptySliceError`. The exception is an SP body over an NRT slice, which is allowed to be empty.
  6. `DELETE FROM core.hotspot` for the sensor and date.
  7. `copy_rows`: create the temporary table `hotspot_stage` with `ON COMMIT DROP`, `COPY` the rows into it, then `INSERT ... SELECT` into `core.hotspot` with `ST_Transform(ST_SetSRID(ST_MakePoint(longitude, latitude), 4326), 9473)` building `geom`, ordered by `hotspot_id`. If the inserted count differs from the unique row count, `HotspotLoadError` is raised.
  8. Upsert the slice row (`ON CONFLICT (sensor, utc_date) DO UPDATE`), setting `loaded_at = now()`.
  The result is `created` when there was no slice row, otherwise `replaced`.
- `tests/test_load_hotspots.py` has 28 tests. Each acceptance criterion of the story maps to these:
  - Same body twice leaves the checksum and one slice row: `test_same_body_twice_is_unchanged`. A related test, `test_same_rows_new_sha_replaces_identically`, shows a real replace with the same rows leaves the checksum unchanged.
  - SP after NRT replaces every row and sets `product = 'SP'`: `test_sp_replaces_nrt`.
  - NRT after SP raises `SliceDowngradeError` and keeps the SP rows: `test_nrt_never_overwrites_sp`.
  - Empty NRT over non-empty NRT raises `EmptySliceError`, and `allow_empty=True` empties it: `test_empty_nrt_over_non_empty_needs_allow_empty`.
  - Empty SP over NRT succeeds with 0 rows: `test_empty_sp_over_nrt_is_authoritative`. `test_empty_first_body_creates_empty_slice` covers an empty body with no existing slice.
  - A row dated the day after raises `SliceDateError` and changes nothing: `test_next_day_row_refuses_the_body`, plus the pure `test_validate_slice_rejects_other_utc_date`, `test_validate_slice_uses_the_utc_date` and `test_validate_slice_rejects_naive_timestamp`.
  - Identical duplicates collapse, conflicting duplicates raise: `test_duplicates`, plus `test_validate_slice_collapses_equal_duplicates` and `test_validate_slice_rejects_conflicting_duplicates`.
  - A failure injected during COPY, after the delete, keeps the previous rows: `test_failure_during_copy_keeps_previous_rows`. The fake sees 0 rows for the slice (the delete already ran), inserts one row, then raises, and the original rows are back afterwards.
  - SRID 9473 and the GiST index: `test_schema_has_srid_and_indexes`, which also checks the stored geometry equals the 4326 to 9473 transform of the longitude and latitude.
  - The date lock blocks a second writer for the same date: `test_date_lock_blocks_other_loader` (a thread blocked for one second, then released on commit). `test_date_lock_does_not_block_other_date` shows another date is not blocked, and `test_date_lock_key` checks the key shape.
  - Other tests: `test_validate_slice_rejects_bad_meta` (six cases), `test_validate_slice_rejects_datetime_as_date`, `test_sensors_are_independent` (replacing one sensor leaves another sensor's rows and slice row byte-identical) and `test_connection_checks` (non-autocommit and in-transaction connections are refused).
- `tests/test_db_migrate.py` is not edited. It already derives the shipped versions from `discover_migrations`, so adding 1001 needs no change there.

## Why

- One transaction holds the delete, the insert and the slice upsert. Rejected: separate transactions per step. In the env-health project about 14 writers ran delete and insert in separate transactions, and a failure between them lost data. Here a failure at any point rolls back to the previous rows, which `test_failure_during_copy_keeps_previous_rows` shows with an error injected after the delete.
- The whole slice is replaced rather than upserted per row. Rejected: per-row upsert on `hotspot_id`. SP reprocessing can drop NRT detections, and a per-row upsert can never remove a row that the new body no longer contains. This is also the archived Bushfire `keep="first"` problem named in design rule 2.
- All pure validation runs before the transaction opens. Rejected: validating row by row during the insert. A refused body then changes nothing and never takes the lock, and the checks (metadata, dates, duplicates) need no database.
- The advisory lock is keyed on the UTC date only, across sensors, which is design rule 6 (lock the partition date). Rejected: a lock per (sensor, date), which would let two writers for the same date run at once. It uses the two-int form with a fixed namespace, so the key cannot collide with another use of single-int advisory locks. `date_lock_key` is public so other writers and the test take the same lock. The lock is transaction scoped (`pg_advisory_xact_lock`), so it is released on commit or rollback and cannot leak.
- The staging table exists because COPY cannot call `ST_Transform`. Rejected: inserting row by row with the geometry function, which is slower and has no COPY path. The temporary table is `ON COMMIT DROP`, so it disappears with the transaction.
- The same sha256 and product is a no-op. Rejected: replacing on every call. A re-run of the same bytes then leaves `loaded_at` and `run_id` alone, so the slice row still describes the load that wrote the data, and design rule 4 (same raw bytes give byte-identical rows) holds for the slice table as well.
- `core.hotspot` has no load-time column. Rejected: a `loaded_at` or `run_id` per detection. The acceptance checksum `md5(string_agg(h::text, '|' ORDER BY hotspot_id))` is then stable across a real replace with the same rows, not only across a no-op.
- An empty SP body is authoritative over an NRT slice. Rejected: requiring `allow_empty` for it. SP reprocessing can remove every NRT detection of a day, so refusing it would leave stale NRT rows that the final answer no longer contains. An empty NRT body over a non-empty slice is still refused, because design rule 3 allows an empty body over a non-empty slice only on an explicit `--allow-empty`.
- The foreign key from detection to slice is deferred. Rejected: an immediate foreign key, because the loader inserts the detections before it upserts the slice row. The check runs at commit, when both exist. The slice upsert and the delete happen in the same transaction, so a slice cannot be left pointing at no rows or rows at no slice.
- The FIRMS brightness columns (`bright_ti4`, `bright_ti5`, `brightness`, `bright_t31`) are absent because the parser's `Hotspot` does not carry them. Rejected: widening the parser in this story, which was out of scope. A later story can add the columns and the parser fields together.
- `hotspot_id` alone is the primary key, as in the design table. The sensor is not part of the key, which is covered in the questions.
- Coordinates are stored in EPSG:9473 (design section 6: every layer is stored and joined in GDA2020 Australian Albers, FIRMS arrives in 4326 and is reprojected on load). The raw `longitude` and `latitude` stay beside `geom`, so the source values are never lost.

## How to check

The db tests need the test server, so run `scripts/db-up` first. It prints nothing and exits 0 when the server is ready.

```
scripts/db-up
uv run pytest -q tests/test_load_hotspots.py tests/test_db_migrate.py
```

Expected: `37 passed`, with no failures and no skips.

```
uv run pytest -q
```

Expected: the whole suite passes. At the time of writing the last line is `333 passed, 1 deselected`, where the deselected test is the one marked `live`.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: `All checks passed!`, `105 files already formatted` and `Success: no issues found in 15 source files`.

Targeted runs for the key rules, all against `tests/test_load_hotspots.py`:

```
uv run pytest -q tests/test_load_hotspots.py -k "never_overwrites or sp_replaces"
uv run pytest -q tests/test_load_hotspots.py -k empty
uv run pytest -q tests/test_load_hotspots.py -k failure_during_copy
uv run pytest -q tests/test_load_hotspots.py -k date_lock
uv run pytest -q tests/test_load_hotspots.py -k duplicates
```

Expected last lines: `2 passed, 26 deselected`, `3 passed, 25 deselected`, `1 passed, 27 deselected`, `3 passed, 25 deselected` and `3 passed, 25 deselected`. The `-k` filter matches test names, so the downgrade rule is selected by `never_overwrites`, not by the word `downgrade`.

A short demonstration against a throwaway database, run from the repo root. It loads an NRT slice, loads the same bytes again, replaces it with SP, then offers NRT again:

```
uv run python - <<'EOF'
import sys
sys.path.insert(0, "tests")
from conftest import admin_dsn, fresh_database
from test_load_hotspots import DAY, SENSOR, make_row, nrt_meta, sp_meta
from fire_exposure.db import connect, migrate
from fire_exposure.load.hotspots import SliceDowngradeError, replace_slice

with fresh_database(admin_dsn()) as dsn:
    conn = connect(dsn)
    migrate(conn)
    nrt = [make_row(i) for i in (1, 2, 3)]
    sp = [make_row(3, type_=0, version="2")]
    print(replace_slice(conn, SENSOR, DAY, nrt_meta("a"), nrt).action)
    print(replace_slice(conn, SENSOR, DAY, nrt_meta("a"), nrt).action)
    print(replace_slice(conn, SENSOR, DAY, sp_meta("sp"), sp).action)
    try:
        replace_slice(conn, SENSOR, DAY, nrt_meta("b"), nrt)
    except SliceDowngradeError as exc:
        print(type(exc).__name__)
    print(conn.execute("SELECT product, row_count FROM core.hotspot_slice").fetchall())
    conn.close()
EOF
```

Expected output:

```
created
unchanged
replaced
SliceDowngradeError
[('SP', 1)]
```

The database is dropped when the `with` block exits.

```
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` with no findings listed.

## Likely questions

- What happens on a re-run with the same bytes? `replace_slice` finds a slice with the same sha256 and the same product and returns `unchanged` with the stored row count. No row, `loaded_at` or `run_id` changes. The same rows under a new sha256 do replace the slice, and the rows come out identical.
- Why can't NRT overwrite SP? SP is the reprocessed final answer. A late or retried NRT fetch for an old day must not undo it, so the loader raises `SliceDowngradeError` before touching any row. Only SP replaces NRT (design rule 2).
- What if FIRMS returns an empty body? An empty body over no slice creates an empty slice, since a day with no fires is a valid result. An empty NRT body over a non-empty slice raises `EmptySliceError` unless the caller passes `allow_empty=True`. An empty SP body over an NRT slice is accepted, because SP can remove every NRT detection. Checking that the CSV header was valid is the parser's job, before an empty row list reaches the loader.
- What if the process dies mid-load? The delete, the copy and the slice upsert share one transaction, so Postgres rolls it back and the previous rows and slice row remain. The advisory lock and the temporary table go with the transaction. Rerunning the load then proceeds normally.
- Why lock on the date and not on sensor and date? Design rule 6 locks the partition date, because a partition owns one UTC date across all sensors and later steps read every sensor for that date. Two sensors for the same date load one after the other. The cost is small, since a slice load is short. A different date is not blocked (`test_date_lock_does_not_block_other_date`).
- Why is `hotspot_id` the primary key on its own? The design defines the id as a sha1 of longitude and latitude (5 dp), minute, instrument and satellite, so the instrument and satellite already separate sensors. If the same id appeared in another sensor's slice, the insert would raise a unique violation and the whole transaction would roll back, leaving every slice as it was. That is a loud failure for a case that should not occur, and it is better than two rows with one id.
- How are duplicates handled? Rows in one body with the same `hotspot_id` and equal in every field collapse to one and the count is logged and returned as `duplicates_collapsed`. Rows with the same id but different values raise `DuplicateHotspotError` naming the id and the differing fields, and the body is refused before the transaction. On 2026-12-07 this refusal was replaced by a resolution rule (higher `confidence_pct`, then higher `frp`, then first seen, counted as `conflicts_resolved`); see `62-hotspots-partition-failure.md`.
- Why compare `h::text` for the checksum? It renders the whole row, including `geom`, in one deterministic text form, so one md5 covers every column without listing them. The text form of a timestamptz depends on the session `TimeZone`, so compare checksums only within one session. The tests do, because every check uses the same connection.
- Why EPSG:9473? Design section 6 stores every layer in GDA2020 Australian Albers (metres), which matches the ABS datum and covers Australia without zone changes, and the distance joins in later stories run on it with a GiST index. The migration pins `geometry(Point, 9473)`, so a row with another SRID is rejected by Postgres.
- Why are the brightness columns missing? The FIRMS CSV has `bright_ti4`, `bright_ti5`, `brightness` and `bright_t31`, but the parser's `Hotspot` does not carry them, and changing the parser was out of scope for this story. Adding them later needs a parser change and a new migration together.
- Why does `replace_slice` refuse a connection in a transaction? The lock and the atomic replace only work if this call owns the transaction. Inside a caller's transaction the rollback boundary would be the caller's, not the slice's. `connect()` returns an autocommit connection, which is what the function expects.
- Why is the empty-versus-allow rule checked after the same-sha256 no-op? For consistent input the order does not change the outcome, because the same sha256 means the same rows, and the refusal needs a stored `row_count > 0`, so an identical empty body over an empty slice is never refused either way. The order only matters if the same bytes could parse to different rows later. Running the no-op first returns `unchanged` before any other rule is evaluated.
