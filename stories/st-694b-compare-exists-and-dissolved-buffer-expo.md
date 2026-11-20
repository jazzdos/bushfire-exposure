---
id: st-694b
title: Compare EXISTS and dissolved-buffer exposure queries
type: spike
epic: st-bbd0
priority: P2
depends_on: [st-83f8]
touches: [docs/research/**, docs/walkthroughs/20-query-plans.md]
exclusive: false
gates: [test, lint]
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 6 (Exposure definition, last bullet). Needs full WA data, so it runs read-only against the `exposure` database on luminosity after S25.

Pick a loaded date with at least 200 WA hotspots. Run `EXPLAIN (ANALYZE, BUFFERS)` three times warm for the S16 form (`EXISTS` with `ST_DWithin`) and for a dissolved form (per radius, `ST_Union` of `ST_Buffer` around the day's hotspots, optionally `ST_Subdivide`, then `ST_Intersects` with buildings). Confirm both give identical counts. Write `docs/research/YYYY-MM-DD-exposure-query-plans.md` with both plans, the timings, the date and hotspot count used, and the chosen form. The faster form by median warm time is kept (design section 6); if that is the dissolved form, file a follow-up story with `story create --discovered-from` to switch. Reach the database with `docker -H ssh://luminosity exec -T fire-exposure-postgis-1 psql -U postgres exposure` (no port is published).

## Acceptance Criteria

- [ ] The research note exists with both plans, three timings per form, and the date and hotspot count used.
- [ ] The note includes a diff query showing zero differing rows between the two forms for every Postal Area and radius on that date.
- [ ] The note names the chosen form; if it is not the S16 form, it cites the follow-up story id.
- [ ] `docs/walkthroughs/20-query-plans.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
