---
id: st-694b
title: Compare EXISTS and dissolved-buffer exposure queries
type: spike
epic: st-bbd0
priority: P2
depends_on: [st-83f8, st-38b3]
touches: [docs/research/2026-11-23-exposure-query-plans.md, docs/walkthroughs/20-query-plans.md]
exclusive: false
gates: [test, lint]
created: 2026-11-20
updated: 2026-11-23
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

## Verified against the worktree (`.worktrees/st-694b`, main at ec6ca54)

- `src/fire_exposure/sql/transforms/exposure_daily.sql` is the st-38b3 production form: `passing` (NOT MATERIALIZED), `version_building`, `passing_set` and `nearby` (MATERIALIZED), `exposed` (DISTINCT over `nearby`), `hit`, `buffer_union` + `abs_exposed` (dwellings), `counted`, final SELECT with columns poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling. Named parameters: radii, utc_date, viirs_confidence, modis_min_confidence_pct, sp_excluded_types, apply_static_mask, building_version_id.
- Default profile in `src/fire_exposure/profiles.toml`: radii 1000, 5000, 10000; VIIRS classes n, h; MODIS minimum 30; excluded SP types 1 and 3; apply_static_mask true. The building version is `current_building_version` in `src/fire_exposure/exposure.py` (newest `ref.building_version` with `row_count IS NOT NULL`, ordered by extract_date then version_id).
- `docs/research/` holds only `.gitkeep`. `docs/walkthroughs/` has 45 and 46 as style models; `docs/plans/2026-11-20-story-refs.md` already has the S20 row (st-694b). Nothing to add there.
- Walkthrough heading tests exist only per named walkthrough (`tests/test_checks.py::_assert_walkthrough_headings`, and a few other files for their own walkthroughs). No test iterates every walkthrough, so no test is added; this is a spike with no change under `src/`, no migration, no new test. Batch 2 checks the four H2 headings and the no-em-dash rule with a one-off shell check instead.
- Design doc (Exposure definition, last bullet) already describes the comparison and already says the result goes in `docs/research/`; no design edit is needed.

## Decisions in the plan

- What is compared. The dissolved form can only produce a building count per (Postal Area, radius). It cannot produce `hotspots` (distinct hotspots within r of a counted building), and the dwellings figure comes from `buffer_union`/`abs_exposed`, which is the same dissolved-buffer idea already shared by both forms. So the timed comparison is the buildings-exposed part: production `passing_set` + `nearby` + `exposed` against the dissolved CTEs, both ending in `(poa_code_2021, radius_m, buildings_exposed)`. The diff compares buildings_exposed for every Postal Area and radius. One extra set of three EXPLAIN runs of the full production SELECT is recorded as a reference against the st-38b3 figures (10.94 s for 2021-02-02); it does not decide the winner. The note states this scope explicitly.
- Equivalence trap. ST_Buffer builds an inscribed polygon, so ST_Intersects with it can miss a building lying in the sliver between the polygon and the true circle that ST_DWithin accepts. Batch 1 uses a ladder of `quad_segs` (8, 32, 128, 256) and runs the diff at each, using the smallest value that gives zero differing rows. If none does, it stops and reports the residual (row counts and example rows), rather than loosening the comparison or adding an ST_DWithin recheck.
- Dissolved variants: (A) per radius `ST_UnaryUnion(ST_Collect(ST_Buffer(...)))` intersected with buildings, (B) the same with `ST_Subdivide` of the union before the intersect. Both are timed; the faster by median is "the dissolved form" for the decision.
- Two batches, as the orchestrator asked. Batch 1 measures on luminosity, read-only, and writes no tracked file; it returns the full report. The orchestrator files the follow-up story if the dissolved form wins, then runs batch 2 with the report and the story id appended. Batch 2 writes `docs/research/2026-11-23-exposure-query-plans.md` and `docs/walkthroughs/20-query-plans.md` and runs the gates.

## Steps

1. Batch 1, task b1-measure: check the time window and that Dagster and postgres are idle, choose the date (2021-02-02 if it has at least 200 raw WA hotspots and the live passing count is at least 200), bind the default-profile parameters as literals, build the production and dissolved read statements in a temp directory, warm each once, run `EXPLAIN (ANALYZE, BUFFERS)` three times each, run the diff, and return a report (figures, full plan texts, diff result, winner). Proves: both forms give identical buildings_exposed per Postal Area and radius, and which is faster by median warm time.
2. Orchestrator: if the dissolved form won, file the follow-up with `story create --discovered-from st-694b`.
3. Batch 2, task b2-write: write the research note and walkthrough 20 from the batch 1 report, run the gates. Proves: the note has both plans, three timings per form, date and hotspot count, the diff query with zero differing rows, the chosen form and (if applicable) the follow-up id; walkthrough 20 has the four headings; no identity leak (`scripts/scan-identity` prints exactly the 6 existing lines), and the repo gates still pass.

## Implementation Notes

- 2026-11-22T16:46:32.975Z: Scope change from st-38b3 (2026-11-23). The production exposure form is no longer the S16 EXISTS semi-join. st-38b3 replaced it with MATERIALIZED passing_set and nearby CTEs: each passing hotspot and radius probes the building partition GiST index, and exposed counts DISTINCT (radius, building) over those matches. Where this story says 'the S16 form (EXISTS with ST_DWithin)', read 'the production form in exposure_daily.sql at the time of the comparison (DISTINCT over building-GiST matches, st-38b3)'. Benchmark that against the dissolved-buffer form; the third AC's 'S16 form' means the same production form. The design doc (Exposure definition, last bullet) was updated to match. The title and the S20 row in docs/plans/2026-11-20-story-refs.md keep the old wording because the CLI cannot retitle a story. Timing reference from st-38b3 on luminosity, EXPLAIN (ANALYZE) of the new form: 2021-02-02 (518 passing) median 10.94 s; 2026-11-17 (4357 passing) 5.44 s.
- 2026-11-23T14:15:41.032Z: Work in progress (orchestrator heartbeat 14:15Z).
- 2026-11-23T14:56:03.508Z: Work in progress (orchestrator heartbeat 14:56Z).

## Questions
