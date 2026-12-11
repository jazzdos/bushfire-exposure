---
id: st-d8eb
title: Check the first-reported and latest views after a building version change
type: bug
priority: P3
depends_on: []
discovered_from: st-d96e
touches: [.agents/shousper-stories/config.json, docs/architecture.md, docs/method.md, docs/runbooks/restore-local.md, docs/walkthroughs/73-first-reported-views.md, docs/walkthroughs/80-story-gate-defaults.md, src/fire_exposure/sql/migrations/7301_first_reported_latest_views.sql, stories/st-191c-ship-the-off-site-sync-and-confirm-the-f.md, stories/st-9fcb-give-task-and-spike-stories-the-test-and.md, stories/st-d8eb-check-the-first-reported-and-latest-view.md, stories/st-e9eb-keep-building-version-ids-stable-across.md, tests/test_first_reported_views.py, tests/test_restore_live.py, tests/test_story_gate_defaults.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-11
parked_complexity: routine
---

## Description

Found while writing docs/method.md (st-d96e, walkthrough 69 Findings). mart.exposure_first_reported and mart.exposure_latest group by (date, profile, building version) and include every profile. osm_monthly loads a new building version on the 3rd, and the five-day lookback then recomputes recent dates under the new key from version 1, so the first-reported view can show a version 1 figure that was not reported on the day. docs/method.md gives a query for the figure reported on the day instead. st-d96e was documentation only and changed no behaviour. Whether the views should be restricted to profile default and the first building version of each date is a behaviour change for Jarrod to approve; this story first reproduces it.

## Acceptance Criteria

- [ ] A db-marked test seeds two building versions and exposure rows for the same date across the version change
- [ ] and asserts what mart.exposure_first_reported and mart.exposure_latest return for that date.
- [ ] If the test shows a figure that was not reported on the day
- [ ] the story records the result in a walkthrough and parks with the restrict-the-views option for Jarrod before any migration is written.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Verified facts (in .worktrees/st-d8eb)

- Branch holds c77cdf0: tests/test_first_reported_views.py (4 db tests pinning current behaviour, plus a walkthrough-headings test) and docs/walkthroughs/73-first-reported-views.md.
- Current views are in src/fire_exposure/sql/migrations/1801_exposure_history.sql: `SELECT h.*` from mart.exposure_history joined to a per (utc_date, filter_profile, building_version_id) min or max of version_no in mart.exposure_history_version. Nothing in SQL, src or publish depends on the two views (publish reads mart.exposure_current). Column list is `h.*` of the table, so it does not change, but the migration drops and recreates anyway.
- mart.exposure_current (1601, replaced in 1701) picks, per date, the profile `default` building version by `ORDER BY v.extract_date DESC, v.version_id DESC` over ref.building_version joined to mart.exposure_computed. mart.exposure_latest must use the same ordering over mart.exposure_history_version.
- Existing tests that stay valid: tests/test_exposure_history.py (`test_first_reported_and_latest_views`, `test_recompute_to_empty_hides_stale_rows_in_latest`, single-version tests), because they use profile default and one building version.
- Tests that a new migration breaks and that need updating: tests/test_restore_live.py line 147 `MIGRATION_COUNT = 13` (becomes 14) and line 564 `startswith("applied 7201 ")` (becomes 7301). tests/test_architecture_doc.py derives a migration inventory from the migrations directory, so docs/architecture.md needs a `7301_...` row in the migration table or that test fails. test_method_doc.py does not pin the views paragraph.

## Steps

1. Tests first (RED). Edit tests/test_first_reported_views.py:
   - Rewrite the module docstring and the three pinned tests' docstrings to say they assert the approved behaviour of migration 7301 (Jarrod approved option (a) on 2026-12-11).
   - `test_first_reported_has_a_figure_not_reported_on_the_day` becomes `test_first_reported_is_the_figure_reported_on_the_day`: after the version change, mart.exposure_first_reported for DAY and profile default returns only building version 1, version_no 1, and its figure equals the on-the-day rows (earliest computed_at header) read from mart.exposure_history. Keep the computed-at-based on-the-day derivation. This is the retained test that shows the on-the-day figure equals the view.
   - `test_latest_returns_one_set_per_building_version` becomes `test_latest_returns_only_the_newest_building_version`: mart.exposure_latest for DAY returns only v2 rows, and the figure equals mart.exposure_current for DAY.
   - `test_views_include_every_profile` becomes `test_views_return_only_profile_default`: compute default and alt, both views return only filter_profile default (alt rows exist in mart.exposure_history).
   - Add `test_latest_matches_current_for_each_date` (db): seed the fixture, compute DAY under v1, load v2 and recompute DAY, also compute a second date (DAY plus 1, adding a hotspot via eh.add_hotspot with day=that date, or reuse hotspots if the fixture allows) under v2 only; add one SP-style change for a date so a second version_no exists. For every date in mart.exposure_current, assert that (utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots) rows from mart.exposure_latest equal the same columns from mart.exposure_current. Also assert the same on a date where latest has version_no 2 within the newest building version (use the SP change pattern from tests/test_exposure_history.py `_change_to_sp`, copying it into this file or importing it if import-safe).
   - Add `test_first_reported_takes_earliest_building_version_not_lowest_id`: a date first computed under the newer-loaded version then recomputed under an older explicit version (`building_version_id=` argument) returns the earliest computed_at version, to prove the ordering is by computed_at. Skip this test only if computed_at ties inside one transaction make it flaky; if the test connection runs everything in one transaction (now() equal), say so in the report rather than weakening the migration.
   - Keep `test_single_building_version_views_agree` and the walkthrough headings test.
   Run `uv run pytest -q tests/test_first_reported_views.py` and confirm the flipped tests fail.
2. Migration (GREEN). Create src/fire_exposure/sql/migrations/7301_first_reported_latest_views.sql. Never edit 1801. Header comment explains: restricts both views to filter_profile 'default'; first_reported takes the building version of the date whose mart.exposure_history_version row has the earliest computed_at (ties broken by v.extract_date then v.version_id ascending via ref.building_version) and version_no min within that key; latest takes the newest building version by `extract_date DESC, version_id DESC` (the ordering mart.exposure_current uses) and max version_no within it; an empty newest version hides older rows as before. Body: `DROP VIEW mart.exposure_first_reported; DROP VIEW mart.exposure_latest;` then `CREATE VIEW` both with `SELECT h.*`. first_reported: `DISTINCT ON (utc_date)` over exposure_history_version filtered to profile default ordered by utc_date, computed_at, extract_date, version_id, then min version_no for that key (join history_version again or use a subquery), joined to mart.exposure_history. latest: `DISTINCT ON (utc_date)` over exposure_history_version joined to ref.building_version, profile default, ordered by utc_date, extract_date DESC, version_id DESC; join to mart.exposure_history on (utc_date, filter_profile, building_version_id) and version_no = max(version_no) of that key.
   If the equality test cannot pass for the dates mart.exposure_current returns (for example because mart.exposure_computed and history headers disagree), stop and report that as needing human input; do not bend the test.
3. Update tests/test_restore_live.py: `MIGRATION_COUNT = 13` to 14 and `applied 7201 ` to `applied 7301 `. Check for any other hardcoded latest-migration or view-definition expectation with grep (`grep -rn "7201\|MIGRATION_COUNT" tests`).
4. Docs. docs/method.md paragraph at about line 154 (the one starting `mart.exposure_first_reported shows the lowest version`): rewrite to say both views are restricted to profile default by migration `7301_first_reported_latest_views`; first_reported shows the first building version of each date (earliest computed_at) at its lowest version, which is the figure reported on the day; latest shows the newest building version at its highest version and matches mart.exposure_current; drop the workaround-query sentence. Fix the later bullet about the monthly OSM load if it implies a second version 1 is visible in first_reported. docs/architecture.md: update line 166 sentence about the two views, add a migration table row `| \`7301_first_reported_latest_views\` | Restricts \`mart.exposure_first_reported\` and \`mart.exposure_latest\` to profile \`default\` and one building version per date. |` after the 7201 row, and adjust the 1801 row wording only if it contradicts. Extend docs/walkthroughs/73-first-reported-views.md within its four H2 headings: What changed (migration, flipped tests, doc edits, restore test constants), Why (record Jarrod's approval of option (a) on 2026-12-11, remove the parked/no-migration wording), How to check (pytest command, psql query now returning one building version), Likely questions (shipping the migration to luminosity is not part of this story; applied migrations are never edited; published files unaffected).
5. Checks per task: targeted pytest files, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `scripts/scan-identity`. Full suite and `scripts/scan-identity --history` run once in final verification by the orchestrator.

## What each test proves
- first-reported test: after a building version change the view equals the figure reported on the day, for profile default only.
- latest test: the view returns only the newest building version for the date.
- equality test: mart.exposure_latest and mart.exposure_current return identical figures for every date current returns rows for, including a date with version_no 2.
- profile test: alt rows are excluded from both views while remaining in mart.exposure_history.
- existing tests/test_exposure_history.py: same-version behaviour unchanged.
- tests/test_architecture_doc.py: the doc names the new migration.

## Implementation Notes

- 2026-12-11T02:28:22.074Z: Jarrod approved option (a) on 2026-12-11 at 02:28Z: add a new migration that restricts mart.exposure_first_reported and mart.exposure_latest to filter_profile 'default'; first-reported takes the first building version of each date (earliest computed_at) and latest takes the newest building version; flip the pinned characterisation tests on purpose; update the docs/method.md paragraph. Addition approved with it: a db-marked test that mart.exposure_latest returns the same figures as mart.exposure_current for each date. Applied migrations are never edited.
- 2026-12-11T03:08:53.741Z: Lease heartbeat: st-d8eb work running in the orchestrator session.
- 2026-12-11T03:31:35.676Z: Built by build-flow wf_8c0467be-991, committed f51a665 on top of the rebased repro commit c77cdf0. Final verification: pytest 1777 passed, 1 skipped, 3 deselected (includes the db-marked tests/test_restore_live.py); ruff check, ruff format --check and mypy clean. scripts/scan-identity on the tree prints nothing. Migration 7301_first_reported_latest_views makes both views read ref.building_version, so a restore without ref now tolerates 6 ref-dependent objects instead of 4; docs/runbooks/restore-local.md and tests/test_restore_live.py say so. scripts/scan-identity --history prints one line, from main commit ff4ea26 (a board update that holds this story's first recorded plan with an absolute worktree path), not from this branch's commits. The plan was re-recorded with a relative path and the history rewrite is filed as exclusive story st-9c33 under Jarrod's standing st-5344 answer; it can run once no story is in progress.
- 2026-12-11T03:48:54.061Z: Lease heartbeat: st-d8eb work running in the orchestrator session.

## Questions

- 2026-12-10T12:59:39.993Z: The test confirms the anomaly. After building version 2 loads and 2026-01-15 is recomputed, mart.exposure_first_reported for that date returns both the version 1 rows reported on the day (8 rows, 11 buildings) and version 2 rows computed later (3 rows, 3 buildings), each at version_no 1; mart.exposure_latest returns the same 11 rows; both views span every filter profile; mart.exposure_current returns only version 2. Test and walkthrough 73 are committed on story/st-d8eb (03d6d67), not merged. Options: (a) approve a new migration restricting both views to filter_profile 'default', with first-reported taking the first building version of each date (earliest computed_at) and latest taking the newest building version, and the pinned tests flipped on purpose; (b) keep the views as they are and close the story with the characterisation test and walkthrough, leaving the docs/method.md on-the-day query as the documented way; (c) something else.
