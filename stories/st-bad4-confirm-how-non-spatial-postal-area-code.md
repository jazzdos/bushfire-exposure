---
id: st-bad4
title: Confirm how non-spatial Postal Area codes reach the published files
type: bug
priority: P3
depends_on: []
discovered_from: st-d96e
touches: [AGENTS.md, README.md, docs/method.md, docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/71-readme-refresh.md, docs/walkthroughs/74-poa-nonspatial.md, stories/st-32a0-refresh-the-readme-and-mark-the-2026-11.md, stories/st-35df-update-the-agents-md-board-convention-th.md, stories/st-bad4-confirm-how-non-spatial-postal-area-code.md, stories/st-d8eb-check-the-first-reported-and-latest-view.md, tests/test_poa_nonspatial.py, tests/test_readme_links.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

Found while writing docs/method.md (st-d96e, walkthrough 69 Findings). ref.mesh_block.poa_code_2021 can hold a non-spatial code such as 9797 with no row in ref.postal_area (comment in src/fire_exposure/sql/migrations/1301_abs_reference.sql; the 2026-11-22 load skipped 9494 and 9797). Nothing in src/fire_exposure/sql/transforms/exposure_daily.sql or the mart schema excludes such a code, so an exposure row for it would reach mart.exposure_daily and the CSV files, and src/fire_exposure/publish/sql/poa_features.sql would give it a feature with a null geometry in data/exposure_latest.geojson. st-d96e was documentation only with no database access, so this was described in Known limits as what the code allows and not confirmed. Whether to exclude, label or keep such rows is Jarrod's choice once the behaviour is confirmed; this story confirms and records it.

## Acceptance Criteria

- [ ] A db-marked test seeds a mesh block whose poa_code_2021 has no ref.postal_area row
- [ ] runs the exposure transform and the site build
- [ ] and asserts what reaches mart.exposure_daily
- [ ] the CSV files and data/exposure_latest.geojson.
- [ ] docs/method.md Known limits states the confirmed behaviour with the test path
- [ ] and the walkthrough lists the exclude
- [ ] label or keep options for Jarrod.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Verified against the worktree (.worktrees/st-bad4, branch story/st-bad4)

- docs/method.md exists (st-d96e merged). Its Known limits bullet "Postal Areas without a boundary" (line ~204) currently ends "The repository records no mart row with such a code, so this describes what the code allows."
- Walkthroughs run to 72 on this branch. 73 is claimed by st-d8eb (unmerged), so this story uses **74** (`docs/walkthroughs/74-poa-nonspatial.md`).
- A throwaway probe (written, run and deleted during planning) CONFIRMED the behaviour on the Colima test DB (`scripts/db-up` container is up). With the hand fixture plus postal areas 6001-6003, plus mesh block `50000000009` (poa_code_2021 `9797`, no ref.postal_area row, dwellings 4, geom `square(X0, Y0+500, 400)`) and one building `osm_id 7` at `point(X0, Y0+500)` in that mesh block:
  - mart.exposure_daily gets 9797 rows at radii 1000, 5000, 10000, each buildings_exposed 1, hotspots 1, abs_dwellings_exposed 4.0, osm_buildings_per_dwelling 0.25.
  - data/exposure_latest.csv and data/history/2026-01-15.csv carry the same three rows.
  - data/exposure_latest.geojson has three 9797 features whose `geometry` is null; the 6001/6002/6003 features have geometry.
  - data/postal_areas.geojson holds only 6001, 6002, 6003.
  - The 6001/6002/6003 rows are unchanged from the hand fixture: 6001 (1000,1,1) (5000,2,1) (10000,3,2); 6002 (1000,1,1) (5000,1,1) (10000,1,1); 6003 (5000,1,1) (10000,1,1).
- Existing `test_exposure_geojson_null_geometry_without_postal_area` in tests/test_publish.py covers a deleted postal area only at the publish step; the new test covers the full path from a mesh block that never had a postal_area row.

## Steps

1. **Test** `tests/test_poa_nonspatial.py` (module docstring, `@pytest.mark.db`, own `conn` fixture copied from tests/test_publish.py; import `add_postal_areas`, `parse_csv`, `csv_properties` from `test_publish` and `exposure_helpers as eh`). Seed: `add_postal_areas`, `eh.seed_hand_fixture`, the 9797 mesh block and building above, `eh.mark_loaded`, `compute_exposure(conn, eh.start_run(conn), eh.DAY, building_version_id=fixture.version_id)`, then `build_files(conn)`. Assertions:
   - precondition: `SELECT count(*) FROM ref.postal_area WHERE poa_code_2021='9797'` is 0 and the mesh block row exists;
   - mart.exposure_daily: the 9797 rows equal the three values above; the set of poa codes is {6001,6002,6003,9797}; the 6001-6003 rows equal the hand-fixture values listed above; mart.exposure_current also holds the 9797 rows;
   - CSV: data/exposure_latest.csv and data/history/2026-01-15.csv each hold exactly the three 9797 rows with those values and equal mart.exposure_current row for row;
   - GeoJSON: three 9797 features in data/exposure_latest.geojson, `geometry is None`, `properties == csv_properties(csv row)`; every other feature has a non-null geometry; data/postal_areas.geojson codes == {6001,6002,6003}.
   Proves: such a code is not excluded anywhere between the transform and the site build, and appears as a null-geometry feature.
2. **Docs** (after step 1 passes):
   - Edit `docs/method.md` Known limits "Postal Areas without a boundary": replace the last sentence with the confirmed behaviour and cite `tests/test_poa_nonspatial.py`. State that the test seeds a mesh block with poa_code_2021 9797 and no ref.postal_area row, and that such a code reaches mart.exposure_daily, mart.exposure_current, both CSV files and a null-geometry feature in data/exposure_latest.geojson, and is absent from data/postal_areas.geojson. Note the seeded test is a fixture, so no real mart row with 9494 or 9797 is recorded; keep that fact honest (whether the live mesh blocks carry those codes is not established by this story). No em dashes; do not add new `schema.name` references that no migration creates.
   - New `docs/walkthroughs/74-poa-nonspatial.md` with H2 sections What changed, Why, How to check, Likely questions (same style as 72-meta-append-only.md). What changed lists the test, the method.md edit and this file, and says no src/ change. Why records the confirmed behaviour. Include a "Options for Jarrod" list: exclude (drop rows with no ref.postal_area row, e.g. in exposure_daily.sql or the publish SQL, and count them in meta.run counts like unassigned), label (keep the rows and add a marker or name in the CSV/GeoJSON, or publish a flag), keep (leave as is and document it). Say the choice is Jarrod's and no code is changed. How to check: `uv run pytest -q tests/test_poa_nonspatial.py tests/test_method_doc.py`.
   - Do not edit walkthrough 69 (older record).
3. **Gates**: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` and `scripts/scan-identity --history` must print nothing.

## Implementation Notes

## Questions
