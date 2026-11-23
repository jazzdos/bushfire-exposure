# 47 Advisory check thresholds

## What changed

- `src/fire_exposure/checks.toml`: two advisory checks changed.
  - `exposure_change_vs_previous_date` gets a new param `min_base = 50`. `min_ratio = 10` and `min_abs_change = 500` are unchanged. The description now states the pairing rule.
  - `low_buildings_per_dwelling` goes from `min_ratio = 0.0` to `min_ratio = 0.1` and gets a new param `min_dwellings = 250`. The description now states the once-per-version rule.
  - `hotspot_count_above_p99` is unchanged (percentile 0.99, min_history_days 30).
- `src/fire_exposure/sql/checks/exposure_change_vs_previous_date.sql`: a Postal Area and radius is compared only when it has a row on both dates and both figures are at least `min_base`. The full join and the zero fill are gone. A key on one date only (a fire starting or ending) is no longer reported, and a computed date with no rows is no longer reported either. The rule that both dates must be in `mart.exposure_computed` stays.
- `src/fire_exposure/sql/checks/low_buildings_per_dwelling.sql`: a gap is a row of `mart.exposure_current` with a ratio below `min_ratio` and at least `min_dwellings` dwellings exposed. A gap is reported once per Postal Area, radius and building version, on the first date at or before the checked date on which it qualifies.
- `tests/test_checks.py`: the pinned params, cases for the minimum base (49 against 50, both directions), one-sided keys, a computed empty date, the dwellings floor, the ratio boundary and the once-per-version rule. The headings test now covers this file as well as walkthrough 19.
- `docs/ops-log.md`: a new entry, 2026-11-23 Advisory check thresholds tuned, with the replay counts.
- `docs/walkthroughs/47-advisory-check-thresholds.md`: this file.
- No migration. No change to `src/fire_exposure/checks.py`, which already accepts numeric params.
- Effect on the 365 season dates 2020-07-01 to 2021-06-30, replayed on the post-mask mart. Before is the code at base commit 20afff0 and after is this story's code:

  | Check | Failing dates before | Failing dates after |
  | --- | --- | --- |
  | `exposure_change_vs_previous_date` | 316 of 365 | 50 of 365 |
  | `low_buildings_per_dwelling` | 0 of 365 (disabled by `min_ratio` 0.0) | 116 of 365 |
  | `hotspot_count_above_p99` | 17 of 365 | 17 of 365 |
  | `nrt_slice_after_sp_fetch` (advisory) | 0 of 365 | 0 of 365 |
  | `srid_not_9473`, `buildings_exposed_above_poa_buildings` (blocking) | 0 of 365 each | 0 of 365 each |

  For context, the pre-mask attempt in st-a4a6 with `min_ratio` 0.3 failed `low_buildings_per_dwelling` on 365 of 365 dates, `exposure_change_vs_previous_date` on 343 of 365 and `hotspot_count_above_p99` on 17 of 365. On the post-mask mart the old `min_ratio` of 0.3 fails `low_buildings_per_dwelling` on 364 of 365 dates.
- Exit codes of `fire-exposure check` over the 365 dates. Before: 0 on 48 dates and 4 on 317. After: 0 on 216 dates and 4 on 149. Never 1 or 3, before or after.
- The change reaches luminosity only at the next ship after merge. Nothing was shipped and no code ran on luminosity for this story.

## Why

- A check that fails on nearly every date carries no signal. Before the change `exposure_change_vs_previous_date` failed on 316 of 365 dates. A direct read of the post-mask mart showed 6511 violating rows on those dates: 3122 where the key was absent the day before, 3115 where it was absent the day after, and 274 with both days positive, on 109 dates. The one-sided keys are fires starting and ending, which is the product working. Only the two-sided rows can be a data fault, so only those are compared.
- A small base makes a ratio meaningless. With `min_base = 50` both figures must be at least 50 buildings before the ratio and the absolute change are tested.
- `low_buildings_per_dwelling` was disabled. Story st-06f9 set `min_ratio` to 0.0 because the 5th percentile of the ratio over the season is exactly 0: 21348 of 46143 rows on the pre-mask mart and 20113 of 38516 non-null rows on the post-mask mart are 0. A threshold of 0.0 never fires, so the check did nothing.
- The ratio of a row exposed to a handful of dwellings is noise. The median exposed dwellings of the zero-ratio rows is about 1.2. `min_dwellings = 250` keeps only rows where a missing OSM coverage claim rests on a real number of dwellings, and `min_ratio = 0.1` keeps only a low ratio.
- A gap is a static property of a Postal Area under one building version. OSM coverage does not change from day to day, so the old rule re-reported the same gap on every date the Postal Area was exposed. Reporting it once, on the first date it qualifies, turns the count of failing dates into a count of new gaps.
- `hotspot_count_above_p99` was left alone. It compares a date with the history of the same data and it fires on 17 of 365 dates, about 5 percent, so its count already carries signal. Nothing in the replay argued for a different percentile.
- Exit-code semantics are unchanged: `fire-exposure check` is read-only and exits 0 when clean, 3 when a blocking check failed, 4 when only advisory checks failed, 1 for a database or config error and 2 for usage. After the change every replayed date exits 0 or 4.
- Neither of the two changed checks fails on 183 or more dates after the change (50 and 116 of 365), so no further reduction was needed.
- Trade-offs:
  - A whole computed date collapsing to no rows is not flagged by `exposure_change_vs_previous_date`. The blocking checks and the history are where that shows.
  - `low_buildings_per_dwelling` judges a date computed out of order on earlier dates only. A new building version reports its gaps again.

## How to check

The gates run locally, with Colima running and `scripts/db-up` run:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

`scripts/scan-identity` prints 6 lines, all in board files under `stories/` (st-445e, st-6527 four times and st-a4a6). It prints none in `docs/` or `src/`.

The check tests alone:

```
uv run pytest -q tests/test_checks.py
```

The replay method, read-only on luminosity:

- Copy the tables the checks read (`mart.exposure_daily`, `mart.exposure_computed`, `mart.exposure_current`, the hotspot slice and hotspot tables, the building and mesh block counts, `meta.fetch_log` and the building version) from luminosity into a scratch database `st3b92_measure` on a local test server. The luminosity side is read-only SQL with `default_transaction_read_only` on.
- Hotspot and building rows are copied as counts (hotspots per sensor and date, buildings per Postal Area) and rebuilt as synthetic rows in the scratch database, since the checks read only those counts.
- For each date from 2020-07-01 to 2021-06-30, run `fire-exposure check --date D` against the scratch database and record the exit code and the failing checks. Run it once with the code at base commit 20afff0 and once with this story's code.
- Drop the scratch database afterwards.

A reader can see the data basis on luminosity with one read-only query. Expect 38516 and 20113 as of the copy. The figures move when the daily tick adds dates:

```
echo "SELECT count(*), count(*) FILTER (WHERE osm_buildings_per_dwelling = 0) FROM mart.exposure_current WHERE utc_date BETWEEN '2020-07-01' AND '2021-06-30' AND osm_buildings_per_dwelling IS NOT NULL" | ssh luminosity 'docker exec -i -e PGOPTIONS=-cdefault_transaction_read_only=on fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

## Likely questions

- Why `min_base` 50? It is a judgement value, not a fitted one. A rise from 49 buildings to 2000 passes the old ratio and change tests but the base is too small to call a fault. The replay measured only the chosen value and gave 50 of 365 failing dates.
- Why 250 dwellings and a ratio of 0.1? With the ratio at 0 the check never fires. Under 250 exposed dwellings the ratio is noise, shown by the median of about 1.2 exposed dwellings on zero-ratio rows. The two values together give 116 of 365 failing dates, where the old 0.3 failed on 364.
- Why once per building version? The gap does not change from day to day, so repeating it per date counts one fact many times. A new building version is a new data basis and can have a different gap, so the report restarts there.
- Why not shrink the date range or drop the check? The range is the season the story measures and the other checks run on it. Dropping a check hides a real signal, and both checks now fire on a minority of dates.
- What does a vanished Postal Area mean now? Nothing to this check. A key on one date only is a fire starting or ending, and a computed date with no rows is not reported. That is the trade-off stated above.
- Why did the p99 check stay? It fires on 17 of 365 dates before and after, so its count carries signal and the replay gave no reason to change the percentile.
- What happens on the next building version? Gaps are keyed by building version, so each Postal Area and radius that still qualifies is reported again once, on the first date it appears under the new version.
- What does exit 4 mean? Only advisory checks failed and no blocking check did. The data is usable and the failing rows are worth a look. Exit 3 means a blocking check failed.
- When does this take effect on luminosity? At the next ship after merge. Until then any check run there uses the old thresholds.
