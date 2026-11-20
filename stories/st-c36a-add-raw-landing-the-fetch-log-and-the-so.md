---
id: st-c36a
title: "Add raw landing, the fetch log and the source register"
type: feature
epic: st-dde4
priority: P1
depends_on: [st-3b45]
touches: [src/fire_exposure/config.py, src/fire_exposure/landing.py, src/fire_exposure/source_register.py, src/fire_exposure/sql/migrations/08*, tests/test_landing.py, tests/test_source_register.py, docs/walkthroughs/08-landing.md]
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

## Implementation Notes

## Questions
