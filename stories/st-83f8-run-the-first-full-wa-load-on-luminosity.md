---
id: st-83f8
title: Run the first full WA load on luminosity
type: chore
epic: st-06c6
priority: P1
depends_on: [st-66d1, st-d6af]
touches: [docs/ops-log.md, data/SOURCES.md, docs/walkthroughs/25-first-load.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
---
## Description

Ends M2 and M4 with real data. On luminosity, through the deployed stack: `ref fetch-abs` and `ref load-abs`, then `ref fetch-osm` and `ref load-osm` (print the estimates first; the extract is about 1 GB, stored under `/mnt/data`), then turn on `daily_refresh` and materialize the 5 latest partitions. Record row counts, timings, disk use and peak `docker stats` memory per service in `docs/ops-log.md`; if a service peaked above 80% of its `mem_limit`, file a discovered-work story to raise it. Fill sha256 and retrieved dates in `data/SOURCES.md`. Database access as in epic E4.

## Acceptance Criteria

- [ ] `ref.mesh_block` holds as many rows as the WA mesh blocks in the ABS file; both numbers are in the ops-log entry.
- [ ] `ref.postal_area` and `ref.building_current` row counts are recorded, plus the share of buildings with NULL `mb_code_2021`; if that share is above 1%, a discovered-work story is filed.
- [ ] `mart.exposure_daily` has rows for each of the 5 latest dates, and `fire-exposure check` exits 0 or 4 for each.
- [ ] `daily_refresh` is running in Dagster and its next tick time is recorded.
- [ ] The ABS and OSM rows in `data/SOURCES.md` have sha256 and retrieved dates.
- [ ] `docs/walkthroughs/25-first-load.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
