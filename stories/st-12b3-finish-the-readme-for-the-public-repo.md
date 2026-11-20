---
id: st-12b3
title: Finish the README for the public repo
type: chore
epic: st-7a46
priority: P2
depends_on: [st-694b, st-dcd8, st-bd54]
touches: [README.md, docs/images/**, tests/test_readme_links.py, docs/walkthroughs/35-readme.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 3 (item 7). README H2 sections: What and why; Data sources and licences; Architecture (a Mermaid diagram: FIRMS, ABS and OSM to landing, PostGIS `core` and `ref`, `mart`, the site, with Dagster around it); Exposure method and limits (EPSG:9473 scale error of 0.9% at Perth and up to 1.4% at the northern edge of WA, about 140 m at 10 km; the sensor mix changes over time, since S-NPP stopped on 2026-11-02 and Terra MODIS stops on 2026-12-01, so the 2020-21 season and current days are not counted by the same sensors; the radius includes geolocation error, since a VIIRS pixel is 375 m and a MODIS pixel 1 km across, so a hotspot point is not the fire's exact position; Postal Areas approximate postcodes, OSM coverage in rural WA, the ratio is not completeness, past seasons use current buildings); Run it locally (`scripts/db-up` then `fire-exposure demo`, from the S29 golden fixture with no network or MAP_KEY), followed by an optional subsection for live data (MAP_KEY, `migrate`, `hotspots`, reference loads on a machine with space for the 1 GB extract); Query plan (the `EXPLAIN ANALYZE` excerpt from S20); Map (a screenshot of the live site); Decisions (links to the ADRs).

## Acceptance Criteria

- [ ] README has an H2 heading for each listed section.
- [ ] README contains a fenced `mermaid` block.
- [ ] `tests/test_readme_links.py` asserts every relative link in README resolves to a tracked file.
- [ ] The "Run it locally" commands run in order from a fresh clone with Colima up and no `FIRMS_MAP_KEY` set; the output is in the walkthrough.
- [ ] README contains the words `geolocation error`.
- [ ] The screenshot is tracked and under 500 KB.
- [ ] `docs/walkthroughs/35-readme.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
