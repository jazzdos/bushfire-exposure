---
id: st-e4bd
title: Keep FIRMS brightness temperatures on hotspot rows
type: feature
epic: st-dde4
priority: P2
depends_on: [st-c3de]
discovered_from: st-c3de
touches: [src/fire_exposure/sources/firms_parse.py, src/fire_exposure/load/hotspots.py, src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql, tests/test_firms_parse.py, tests/test_load_hotspots.py, docs/walkthroughs/38-hotspot-brightness.md, docs/plans/2026-11-20-story-refs.md]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
---

## Description

Design section 5 says core.hotspot keeps the raw FIRMS columns. st-c3de (S10) stored every raw column except the brightness temperatures, because Hotspot in src/fire_exposure/sources/firms_parse.py reads them only for the header check. Jarrod reviewed this gap at the S10 walkthrough on 2026-11-21 and asked for this story. Planning ref S38.
- Parser: Hotspot gains bright_ti4, bright_ti5, brightness and bright_t31, each float | None, in kelvin as FIRMS gives them. VIIRS rows fill bright_ti4 and bright_ti5 and leave the MODIS pair None; MODIS rows fill brightness and bright_t31 and leave the VIIRS pair None. Values parse with _parse_float, so a bad cell raises FirmsRowError naming the line and column. The hotspot_id inputs do not change.
- Migration src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql adds the four columns to core.hotspot as nullable double precision (the type of frp), plus a CHECK that a row never carries a value in both the VIIRS pair and the MODIS pair. 1001_hotspot.sql is applied and is not edited.
- Loader: copy_rows in src/fire_exposure/load/hotspots.py stages and inserts the four columns. Duplicate detection already compares every Hotspot field, so it covers the new ones.
- Add the S38 row to docs/plans/2026-11-20-story-refs.md and write docs/walkthroughs/38-hotspot-brightness.md.

## Acceptance Criteria

- [ ] Parsing the VIIRS NRT and VIIRS SP fixtures gives bright_ti4 and bright_ti5 equal to the CSV values and None for brightness and bright_t31; the MODIS SP fixture gives the reverse.
- [ ] A non-numeric bright_ti4 cell raises FirmsRowError naming the line and bright_ti4.
- [ ] The pinned hotspot_id tests in tests/test_firms_parse.py pass unchanged.
- [ ] After replace_slice
- [ ] core.hotspot holds the four brightness values for one VIIRS slice and one MODIS slice
- [ ] equal to the parsed rows (db test).
- [ ] Loading the same body twice leaves the md5(string_agg(h::text
- [ ] '|' ORDER BY hotspot_id)) checksum over core.hotspot unchanged with the new columns present (db test).
- [ ] Two rows with the same hotspot_id that differ only in bright_ti4 raise DuplicateHotspotError naming bright_ti4.
- [ ] An INSERT into core.hotspot with a value in both bright_ti4 and brightness fails with a check violation (db test).
- [ ] Migrations apply from empty with 3801 after 1001
- [ ] and 1001_hotspot.sql is byte-identical to main.
- [ ] docs/plans/2026-11-20-story-refs.md has an S38 row for this story
- [ ] and docs/walkthroughs/38-hotspot-brightness.md exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
