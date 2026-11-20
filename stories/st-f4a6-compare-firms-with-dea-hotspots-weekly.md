---
id: st-f4a6
title: Compare FIRMS with DEA Hotspots weekly
type: feature
epic: st-074d
priority: P2
depends_on: [st-47d3, st-b2da]
touches: [src/fire_exposure/sources/dea.py, src/fire_exposure/verify.py, src/fire_exposure/sql/migrations/30*, src/fire_exposure/checks.toml, src/fire_exposure/orchestration/**, src/fire_exposure/cli/verify_dea.py, data/SOURCES.md, tests/test_dea_verify.py, tests/fixtures/dea/**, docs/walkthroughs/30-dea-verify.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 7 (Weekly check against DEA Hotspots).

- `src/fire_exposure/sources/dea.py`: DEA Hotspots WFS `https://hotspots.dea.ga.gov.au/geoserver/public/wfs`, layer `public:hotspots`, GeoJSON output, paged with `count` and `startIndex` (WA had 32,744 detections across all products in two days in November 2026). CQL filter: `BBOX(geometry,<w>,<s>,<e>,<n>,'EPSG:4326')` (the trailing CRS is required: without it the same query returned 0 rows on 2026-11-20), `datetime` in the window, `product = 'AFIMG'` (VIIRS 375 m, the FIRMS-comparable product; DEA also serves `AFMOD` 750 m, `LANDGATE VIIRS` and Himawari `BRIGHT AHI`), and `satellite IN ('NOAA 20', 'NOAA 21')`, mapped from FIRMS `N20` and `N21`. Pattern: `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/dea_hotspots.py`. Responses land as raw files.
- Migration: `meta.verify` (run_id, window_start, window_end, sensor, firms_count, dea_count, matched, match_rate, outcome pass/advisory/missed).
- Matching in SQL: a FIRMS VIIRS detection matches a DEA detection from the same satellite within 1 km and 30 minutes.
- Outcome: pass at a match rate of 0.9 or more, advisory below (initial threshold in `checks.toml`). A run that cannot fetch its window writes `missed`. DEA's WFS returned detections from June 2025 on 2026-11-20, so each run also re-checks any `missed` window from the previous 8 weeks; `meta.verify` stays append-only and the newest row for a window wins.
- Dagster weekly job (Mondays 03:13 UTC) and `fire-exposure verify-dea`. Record the DEA Hotspots licence in `data/SOURCES.md`.

## Acceptance Criteria

- [ ] A fixture WFS response and fixture FIRMS rows give the hand-computed matched count and match rate (db test).
- [ ] A FIRMS detection 1.2 km or 31 minutes from its DEA pair does not match (db test).
- [ ] A fetch failure writes a `missed` row and the command exits with the advisory code (db test).
- [ ] After a `missed` row for last week, a run with a working fake WFS writes a new row for that window as well as for the current week (db test).
- [ ] A fake WFS serving two pages is read to the end, and the request's CQL contains `'EPSG:4326'` and `product = 'AFIMG'`.
- [ ] A test shows the weekly schedule fires on Mondays at 03:13 UTC.
- [ ] `docs/walkthroughs/30-dea-verify.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
