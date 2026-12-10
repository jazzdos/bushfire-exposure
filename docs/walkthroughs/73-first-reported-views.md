# 73 First reported views

## What changed

- `tests/test_first_reported_views.py` (new): a characterisation test file for `mart.exposure_first_reported` and `mart.exposure_latest`. It pins how the two views behave today when a date has exposure rows under two building versions. Four tests need the test database, and one checks this note.
- This file.
- No migration and no behaviour change. The story parks for Jarrod's decision before any migration is written.
- The number is 73 because refs 65 to 72 are taken or claimed.

## Why

`osm_monthly` (the 3rd of the month) can load a new building version. `compute_exposure` defaults to the newest loaded building version. The daily five-day lookback (`DAILY_LOOKBACK` in `src/fire_exposure/orchestration/definitions.py`) recomputes recent dates, so a date already reported under the old version is computed again under the new key (date, profile, new building version). That key has no history yet, so it starts at `version_no` 1.

Both views group by (`utc_date`, `filter_profile`, `building_version_id`) and include every profile. For that date, `mart.exposure_first_reported` therefore shows a second `version_no` 1 set that was not reported on the day. `mart.exposure_latest` shows one set per building version rather than one answer per date.

The test fixture shows it for one date and profile `default`, with building version 1 computed first and building version 2 loaded and computed second:

- Building version 1 has 8 rows in each view: postal area 6001 with 1, 2 and 3 buildings exposed at 1000, 5000 and 10000 m, 6002 with 1, 1 and 1, and 6003 with 1 at 5000 and 10000 m. That is 11 buildings exposed in total.
- Building version 2 has 3 rows in each view: postal area 6001 with 1 building exposed at each of 1000, 5000 and 10000 m. That is 3 buildings exposed in total.
- Both sets are `version_no` 1. In `mart.exposure_first_reported` the building version 2 set is a figure that was not reported on the day. In `mart.exposure_latest` the two sets sit side by side, where `mart.exposure_current` returns only the building version 2 rows.

The figure reported on the day is the version header in `mart.exposure_history_version` with the earliest `computed_at` for the date and profile `default`, with its rows read from `mart.exposure_history`. In the test that is building version 1.

The published files read `mart.exposure_current`, so they are unaffected.

Option for Jarrod, not done: restrict both views to `filter_profile = 'default'`. Make `mart.exposure_first_reported` take only the first building version of each date, the one whose header has the earliest `computed_at`. Make `mart.exposure_latest` take the newest building version. This needs a new migration. It is a behaviour change and needs his approval, so the story is parked before any migration.

## How to check

```
uv run pytest -q tests/test_first_reported_views.py
```

Expected: every test passes. The database tests need Colima and `scripts/db-up`.

On a migrated throwaway database, for one date that has been computed under two building versions, in psql:

```
SELECT building_version_id, count(*) AS rows, sum(buildings_exposed) AS buildings_exposed
FROM mart.exposure_first_reported
WHERE utc_date = DATE '2026-01-15' AND filter_profile = 'default'
GROUP BY building_version_id ORDER BY building_version_id;
```

Run the same query against `mart.exposure_latest`. Expected on the test fixture: building version 1 with 8 rows and 11 buildings exposed, building version 2 with 3 rows and 3 buildings exposed, in both views. One row per building version for a single date is the behaviour described above.

## Likely questions

- **Why not fix it now?** Restricting the views changes what they return, so it needs Jarrod's approval. The story parks before any migration.
- **Are the published files wrong?** No. They read `mart.exposure_current`, which returns the newest building version only.
- **How do I get the figure reported on the day today?** Find the `mart.exposure_history_version` row for the date and profile `default` with the earliest `computed_at`, then read its rows from `mart.exposure_history` using that row's `building_version_id` and `version_no`. `test_first_reported_has_a_figure_not_reported_on_the_day` does exactly this.
- **Why do the tests assert the odd behaviour?** They pin it so that a restricting migration flips the affected assertions deliberately, and the diff shows the decision.
