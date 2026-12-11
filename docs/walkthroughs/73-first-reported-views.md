# 73 First reported views

## What changed

- `src/fire_exposure/sql/migrations/7301_first_reported_latest_views.sql` (new): drops and recreates `mart.exposure_first_reported` and `mart.exposure_latest`, restricted to profile `default` and one building version per date. Jarrod approved the change on 2026-12-11. `1801_exposure_history.sql` is not edited.
- `tests/test_first_reported_views.py` (new): tests for both views when a date has exposure rows under two building versions. They first pinned the old behaviour and were then flipped on purpose to assert the approved behaviour. The flipped tests are `test_first_reported_is_the_figure_reported_on_the_day` (was `test_first_reported_has_a_figure_not_reported_on_the_day`), `test_latest_returns_only_the_newest_building_version` (was `test_latest_returns_one_set_per_building_version`) and `test_views_return_only_profile_default` (was `test_views_include_every_profile`). New tests are `test_latest_matches_current_for_each_date`, which asserts that `mart.exposure_latest` equals `mart.exposure_current` for each date the latter returns, and `test_first_reported_orders_by_computed_at`. `test_single_building_version_views_agree` checks that a date with one building version shows the same rows in both views. One test checks this note.
- `docs/method.md` and `docs/architecture.md`: describe the restricted views, cite the migration, and add its row to the migration table. The method note on the monthly OSM load no longer implies a second version 1 in first reported.
- `tests/test_restore_live.py`, `docs/runbooks/restore-local.md`, `docs/architecture.md` and `docs/method.md`: the migration count (`MIGRATION_COUNT`) is 14, the applied-version constant in `migrated_scratch` is 7301, and a restore of the nightly dump into an empty database now reports 6 ignored `pg_restore` errors instead of 4, because both views now read `ref.building_version` and `ref` is outside the dump. `deploy/backup/restore-test.sh` tolerates errors that mention `ref`, so it is unchanged.
- The number is 73 because refs 65 to 72 are taken or claimed.

## Why

`osm_monthly` (the 3rd of the month) can load a new building version. `compute_exposure` defaults to the newest loaded building version. The daily five-day lookback (`DAILY_LOOKBACK` in `src/fire_exposure/orchestration/definitions.py`) recomputes recent dates, so a date already reported under the old version is computed again under the new key (date, profile, new building version). That key has no history yet, so it starts at `version_no` 1.

The views of `1801_exposure_history.sql` grouped by (`utc_date`, `filter_profile`, `building_version_id`) and included every profile. For that date, `mart.exposure_first_reported` therefore showed a second `version_no` 1 set that was not reported on the day. `mart.exposure_latest` showed one set per building version rather than one answer per date.

The test fixture shows it for one date and profile `default`, with building version 1 computed first and building version 2 loaded and computed second. Before 7301:

- Building version 1 has 8 rows in each view: postal area 6001 with 1, 2 and 3 buildings exposed at 1000, 5000 and 10000 m, 6002 with 1, 1 and 1, and 6003 with 1 at 5000 and 10000 m. That is 11 buildings exposed in total.
- Building version 2 has 3 rows in each view: postal area 6001 with 1 building exposed at each of 1000, 5000 and 10000 m. That is 3 buildings exposed in total.
- Both sets are `version_no` 1. In `mart.exposure_first_reported` the building version 2 set is a figure that was not reported on the day. In `mart.exposure_latest` the two sets sit side by side, where `mart.exposure_current` returns only the building version 2 rows.

The figure reported on the day is the version header in `mart.exposure_history_version` with the earliest `computed_at` for the date and profile `default`, with its rows read from `mart.exposure_history`. In the test that is building version 1.

The published files read `mart.exposure_current`, so they are unaffected.

Jarrod approved option (a) on 2026-12-11: restrict the two views with a new migration, and leave the history tables and `mart.exposure_current` as they are. Migration 7301 restricts both views to `filter_profile = 'default'`. `mart.exposure_first_reported` takes only the building version of each date whose header has the earliest `computed_at`, at its lowest `version_no`. `mart.exposure_latest` takes the newest building version, ordered by extract date and then version id as `mart.exposure_current` orders them, at its highest `version_no`. After 7301 the fixture date shows building version 1 only in first reported and building version 2 only in latest, and latest equals `mart.exposure_current` for every date that view returns.

The cost is that both views now read `ref.building_version`, so the nightly dump (which excludes `ref`) restores into an empty database with 6 ignored errors, not 4.

## How to check

```
uv run pytest -q tests/test_first_reported_views.py tests/test_exposure_history.py
```

Expected: every test passes. The database tests need Colima and `scripts/db-up`.

On a migrated throwaway database, for one date that has been computed under two building versions, in psql:

```
SELECT building_version_id, count(*) AS rows, sum(buildings_exposed) AS buildings_exposed
FROM mart.exposure_first_reported
WHERE utc_date = DATE '2026-01-15' AND filter_profile = 'default'
GROUP BY building_version_id ORDER BY building_version_id;
```

Run the same query against `mart.exposure_latest`. Expected on the test fixture after 7301, one building version per date in each view: `mart.exposure_first_reported` returns building version 1 only, with 8 rows and 11 buildings exposed, and `mart.exposure_latest` returns building version 2 only, with 3 rows and 3 buildings exposed.

## Likely questions

- **Why a new migration?** An applied migration is never edited, so 7301 replaces the two views and `1801_exposure_history.sql` stays as it was.
- **Is shipping 7301 part of this story?** No. Applying it to luminosity follows `docs/runbooks/ship.md`.
- **Are the published files wrong?** No. They read `mart.exposure_current`, which returns the newest building version only, so they are unaffected.
- **How do I get the figure reported on the day?** Read `mart.exposure_first_reported`. `test_first_reported_is_the_figure_reported_on_the_day` checks it against the header with the earliest `computed_at`.
- **Why were the tests flipped?** They first pinned the old behaviour so that the restricting migration would flip the affected assertions deliberately, and the diff shows the decision.
