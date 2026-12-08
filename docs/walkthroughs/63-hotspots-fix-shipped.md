# 63 Hotspots fix shipped

## What changed

No code changed in this story. The st-5b19 fix was already on main, and this story shipped it and checked the result on luminosity. What is added to the repo:

- `docs/ops-log.md`: the entry `2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded`, with the ship, the preflight, the health check, the 2026-12-08 tick, the conflicts, the loaded data and the live site.
- `docs/walkthroughs/63-hotspots-fix-shipped.md`: this file.
- `tests/test_hotspots_fix_shipped_records.py`: pins the entry and this file.

What was shipped, once, on 2026-12-07 at 13:37Z with `deploy/ship.sh`: main `b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`. It carries the st-5b19 rule for same-id hotspot rows (keep the higher confidence, then the higher FRP, then the first seen, log a WARNING and count `conflicts_resolved`) and the st-550e Emergency WA notice on the site. The previous release was `6d070698ae23648d11606a09768134a4bd296800`.

What loaded: on the 2026-12-08 tick the 2026-12-04 run `200b4139-d9b2-4595-bbdf-e524489acbda` succeeded. It created the three `core.hotspot_slice` rows (MODIS 16, VIIRS_NOAA20 2466, VIIRS_NOAA21 1716) and 94 `mart.exposure_daily` rows. `conflicts_resolved` was 2, both in VIIRS_NOAA20. The sensor then requested one site run with run key `site:2026-12-08`, and the live `index.html` holds the notice and the Emergency WA link.

## Why

- **One ship.** Jarrod approved shipping main once on 2026-12-07, inside 04:30Z to 15:00Z with no run in progress. Shipping outside that window, or with a run in progress, risks interrupting a run.
- **A follow-up story.** `deploy/ship.sh` ships only commits on main, so the fix could only go out after the st-5b19 branch merged. This story is the ship and the check.
- **No manual partition run.** The daily schedule already retries 2026-12-04. Each daily tick covers the five days before the tick date, so the 2026-12-08 tick covers 2026-12-03 to 2026-12-07 and the 2026-12-09 tick covers 2026-12-04 to 2026-12-08. Both cover 2026-12-04. The ship was on 2026-12-07, so the 2026-12-08 tick was the first on the new code and it repaired the partition.
- **No manual site run and no hand upload.** Only the Dagster `site` run uploads and invalidates, so every published file comes from one code path and one recorded run. The `site_after_daily` sensor asked for the run itself.
- **Readings only after the tick.** The agents never wait for hours, so the readings were made in a separate launch after the tick had finished. The record is in `docs/ops-log.md`, and the earlier failure is in `62-hotspots-partition-failure.md`.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
uv run pytest -q tests/test_hotspots_fix_shipped_records.py
```

Expected: every test passes, with no failures.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: the whole suite passes, ruff reports all checks passed and all files formatted, mypy reports no issues, and `scripts/scan-identity` prints nothing.

The live checks are read-only. Expected output is from 2026-12-08.

```
curl -s https://dezbazxl8aqhc.cloudfront.net/index.html | grep -c 'id="emergency-wa-notice"'
```

Expected: `1`.

In the Dagster UI (reached over `ssh luminosity`), filter the runs list on the tag `dagster/run_key=site:2026-12-08`. Expected: exactly one run, job `site_job`, status SUCCESS, with tags `dagster/sensor_name=site_after_daily` and `fire_exposure/tick_date=2026-12-08`. Filtering on `fire_exposure/tick_date=2026-12-08` shows six runs, all SUCCESS, and the 2026-12-04 partition run is one of them.

## Likely questions

- **What was `conflicts_resolved` and why 2?** It is the count of same-id rows that the loader discarded under the st-5b19 rule. VIIRS_NOAA20 for 2026-12-04 has two pairs of separate detections that share a `hotspot_id`, so 2 rows were discarded. MODIS and VIIRS_NOAA21 had 0. The two ids are `02f31f308eabc918696743d05696ddf618c78ab2` and `18edda615d590dd684363122d7109551bd3aa967`, and their WARNING lines are in the code container log.
- **Why did 2026-12-04 fail on three ticks, and what happens after the 2026-12-10 tick?** The old loader refused the whole body on the 2026-12-05, 2026-12-06 and 2026-12-07 ticks. The fix loaded it on the 2026-12-08 tick. The 2026-12-09 tick still covers 2026-12-04 and reloads the same slice. The 2026-12-10 tick is the first that no longer covers it, and the data stays in place.
- **Was anything run by hand?** The ship was run by hand, once, with `deploy/ship.sh`. There was no manual partition run, no manual site run and no hand S3 upload or invalidation.
- **How do I roll back to the previous release?** Ship the previous sha, `6d070698ae23648d11606a09768134a4bd296800`, with `deploy/ship.sh`, outside the no-action windows and with no run in progress. That would bring back the refusal on same-id rows, so 2026-12-04 would fail again while it is in the lookback window. No rollback was needed.
- **Where are the readings?** In `docs/ops-log.md`, in the entry for 2026-12-08. The earlier failure and the repair path are in `docs/walkthroughs/62-hotspots-partition-failure.md`.
