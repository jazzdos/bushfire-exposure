---
id: st-12b3
title: Finish the README for the public repo
type: chore
epic: st-7a46
priority: P2
depends_on: [st-694b, st-dcd8, st-bd54]
touches: [README.md, docs/images/live-site.png, docs/walkthroughs/35-readme.md, tests/test_readme_links.py, tests/test_readme_walkthrough.py]
exclusive: false
created: 2026-11-20
updated: 2026-12-07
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

## Verified state (worktree .worktrees/st-12b3, branch based on main b4332c4)

- Prerequisites are all merged: `fire-exposure demo` (src/fire_exposure/cli/demo.py, src/fire_exposure/demo.py, fixture `tests/fixtures/golden_wooroloo/`), `scripts/db-up`, the query-plan notes `docs/research/2026-11-23-exposure-query-plans.md` (S20/st-694b) and `docs/research/2026-11-28-exposure-join-order.md` (st-845d), the site (live at https://dezbazxl8aqhc.cloudfront.net/, publisher in src/fire_exposure/publish/), ADRs 0001 to 0004 in `docs/decisions/`, `data/SOURCES.md` (DEA row now CC BY 4.0, confirmed 2026-11-22).
- Current `README.md` is the M0 stub (What, Why, Status, How to run so far, Licence with a source-licence table). It is replaced wholesale.
- Not present yet: `docs/images/`, `tests/test_readme_links.py`, `docs/walkthroughs/35-readme.md` (35 is free; 36 exists).
- No README test exists today. Walkthrough tests follow the pattern in `tests/test_emergency_wa_walkthrough.py` (title line, no em dash, no 12-digit number, no IPv4, four H2 headings in order).
- Spec wrinkle handled in the plan: the S20 plan is the 2026-11-23 note, and production later changed (st-845d moved the mesh_block join after DISTINCT). The README excerpts the S20 plan as the story says and states the later change with a link to the 2026-11-28 note.
- Spec wrinkle: the demo prints `database demo on 127.0.0.1:55432` as its last line. scan-identity allowlists the exact loopback literal, but the existing walkthrough tests reject any IPv4, so the new walkthrough test exempts 127.0.0.1 only.
- Tracked-file tests use `git ls-files`, so new files must be `git add`ed (staged, not committed) before the tests can pass. Agents do not commit.

## Steps

### Batch 1 (independent inputs)
1. Screenshot of the live site to `docs/images/live-site.png` (browser tools, 1280x800, map rendered, hotspot layers and legend visible, Emergency WA notice in header), compressed under 500 KB (pngquant, else sips to JPEG and rename the file/links consistently). `git add` it. Proves AC "screenshot tracked and under 500 KB" (asserted by test in step 4).

### Batch 2 (README, test-first)
2. Write `tests/test_readme_links.py` first (red): parse README for markdown links and images, ignore http(s), mailto and pure `#` anchors, strip fragments and query, resolve relative to the README directory, and assert each is in `git ls-files`; also assert the eight required H2 headings exist, a fenced `mermaid` block exists, the words `geolocation error` appear, the screenshot is tracked and under 500 KB, no em dash, no 12-digit number, no IPv4 other than 127.0.0.1, no `/Users/` path, and that the README links to all four ADR files. Proves every acceptance criterion except the walkthrough and the live run.
3. Rewrite `README.md` (green) with H2 sections in this order: What and why; Data sources and licences; Architecture (mermaid); Exposure method and limits; Run it locally (with an H3 "Live data (optional)"); Query plan; Map; Decisions; Licence. Content sourced from the design doc, `data/SOURCES.md`, ADR 0003, and the research notes.

### Batch 3 (verification and walkthrough)
4. From a fresh clone of the worktree HEAD plus staged changes (or a fresh clone with the README commands applied), with Colima up and `FIRMS_MAP_KEY` unset, run the README "Run it locally" commands in order, capture the output.
5. Write `docs/walkthroughs/35-readme.md` with the four H2 headings, including the captured output, and `tests/test_readme_walkthrough.py` checking the headings, title, no em dash, no 12-digit number, and no IPv4 other than 127.0.0.1.
6. Run the gates: targeted tests, ruff, mypy, scan-identity, then one full `uv run pytest -q` (about 30 minutes; if it stalls, record which test before killing it and rerun once).

## Implementation Notes

- 2026-12-07T16:47:32.002Z: lease heartbeat 2026-12-07T16:47Z: work in progress
- 2026-12-07T17:27:32.270Z: lease heartbeat 2026-12-07T17:27Z: work in progress
- 2026-12-07T17:35:07.243Z: Build done and committed as 8009144 on story/st-12b3. README rewritten with the nine sections; docs/images/live-site.png 174 KB (UTC day 2026-12-06; the Emergency WA notice is below the fold at 1280x800). Fresh clone ran uv sync, scripts/db-up and fire-exposure demo with FIRMS_MAP_KEY unset. Sensor dates checked against the design doc; alerts against orchestration/alerts.py. Build verification: 1352 passed, 1 skipped, 3 deselected; ruff, format and mypy clean; scan-identity silent. Running story done.

## Questions
