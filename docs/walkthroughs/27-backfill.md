# 27 Backfill of the 2020-21 WA season from FIRMS SP

## What changed

- `docs/ops-log.md`: a new entry, 2026-11-22 Backfill of the 2020-21 WA season from FIRMS SP, with the counts and results of both attempts.
- `docs/walkthroughs/27-backfill.md`: this file.
- No code, SQL, deploy file, test or story changed. The story is a live load, so the work is the data on luminosity.
- Live state on luminosity:
  - Backfill `cxwrczyr` (attempt 3, range 2020-07-01 to 2021-06-30, `dagster/priority` -1) ran 365 runs, all SUCCESS, from 17:53:33Z to 22:30:32Z on 2026-11-22 (16619 s). The release was main 32287f6.
  - Attempt 2 (timing backfill `jfqimhwv`, main backfill `bxptqylm`) was stopped after 15 dates. The check backfill `stmibsxt` confirmed the fix on 2021-02-02, and the re-materialization backfill `vyzsybdz` ran 3 dates again.
  - 365 dates are loaded: 365 SP slices each for MODIS, VIIRS_NOAA20 and VIIRS_SNPP, 337067 hotspots, 365 rows in `mart.exposure_computed`, 1 history version per date and 46519 rows in `mart.exposure_daily`.
  - VIIRS_NOAA21 has 0 slices and 0 hotspots in the range.
  - `fire-exposure check --date <date>` exits 4 (advisory failures only) for all 365 dates, with no blocking failure.
  - FIRMS use: 1095 calls, 1825 transactions, 27249441 bytes. The highest mapkey_status reading was 84 transactions in 10 minutes against a limit of 5000.
  - Peak memory: postgis 589 MiB of 2048, code 1476 of 6144, webserver 130 of 512, daemon 224 of 512. No container restarted.
  - The `daily_refresh` schedule and the `run_failure_alert` sensor stayed RUNNING, and `osm_monthly`, `sp_catchup` and `verify_dea_weekly` stayed STOPPED.

## Why

- One backfill for all 365 dates, so one Dagster backfill id shows the status of every partition, and the poll and the stop rule read a single set of runs.
- Priority -1 on every run, so a `daily_refresh` run queued during the backfill is picked first. The run queue allows 2 concurrent runs, which also bounds FIRMS use. Each date makes 5 transactions (2 for VIIRS_SNPP_SP, 2 for VIIRS_NOAA20_SP and 1 for MODIS_SP), so 2 concurrent runs stay far below the 5000 per 10 minutes limit. The measured peak was 84.
- NOAA-21 has no SP rows because FIRMS offers VIIRS_NOAA21_SP only from 2023-03-01 and VIIRS_NOAA21_NRT only from 2024-01-17. `sensors_for` still lists the sensor because `areas.toml` gives it no first date, but `route()` returns None for these dates. The step records NOAA-21 as unavailable in the `meta.run` counts and sends no request.
- Why attempt 2 stopped: the exposure step took 516 to 1514 s per date at 2 concurrent runs, which projects to 35 to 90 h, over the 24 h stop rule. The cause was a plan that scanned every building for each date (st-5424 added ANALYZE, which was not enough; st-38b3 changed `exposure_daily.sql` so that each passing hotspot probes the building GiST index). After the release the same date, 2021-02-02, took 15 s in the exposure step on its own and 17 s inside the backfill.
- The stop rule: stop and report if an exposure step or statement runs over 1800 s, if the projected total passes 24 h on two polls at least 10 minutes apart with 10 or more runs succeeded, or if a run fails with a deterministic error. In attempt 3 the longest exposure step was 17 s, no run failed, and the backfill finished in 16619 s.
- Re-materialize 3 dates and compare digests: a rerun must not add history or change numbers when FIRMS data is unchanged. The 3 dates (2020-10-30, 2021-03-16, 2021-04-18) were seeded random picks across the season. The digest is the `_HISTORY_HASH_SQL` expression over `mart.exposure_daily`, the same value the history table stores as `content_sha256`, compared in full before and after.

## How to check

The luminosity commands are read-only and need the `luminosity` ssh alias. The repo gates at the end run locally.

- Backfill run statuses for attempt 3. Expect `SUCCESS|365`.

```
echo "SELECT r.status, count(*) FROM runs r JOIN run_tags t ON t.run_id = r.run_id AND t.key = 'dagster/backfill' AND t.value = 'cxwrczyr' GROUP BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At'
```

- Latest run per partition in the range. Expect `SUCCESS|365`.

```
echo "SELECT status, count(*) FROM (SELECT DISTINCT ON (p.value) r.status FROM runs r JOIN run_tags p ON p.run_id = r.run_id AND p.key = 'dagster/partition' WHERE r.pipeline_name = 'daily_assets' AND p.value BETWEEN '2020-07-01' AND '2021-06-30' ORDER BY p.value, r.create_timestamp DESC) l GROUP BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At'
```

- Slice coverage:

```
echo "SELECT sensor, product, count(*), sum(row_count) FROM core.hotspot_slice WHERE utc_date BETWEEN '2020-07-01' AND '2021-06-30' GROUP BY 1, 2 ORDER BY 1, 2" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

  Expect three lines:

```
MODIS|SP|365|30738
VIIRS_NOAA20|SP|365|153844
VIIRS_SNPP|SP|365|152485
```

- NOAA-21 slices and hotspots in the range. Expect `0|0`.

```
echo "SELECT (SELECT count(*) FROM core.hotspot_slice WHERE utc_date BETWEEN '2020-07-01' AND '2021-06-30' AND sensor = 'VIIRS_NOAA21'), (SELECT count(*) FROM core.hotspot WHERE utc_date BETWEEN '2020-07-01' AND '2021-06-30' AND sensor = 'VIIRS_NOAA21')" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Completeness: dates with fewer than 3 SP sensors. Expect `0`.

```
echo "SELECT count(*) FROM generate_series(DATE '2020-07-01', DATE '2021-06-30', interval '1 day') g(d) WHERE (SELECT count(DISTINCT sensor) FROM core.hotspot_slice s WHERE s.utc_date = g.d::date AND s.product = 'SP' AND s.sensor IN ('VIIRS_SNPP', 'VIIRS_NOAA20', 'MODIS')) < 3" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Wooroloo lookup. Expect `6558`.

```
echo "SELECT poa_code_2021 FROM ref.postal_area WHERE ST_Covers(geom, ST_Transform(ST_SetSRID(ST_MakePoint(116.31, -31.80), 4326), 9473))" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Wooroloo rows at 1 km:

```
echo "SELECT utc_date, radius_m, buildings_exposed, hotspots FROM mart.exposure_current WHERE poa_code_2021 = '6558' AND radius_m = 1000 AND utc_date BETWEEN '2021-01-31' AND '2021-02-06' ORDER BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

  Expect two rows, with 19 buildings exposed on 2021-02-01:

```
2021-02-01|1000|19|7
2021-02-03|1000|0|0
```

- Digest of one seeded date against its latest history content_sha256 (2021-03-16):

```
echo "SELECT left(h.digest, 16), h.n, h.digest = (SELECT content_sha256 FROM mart.exposure_history_version WHERE utc_date = '2021-03-16' AND filter_profile = 'default' ORDER BY version_no DESC LIMIT 1) AS matches_latest_history FROM (SELECT encode(sha256(convert_to(coalesce(string_agg((poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling)::text, '|' ORDER BY poa_code_2021, radius_m), ''), 'UTF8')), 'hex') AS digest, count(*) AS n FROM mart.exposure_daily WHERE utc_date = '2021-03-16' AND filter_profile = 'default') h" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

  Expect the first 16 hex characters, the row count and `t`:

```
efd703a83aa7820c|183|t
```

- The data checks for one date. Expect the check table, then `check 2021-02-02: 0 blocking and 2 advisory failed` and `exit=4`:

```
ssh luminosity 'docker exec -i fire-exposure-code-1 fire-exposure check --date 2021-02-02; echo exit=$?'
```

- The mapkey peak during attempt 3, from the sampler log on luminosity. Expect `84 2026-11-22T18:03:45Z`:

```
ssh luminosity "awk '{sub(/current_transactions=/, \"\", \$2); if (\$2 + 0 > m) {m = \$2 + 0; t = \$1}} END {print m, t}' ~/projects/fire-exposure/load-checks/st-a4a6/attempt3/mapkey.log"
```

- The repo gates. Both need Colima running and `scripts/db-up` run once:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

## Likely questions

- Why does NOAA-21 have no rows? FIRMS lists VIIRS_NOAA21_SP from 2023-03-01 and VIIRS_NOAA21_NRT from 2024-01-17, so nothing exists for 2020-21. The route returns None and the step sends no request. It records `VIIRS_NOAA21` under `unavailable` in the `meta.run` counts for each of the 365 dates.
- Why did the reruns of the 16 dates already loaded not add history? FIRMS returned the same bytes, so each slice load was `unchanged` and kept its sha and `loaded_at`. The exposure step recomputed each date, and the recomputed rows hashed to the same digest as the latest history version, so `append_history` wrote no new version. The 16 dates are 2020-07-01 to 2020-07-15 and 2021-02-02, and the 3 re-materialized dates showed the same. Their slice sha and `loaded_at` did not change either.
- What do the advisory checks mean? They flag rows worth a look and never block. `low_buildings_per_dwelling` marks Postal Areas where OSM buildings per ABS dwelling is low (it failed on all 365 dates). `exposure_change_vs_previous_date` marks a Postal Area and radius whose buildings exposed changed sharply from the previous date, up or down (343 dates). `hotspot_count_above_p99` marks a sensor-day above the 99th percentile of the earlier dates (17 dates). `nrt_slice_after_sp_fetch` passed on every date. The two blocking checks, `srid_not_9473` and `buildings_exposed_above_poa_buildings`, passed on every date. The ops-log notes that the first two advisory checks do not separate normal from odd dates on this season.
- How close did FIRMS use come to the limit? The highest mapkey_status reading was 84 transactions in 10 minutes against 5000, 1.7 percent. The whole season used 1825 transactions, spread over 4 h 37 min.
- Why priority -1? So a `daily_refresh` run queued while the backfill is going is picked before the backfill runs. The backfill uses the same 2-run queue as the daily job.
- What happens if FIRMS changes SP data? A rerun of a date fetches the slice again. A changed slice replaces the old one and the exposure step recomputes the date. A new history version with a new `content_sha256` is written only when the recomputed rows differ from the latest version. An unchanged slice keeps its sha and `loaded_at`, the recomputed rows match, and no version is added.
- Why was attempt 2 stopped? Its exposure step took 516 to 1514 s per date, which projects to 35 to 90 h, past the 24 h stop rule. Its 350 queued runs were cancelled with SAFE_TERMINATE, the 2 started runs finished, and 15 dates stayed loaded. st-38b3 changed the SQL, and attempt 3 ran those 15 dates again with no change in their slices or history.
- How long does the full season take now? 16619 s (4 h 37 min) for 365 dates at 2 concurrent runs, a run median of 76 s and an exposure step median of 3 s. A rerun of a date with unchanged data still runs the fetch, load and exposure steps: the 3 re-materialized dates took 91, 74 and 56 s, against 83, 74 and 95 s in the backfill.
