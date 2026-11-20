---
id: st-c36a
title: "Add raw landing, the fetch log and the source register"
type: feature
epic: st-dde4
priority: P1
depends_on: [st-3b45]
touches: [docs/walkthroughs/08-landing.md, src/fire_exposure/config.py, src/fire_exposure/landing.py, src/fire_exposure/source_register.py, src/fire_exposure/sql/migrations/0801_landing.sql, tests/test_db_migrate.py, tests/test_landing.py, tests/test_source_register.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 4 (`landing.py` row) and section 7 (Backups: raw NRT files are irreplaceable).

- `src/fire_exposure/config.py`: `Paths` with data root `~/data/fire-exposure` (override `FIRE_EXPOSURE_DATA_ROOT`; luminosity uses `/mnt/data/fire-exposure`) and log root `~/logs/fire-exposure` (override `FIRE_EXPOSURE_LOG_ROOT`); subpaths `raw`, `interim`, `curated`.
- `src/fire_exposure/landing.py`: `store_raw(dataset, as_of, name, data) -> LandedFile` writes `raw/<dataset>/<as_of>/<name>` once, through a temp file and rename, with a `.sha256` sidecar. The same bytes again return the existing file; different bytes under the same name raise `LandingConflictError`.
- Migration: `meta.fetch_log` (id, dataset, as_of, url_redacted, path, sha256, bytes, fetched_at, run_id nullable). `record_fetch(conn, ...)` inserts one row.
- `src/fire_exposure/source_register.py`: upserts one row per dataset in a `SOURCES.md` table (columns as in S02). The same input twice leaves the file byte-identical. Tests use a temp file; this story does not edit the tracked `data/SOURCES.md`.

Patterns: `~/Documents/accu-tracker/src/accu_tracker/ingest.py` (`store_snapshot`), `fetchlog.py`, `sources.py`, `config.py`; `~/Documents/geospatial-framework/src/geoframe/data.py` (`store_snapshot`).

## Acceptance Criteria

- [ ] Storing the same bytes twice returns the same path and leaves one file plus one sidecar.
- [ ] Storing different bytes under an existing name raises `LandingConflictError` and leaves the original bytes.
- [ ] The sidecar digest equals `hashlib.sha256` of the file.
- [ ] With `FIRE_EXPOSURE_DATA_ROOT` set to a temp directory, all writes land under it.
- [ ] `record_fetch` inserts a row whose `url_redacted` does not contain the key (db test).
- [ ] Upserting the same row twice leaves the register byte-identical; upserting a changed sha256 replaces only that dataset's row.
- [ ] `docs/walkthroughs/08-landing.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-c36a: raw landing, fetch log, source register

Verified against the worktree (main at ef37255): `src/fire_exposure/db.py`, `http.py` (`redact`, `MASK`), `sql/migrations/0001_base.sql`, `tests/conftest.py` (`db_dsn`, autouse for `@pytest.mark.db`) and `data/SOURCES.md` all exist as the story describes. Nothing named config, landing or source_register exists yet. Highest shipped migration is 0001, so `0801_landing.sql` sorts after it. Pattern repos at accu-tracker e4ab580 and geospatial-framework f241e1b are present.

Two findings that shape the plan:
- The tracked `data/SOURCES.md` FIRMS rows hold the URL as `` `https://.../csv/<MAP_KEY>/...` `` in backticks. `http.redact` masks any `[^/?#]+` segment after `/api/area/csv/`, so it would also mask the `<MAP_KEY>` placeholder and a naive "redact(url) == url" guard would reject the legitimate placeholder rows. The register guard therefore first replaces `<...>` placeholders with `MASK`, then compares against `redact`.
- Design section 5 (line 82) defines `as_of` as the UTC fetch timestamp `YYYYMMDDTHHMMSSZ`, and line 64 puts raw files under `raw/<dataset>/<as_of>/`. The planner brief said a plain date; that was the orchestrator's error, corrected in the Orchestrator amendment below, which overrides every `as_of` detail in Task A and Task C.

## Batch 1 (two independent tasks, no shared files)

### Task A: config, landing, migration, tests, migrate-test fix
Files: `src/fire_exposure/config.py`, `src/fire_exposure/landing.py`, `src/fire_exposure/sql/migrations/0801_landing.sql`, `tests/test_landing.py`, `tests/test_db_migrate.py`.

1. `src/fire_exposure/config.py` (adapted from accu-tracker/src/accu_tracker/config.py at e4ab580): frozen dataclass `Paths(data_root, log_root)`. `Paths.from_env(environ=None)` reads `FIRE_EXPOSURE_DATA_ROOT` and `FIRE_EXPOSURE_LOG_ROOT` (empty string counts as unset), defaults `Path.home() / "data" / "fire-exposure"` and `Path.home() / "logs" / "fire-exposure"` evaluated at call time, applies `expanduser()`. Properties `raw`, `interim`, `curated` under data_root.
2. `src/fire_exposure/sql/migrations/0801_landing.sql`: `meta.fetch_log` with `id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY`, `dataset text NOT NULL`, `as_of date NOT NULL`, `url_redacted text NOT NULL`, `path text NOT NULL`, `sha256 text NOT NULL` (64 lowercase hex check), `bytes bigint NOT NULL` (>= 0 check), `fetched_at timestamptz NOT NULL DEFAULT now()`, `run_id text NULL`; index on (dataset, as_of, fetched_at). Header comment: append only, one row per raw file.
3. `src/fire_exposure/landing.py` (provenance comments for accu-tracker ingest.py/fetchlog.py and geospatial-framework data.py store_snapshot): `LandingConflictError`; frozen `LandedFile(path, sidecar, relative_path, sha256, size, created)`; `store_raw(dataset, as_of, name, data, *, paths=None)` validating dataset and name (non-empty, no `/`, `\`, NUL, not `.`/`..`, name not ending `.sha256`), `as_of` a plain `date` (not `datetime`), writing `raw/<dataset>/<as_of ISO>/<name>` once through a same-directory temp file, fsync, `os.replace`, then the `<name>.sha256` sidecar (`<hex>  <name>\n`) the same way; identical existing bytes return the existing file (`created=False`, repairing a missing sidecar); different bytes raise `LandingConflictError` and leave the original; a sidecar that disagrees with the existing file raises `LandingConflictError`; temp files cleaned on failure. `record_fetch(conn, *, dataset, as_of, url, landed, fetched_at=None, run_id=None) -> int` inserts one `meta.fetch_log` row with `http.redact(url)`, `landed.relative_path` (posix, relative to the data root, never an absolute path), `landed.sha256`, `landed.size`, and returns the new id.
4. `tests/test_landing.py` (tmp_path and monkeypatch only; nothing under the real home):
   - `Paths` env overrides, and defaults derived from `Path.home()` (monkeypatch `HOME`).
   - same bytes twice: same path, `created` False on the second call, directory holds exactly one file and one sidecar.
   - different bytes under the same name: `LandingConflictError`, original bytes intact, no temp or extra files.
   - sidecar digest equals `hashlib.sha256` of the file and uses the `<hex>  <name>\n` format.
   - with `FIRE_EXPOSURE_DATA_ROOT` set to tmp_path every write is under it.
   - invalid dataset/name/as_of rejected (parametrised: empty, `..`, separators, datetime, `x.sha256`), and nothing written.
   - missing sidecar repaired on re-store.
   - `@pytest.mark.db`: `migrate(conn)` then `record_fetch` with a URL carrying a fake key in `/api/area/csv/<key>/`; stored `url_redacted` lacks the key and contains `***`; `path` is relative and has no home path; `run_id` is NULL by default and set when passed; two calls give two rows with increasing ids.
5. `tests/test_db_migrate.py`: import `DEFAULT_MIGRATIONS_DIR`; define `SHIPPED_VERSIONS` from `discover_migrations(DEFAULT_MIGRATIONS_DIR)`; assert it starts with 1; the two `== [1]` assertions become `== SHIPPED_VERSIONS`; the `schema_migrations` select for the 0001 digest gets `WHERE version = 1`. All other tests and assertions unchanged.

### Task B: source register and tests
Files: `src/fire_exposure/source_register.py`, `tests/test_source_register.py`.

1. `source_register.py` (provenance comment for accu-tracker/src/accu_tracker/sources.py at e4ab580): frozen `SourceRow` with fields `dataset, url, licence, attribution, crs, retrieved, sha256, redistribute_public`; `HEADER` and `SEPARATOR` constants equal to the tracked table header lines; `read_rows(path)`; `upsert(path, row) -> bool` (True when the file changed). Works on text split with `keepends=True`: finds the header line and separator, treats the contiguous `|` lines below as the table, replaces only the line whose first cell equals `row.dataset`, otherwise inserts after the last table row (adding a line ending if the last line lacks one), keeps everything else byte for byte, writes via temp file plus `os.replace` only when the new text differs. Missing file: create `# Data sources\n\n` plus header, separator and row. File without the header: `ValueError`. Cell values containing `|` or a newline: `ValueError`. URL guard: strip surrounding backticks, replace `<...>` placeholders with `MASK`, then require `http.redact(x) == x`, else `ValueError` (never echoing the URL).
2. `tests/test_source_register.py` (tmp_path only; never touches tracked `data/SOURCES.md` except reading a copy):
   - new file created with header and row.
   - same upsert twice: file byte-identical after the second.
   - appending a new dataset keeps earlier rows and trailing prose unchanged.
   - changed sha256 replaces only that dataset's row (other rows and prose byte-identical).
   - copy of the tracked `data/SOURCES.md` read into tmp: re-upserting its first parsed row leaves bytes unchanged; the `<MAP_KEY>` placeholder URL is accepted.
   - URL with a real-looking key segment, or `?key=abc` / `?map_key=abc`, is refused and the file is unchanged; the error message does not contain the key.
   - pipe or newline in a cell refused; missing header refused.
   - table at end of file without trailing newline still appends correctly.

## Batch 2

### Task C: walkthrough
File: `docs/walkthroughs/08-landing.md` with exactly H2 headings `## What changed`, `## Why`, `## How to check`, `## Likely questions`, flat factual prose, no em dashes, no absolute or home paths. Covers the files above, the date-versus-timestamp `as_of` choice, the placeholder handling in the register guard, the `test_db_migrate.py` change, and runnable checks with expected output.

## Final gate (orchestrator)
`uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `scripts/scan-identity`, `scripts/scan-history`. No pyproject, uv.lock, conftest, db.py or http.py changes; no new dependency; no network, no `op`, no live test; no task commits.

## Orchestrator amendment

`as_of` follows design section 5: `store_raw` takes a timezone-aware datetime, `format_as_of` renders it in UTC as `YYYYMMDDTHHMMSSZ`, files land at `raw/<dataset>/<stamp>/<name>`, `LandedFile` carries `dataset` and the stamp, `meta.fetch_log.as_of` is `text` with a `^[0-9]{8}T[0-9]{6}Z$` check, and `record_fetch(conn, *, url, landed, fetched_at=None, run_id=None)` takes dataset and as_of from `landed`. Naive datetimes and plain dates raise TypeError. The walkthrough describes this as the design's format, not a deviation.

## Implementation Notes

- 2026-11-20T10:02:12.367Z: Built with kit:build-flow (3 tasks, reviewed clean), committed as 3790094. as_of follows design section 5: an aware datetime rendered as the UTC stamp YYYYMMDDTHHMMSSZ (format_as_of), stored in meta.fetch_log.as_of as text with a format check; record_fetch takes dataset and as_of from LandedFile. tests/test_db_migrate.py derives SHIPPED_VERSIONS from discover_migrations, so later migrations (st-c3de's 10xx) need no edit there. data/SOURCES.md is not edited by this story. Checks: 66 passed in the three story test files, 305 in the full suite, ruff, format and mypy clean, scan-identity and scan-history 0.

## Questions
