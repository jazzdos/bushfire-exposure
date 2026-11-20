---
id: st-dde4
title: FIRMS hotspots (M1)
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Milestone M1: NASA FIRMS hotspots for WA into `core.hotspot`, CLI only. Design sections 4 (`sources/firms.py`), 5 (re-run rules) and 7 (fetch errors).

Facts below were checked against FIRMS on 2026-11-20 (design section 14).

- Area API: `https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/<SOURCE>/<west,south,east,north>/<DAY_RANGE>[/<YYYY-MM-DD>]`. DAY_RANGE is 1 to 5 and the window is DATE to DATE + DAY_RANGE - 1, in UTC dates. The server does not reject 0, negative or fractional DAY_RANGE with a range error, so validate locally.
- Limit: 5000 transactions per 10 minutes per key, weighted. FIRMS's cost is ceil(width/60) × ceil(height/60) × (2 for VIIRS, 0.5 otherwise) × DAY_RANGE, rounded up. The WA bbox is one 60° cell, so one VIIRS day costs 2 and one MODIS day costs 1. Usage: `/mapserver/mapkey_status/?MAP_KEY=`.
- Errors observed with a dummy key: area API HTTP 400 text/plain `Invalid MAP_KEY.`; data_availability HTTP 401 with the same text; `Invalid day range. Expects [1..5].`; `Invalid source.`. The rate-limit body has not been observed. Older notes (env-health) say errors come as HTTP 200, so the CSV header is still checked on every 200 body.
- `/api/data_availability/csv/<MAP_KEY>/ALL` returns `data_id,min_date,max_date` (UTC) and costs 5 transactions. It includes undocumented rows (GOES_NRT, BA_MODIS, BA_VIIRS), so look rows up by `data_id`; a missing row means no coverage. Source names are uppercase.
- SP is a separate `*_SP` source, built from monthly files, and lags 2 to 5 months (FIRMS pages disagree; NOAA-20 and NOAA-21 SP ended at 2026-07-31 on 2026-11-20). Nothing replaces NRT on FIRMS's side; the pipeline requests SP itself (S36).
- SP rows add `type` (0 vegetation fire, 1 volcano, 2 other static land source, 3 offshore or water). NRT rows have no `type`. Area API headers have `instrument`; FIRMS's public 24h CSVs do not. Parse by header name, never by position.
- Sensors and ranges: VIIRS S-NPP SP 2012-01-20 to 2026-11-02 (FIRMS stopped S-NPP on 2026-11-02, so no new NRT); VIIRS NOAA-20 SP from 2018-04-01; VIIRS NOAA-21 SP from 2023-03-01; MODIS (Terra and Aqua until Terra stops on 2026-12-01, Aqua only after). The daily run uses NOAA-20, NOAA-21 and MODIS.
- Reference code (patterns only): `~/Documents/env-health/dataplatform/adapters/firms.py`. Constants, parsing and `hotspot_id`: `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/firms.py` and `src/bushfire/detect/schema.py:111-126`. The archived `drop_duplicates(keep="first")` meant SP never replaced NRT; do not repeat it.
- The MAP_KEY comes from `FIRMS_MAP_KEY` (populated by `op run`, human step H2). Tests use a dummy key.

Board conventions are in epic E0 and, once S02 lands, in AGENTS.md.

## Implementation Plan

## Implementation Notes

## Questions
