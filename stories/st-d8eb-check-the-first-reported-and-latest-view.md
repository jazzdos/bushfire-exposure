---
id: st-d8eb
title: Check the first-reported and latest views after a building version change
type: bug
priority: P3
depends_on: []
discovered_from: st-d96e
touches: [tests/test_first_reported_views.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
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

# st-d8eb plan: reproduce the first-reported and latest view behaviour across a building version change

Verified in .worktrees/st-d8eb (branch story/st-d8eb, based on main 4d3d612).

## Verified against the worktree

- `src/fire_exposure/sql/migrations/1801_exposure_history.sql` defines `mart.exposure_first_reported` (min `version_no`) and `mart.exposure_latest` (max `version_no`). Both group `mart.exposure_history_version` by `(utc_date, filter_profile, building_version_id)`, with no filter on profile or building version. This matches the story.
- `compute_exposure` (`src/fire_exposure/exposure.py`) defaults `building_version_id` to `current_building_version()`, the newest loaded version by `extract_date DESC, version_id DESC`. After a second version is loaded, a recompute of an old date writes key `(date, default, v2)` at `version_no` 1. So the story's mechanism holds: the date then has two `version_no` 1 sets, one per building version.
- `tests/exposure_helpers.py` has everything needed: `seed_hand_fixture` (v1, six buildings, three hotspots, DAY 2026-01-15), `add_building_version`, `add_building`, `mark_loaded`, `start_run`, `migrated`, `point`, `X0`, `Y0`, `MB_6001`. The existing `tests/test_exposure_history.py::test_second_building_version_adds_its_own_history` already seeds a second version but passes the version id explicitly and never reads the views.
- `src/fire_exposure/profiles.toml` has only the `default` profile. A second profile for the test must be built in Python with `ExposureConfig` and `FilterProfile` and passed as `config=` to `compute_exposure`.
- `docs/method.md` is not in this worktree (it lives on story/st-d96e, commit 7586f90). Do not link to it from the new files; name it in prose as "docs/method.md on story/st-d96e" if needed.
- Walkthrough numbers 65 to 72 are taken or claimed (68 st-d91e, 69 st-d96e, 70 adrs, 71 st-32a0, 72 st-6881). The next free number is 73, so the walkthrough is `docs/walkthroughs/73-first-reported-views.md`.
- No migration is written. The story parks before any migration.

## Steps

### Batch 1: the reproducing test (TDD, characterisation)

1. Create `tests/test_first_reported_views.py` (module docstring, `import exposure_helpers as eh` style as in `tests/test_exposure_history.py`; `conn` fixture using `eh.migrated(db_dsn)`; all DB tests marked `@pytest.mark.db`). Shared helper `_across_version_change(conn)`: seed the hand fixture; `run = eh.start_run(conn)`; compute DAY (lands on v1); add v2 with `extract_date` 2026-11-02, one building at `point(X0 + 500, Y0)` in `MB_6001`, `mark_loaded`; compute DAY again with no explicit version (resolves to v2). Returns v1, v2. The tests assert the current behaviour and say in their docstrings that they pin it until Jarrod decides; a later restriction migration should flip them deliberately.
   - `test_first_reported_has_a_figure_not_reported_on_the_day`: for DAY and profile default, the figure reported on the day (version header with the earliest `computed_at`, its rows read from `mart.exposure_history`) is v1's rows only. `mart.exposure_first_reported` for DAY holds two building versions {v1, v2}, each at `version_no` 1. The v2 rows have `computed_at` later than v1's header. The v1 and v2 `(poa_code_2021, radius_m, buildings_exposed)` sets differ, so the extra figure is a different number, not a duplicate.
   - `test_latest_returns_one_set_per_building_version`: `mart.exposure_latest` for DAY also holds both v1 and v2 rows, so it is not a single final answer per date. For contrast, `mart.exposure_current` for DAY holds only one building version (check it and assert what it returns; read `1601_exposure_mart.sql` line 16 first so the assertion matches the view's definition).
   - `test_views_include_every_profile`: compute DAY under a second profile (`dataclasses.replace(default_profile, name="alt")`, config built with `ExposureConfig(radii_m=base.radii_m, profiles={**base.profiles, "alt": alt})`, `compute_exposure(..., profile="alt", config=cfg)`). Both views then return rows for `default` and `alt` for the same date and building version.
   - `test_single_building_version_views_agree` (guard): with one building version, the two views return the same rows for DAY, so the anomaly only shows across a version change.
   - `test_walkthrough_has_required_headings_in_order`: `docs/walkthroughs/73-first-reported-views.md` has the four H2 headings once and in order, and no em dash (copy the shape from `tests/test_exposure_history.py`). It fails until Batch 2 writes the file.
   - What it proves: the views show a figure that was not reported on the day once a building version changes, they show two answers per date in the latest view, and they include every profile.
2. Run `uv run pytest -q tests/test_first_reported_views.py` (needs `scripts/db-up`). The four DB tests should pass and the walkthrough test should fail. Record the observed result: which assertions held. If an assertion about the anomaly fails because the views behave differently from the story, stop and report the real behaviour to the orchestrator rather than bending the test; the story's park decision depends on it.

### Batch 2: record the result (depends on batch 1 result)

3. Write `docs/walkthroughs/73-first-reported-views.md`: H1 `# 73 First reported views`, then What changed, Why, How to check, Likely questions. It states what the test shows (the concrete numbers from the run, taken from the test output), the mechanism (osm_monthly loads a building version on the 3rd, the five-day lookback recomputes recent dates under the new key from version 1), and the option for Jarrod: restrict both views to `filter_profile = 'default'` and, for first-reported, the first building version of each date (the version whose header has the earliest `computed_at` for the date), and for latest the newest building version, via a new migration. The note says explicitly that no migration is written and no behaviour changed. How to check is `uv run pytest -q tests/test_first_reported_views.py` and a psql query against the views. No em dash, no IPs or home paths.
4. Run the gates: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history` (the last two print nothing).

### Orchestrator after the build (not for the implementer)

5. Commit, then park the story with `story park st-d8eb` and a note stating the restrict-the-views option for Jarrod (profile default, first building version per date, as a new migration, behaviour change needing his approval). Do not write the migration.

## Implementation Notes

## Questions

- 2026-12-10T12:59:39.993Z: The test confirms the anomaly. After building version 2 loads and 2026-01-15 is recomputed, mart.exposure_first_reported for that date returns both the version 1 rows reported on the day (8 rows, 11 buildings) and version 2 rows computed later (3 rows, 3 buildings), each at version_no 1; mart.exposure_latest returns the same 11 rows; both views span every filter profile; mart.exposure_current returns only version 2. Test and walkthrough 73 are committed on story/st-d8eb (03d6d67), not merged. Options: (a) approve a new migration restricting both views to filter_profile 'default', with first-reported taking the first building version of each date (earliest computed_at) and latest taking the newest building version, and the pinned tests flipped on purpose; (b) keep the views as they are and close the story with the characterisation test and walkthrough, leaving the docs/method.md on-the-day query as the documented way; (c) something else.
