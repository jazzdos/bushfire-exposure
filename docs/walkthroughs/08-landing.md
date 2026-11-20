# 08 Landing

## What changed

- `src/fire_exposure/config.py` adds `Paths`, a frozen dataclass holding `data_root` and `log_root`.
  - `Paths.from_env()` reads `FIRE_EXPOSURE_DATA_ROOT` and `FIRE_EXPOSURE_LOG_ROOT`. An unset or empty variable selects the default: `~/data/fire-exposure` for the data root and `~/logs/fire-exposure` for the log root. The home directory is resolved when the method is called, not at import, and a leading `~` in an override is expanded.
  - `Paths.raw`, `Paths.interim` and `Paths.curated` are the `raw`, `interim` and `curated` directories under the data root. `raw` is the append-only landing tree, `interim` is scratch, `curated` holds dumps and curated tables.
- `src/fire_exposure/landing.py` adds the raw landing store.
  - `store_raw(dataset, as_of, name, data, *, paths=None)` writes `data` to `<data_root>/raw/<dataset>/<as_of>/<name>` and returns a frozen `LandedFile` (`path`, `sidecar`, `relative_path`, `dataset`, `as_of`, `sha256`, `size`, `created`).
  - `as_of` must be a timezone-aware datetime. `format_as_of` converts it to UTC and renders `YYYYMMDDTHHMMSSZ` (seconds precision), which is the directory name and the value stored on the returned `LandedFile`. A naive datetime raises `TypeError`.
  - Writes go through a temp file in the target directory, with flush and fsync, then `os.replace` onto the final name. If the write fails the temp file is removed, so a crash leaves no partial file under the final name.
  - Next to each file sits `<name>.sha256` in `sha256sum` format: the hex digest, two spaces, the name, a newline. `sha256sum -c` accepts it from inside the stamp directory.
  - The store is write-once. If the file exists with the same bytes, nothing is rewritten and `created` is False. If it exists with different bytes, `LandingConflictError` is raised and the original is untouched. If the sidecar records a different digest than the file bytes, `LandingConflictError` is raised too. A missing sidecar beside identical bytes is recreated.
  - `dataset` and `name` are validated before anything is written. Each must be non-empty, not `.` or `..`, and free of `/`, `\` and NUL, otherwise `ValueError`. A `name` ending in `.sha256` is rejected because it would collide with a sidecar.
  - `record_fetch(conn, *, url, landed, fetched_at=None, run_id=None)` inserts one row into `meta.fetch_log` and returns its id. It stores `redact(url)` from `fire_exposure.http`, the path relative to the data root (POSIX separators), the digest and the byte count. When `fetched_at` is None the column default `now()` applies.
- `src/fire_exposure/sql/migrations/0801_landing.sql` creates `meta.fetch_log`, one row per landed file, append only:
  - columns `id` (identity primary key), `dataset`, `as_of`, `url_redacted`, `path`, `sha256`, `bytes`, `fetched_at` (timestamptz, default `now()`) and `run_id`;
  - checks: `dataset` is non-empty, `as_of` matches `^[0-9]{8}T[0-9]{6}Z$`, `sha256` matches `^[0-9a-f]{64}$`, `bytes >= 0`;
  - index `fetch_log_dataset_as_of_idx` on `(dataset, as_of, fetched_at)`.
- `src/fire_exposure/source_register.py` reads and upserts rows of the data source register, a markdown table with eight columns (`SourceRow`).
  - `upsert(path, row)` inserts a row, or replaces the row whose `dataset` cell is the same. It returns True when the file changed and False when the result is byte-identical, in which case the file is not rewritten. A missing file is created with a `# Data sources` heading, the table header and the row.
  - Only the touched line changes. Other lines, prose around the table, and the line ending of a replaced row (LF or CRLF) are kept byte for byte. A new row goes after the last table row, and a last row with no trailing newline is handled.
  - A row is refused with `ValueError` when any cell holds a pipe or a newline, when the dataset is empty, when the URL cell holds a key or secret query value, or when the file has no table header. A refused row writes nothing, and the error message does not repeat the key.
  - The key guard strips backticks, replaces only the literal `<MAP_KEY>` with the mask, and then requires that `redact` leaves the text unchanged. The FIRMS key path segment is accepted when it is `***` or `<MAP_KEY>`; any other content there, including a real key inside angle brackets, is refused. A secret query parameter (`key`, `map_key`, `token` or `access_token`) is accepted only with an empty value, so `?map_key=***` and `?map_key=<MAP_KEY>` are refused.
  - `read_rows(path)` returns the rows in file order, and an empty list for a missing file or a file with no table.
- `tests/test_landing.py` and `tests/test_source_register.py` cover the behaviour above. The two `record_fetch` tests are marked `db`.
- `tests/test_db_migrate.py` no longer pins the migration result to `[1]`. It computes `SHIPPED_VERSIONS` from `discover_migrations(DEFAULT_MIGRATIONS_DIR)` and compares `migrate(conn)` to that list. The row check for 0001 is restricted to `WHERE version = 1`, and a module-level assert keeps 1 as the first shipped version.
- `data/SOURCES.md` is not edited by this story. `test_tracked_register_round_trips_unchanged` only checks that the tracked file survives a read and a same-row upsert unchanged.

## Why

- Each fetch lands in its own `raw/<dataset>/<stamp>/` directory, so a later fetch of the same data never collides with an earlier file. The stamp is the UTC fetch time `YYYYMMDDTHHMMSSZ` from design section 5. `meta.fetch_log.as_of` is text with a format check; the fixed width makes text order chronological.
- Write-once with `LandingConflictError`: raw NRT files are irreplaceable (design section 7), so a second write with different bytes must fail loudly and leave the first copy alone. Identical bytes are a harmless no-op, which makes a retry safe.
- The temp file, fsync and rename order means readers see either no file or a complete file. The sidecar is written after the data file, so a missing sidecar next to a present file can only come from an interrupted run, and the next call repairs it.
- `record_fetch` reuses `http.redact` rather than a second redactor, so there is one definition of what a secret in a URL looks like. The table has a `url_redacted` column and no raw URL column, so a key cannot be stored by mistake.
- The register guard replaces `<...>` placeholders first because the tracked FIRMS rows use a `<MAP_KEY>` template in the URL. `redact` would mask that template segment and the check would see a changed string and refuse a valid row.
- The register edits raw text line by line and keeps non-matching text byte for byte, so the diffs of the tracked `data/SOURCES.md` stay small and prose is never reformatted.
- The migration number 0801 follows the story numbering (this is story 08), not the next free integer. `discover_migrations` orders by version, so it applies after 0001.
- Concurrency beyond one process is out of scope. Two processes racing to write the same new file are not coordinated; the later `os.replace` wins. One fetch job at a time is the assumed use.
- `tests/test_db_migrate.py` changed because it asserted that migrating an empty database applies exactly `[1]`. Every new shipped migration would break it, so it now follows the shipped list.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
scripts/db-up
uv run pytest -q tests/test_landing.py tests/test_source_register.py tests/test_db_migrate.py
```

Expected: all tests pass, with no failures and no skips.

```
uv run pytest -q
```

Expected: the whole suite passes.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: `All checks passed!`, a line saying all files are already formatted, and `Success: no issues found` from mypy.

Land the same bytes twice under a temporary data root:

```
D=$(mktemp -d) && FIRE_EXPOSURE_DATA_ROOT=$D uv run python -c '
import datetime
from fire_exposure.landing import store_raw
t = datetime.datetime(2026, 11, 20, 3, 4, 5, tzinfo=datetime.UTC)
for _ in range(2):
    r = store_raw("firms_viirs", t, "area.csv", b"a,b\n1,2\n")
    print(r.relative_path, r.created)
'
```

Expected output, where the path is relative to the temporary data root:

```
raw/firms_viirs/20261120T030405Z/area.csv True
raw/firms_viirs/20261120T030405Z/area.csv False
```

The first call writes the file and its sidecar, the second finds identical bytes and writes nothing. The sidecar holds `492d5ea496056f1a6a6592241032fab764c321596317930b4fa0e1e8bc3b7470  area.csv`. Remove the directory afterwards with `rm -rf "$D"`.

```
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` with no findings listed.

## Likely questions

- What happens when the same bytes are stored again? Nothing is written. The call returns the existing path with `created` False. If the sidecar was missing it is recreated.
- What happens with different bytes for the same dataset, stamp and name? `LandingConflictError`, and the original file and sidecar stay as they were. A new fetch should use a new `as_of`.
- Why a sidecar? It records the digest next to the file in `sha256sum` format, so integrity can be checked with standard tools and without the database. `store_raw` also compares it with the file bytes on a repeat call and raises on a mismatch.
- Why not use geoframe `store_snapshot` directly? The pattern is copied, not imported. Snapshots there are judged against earlier `as_of` folders, and this project needs one fixed path per dataset, stamp and name. Importing it would also tie this repo to another repo's layout.
- What stops a path escaping the data root? `dataset` and `name` are rejected if empty, `.`, `..`, or if they contain `/`, `\` or NUL, so neither can add a directory level or climb out. The stamp is produced by `format_as_of` from a datetime, so it cannot carry path text.
- Why `url_redacted` and not `url`? The FIRMS key sits in the URL path, and the log must never hold it. Only the output of `http.redact` is stored, and there is no column for the raw value.
- Why is `path` relative to the data root? The data root differs per host (see `FIRE_EXPOSURE_DATA_ROOT`), so a stored absolute path would be wrong on another machine. The log row plus the local root rebuilds the full path.
- What does an upsert with a changed `sha256` touch? Only the line of the row with the same dataset. The line is rewritten with the new cells and keeps its own line ending. Every other line stays byte-identical. Repeating the same upsert returns False and does not rewrite the file.
- Why is the upsert key the dataset cell? One row per dataset is the register's shape, and `retrieved` and `sha256` are the cells that change over time. A dataset with no row gets a new row after the last one.
- Why did `tests/test_db_migrate.py` change? It pinned `migrate()` to `[1]`, which fails as soon as another migration ships. It now derives the versions from `discover_migrations`, and still checks that 0001 is recorded with its file digest.
