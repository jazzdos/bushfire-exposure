---
id: st-c3de
title: Replace hotspot slices in one transaction
type: feature
epic: st-dde4
priority: P1
complexity: hard
depends_on: [st-3b45, st-5d9c]
touches: [src/fire_exposure/load/**, src/fire_exposure/sql/migrations/10*, tests/test_load_hotspots.py, docs/walkthroughs/10-slice-replace.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

- 2026-11-20T10:04:00.187Z: Not ready while st-c36a is in review: the CLI treats migrations/08* and migrations/10* as overlapping. That block is useful: cut from a main without st-c36a, a 10xx migration would fail tests/test_db_migrate.py, which pins migrate(conn) == [1]. Claim this after st-c36a merges; test_db_migrate then derives SHIPPED_VERSIONS from discover_migrations and needs no edit here.

## Questions
