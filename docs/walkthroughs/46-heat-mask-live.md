# 46 Static heat mask live on luminosity

## What changed

- `docs/ops-log.md`: a new entry, 2026-11-23 Static heat-source mask built and mart recomputed, with the counts, times, run ids and checksums.
- `docs/walkthroughs/46-heat-mask-live.md`: this file.
- No code, SQL, test or migration changed. The story is a live operation, so the work is the state on luminosity.
- Live state on luminosity, 2026-11-23:
  - Release: main e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8 (previous release 32287f6), shipped 04:00:52Z to 04:01:19Z with exit code 0 and 0 migrations pending (12 applied).
  - Mask: `ref.static_heat_source` holds 60 cells, 31 with SP type 2 evidence, thresholds min_days 16 and min_months 3, checksum `b016728e73e983b652ecc67618265f0df30817c6c21aee106eb34427f2a5bd63`. It was built twice (Dagster `heat_mask_job`, then the CLI) with the same checksum.
  - Recompute: `fire-exposure exposure --date D --profile default` ran for 371 dates (365 season dates and 6 NRT dates, 2026-11-17 to 2026-11-22) from 04:05:07Z to 04:23:42Z. 371 ok, 0 retried, 0 failed.
  - History: 368 dates gained a version (362 season, 6 NRT) and 3 dates stayed on version 1. `mart.exposure_history_version` went from 371 to 739 rows and `mart.exposure_history` from 46939 to 86077 rows.
  - At 1000 m, buildings exposed fell from 210572 to 111582 and hotspots from 9557 to 5119.
  - No FIRMS call: `meta.fetch_log`, raw files, `core.hotspot_slice` and `core.hotspot` are unchanged.
  - Wooroloo (Postal Area 6558, 1 km, 2021-02-01) is 19 buildings and 7 hotspots before and after.

## Why

- Story st-06f9 built the mask code and deliberately left the live step to this story. Until then `ref.static_heat_source` was empty, so every mart figure was computed without the mask.
- The recompute adds history versions. `mart.exposure_history` is append only, so the reported figure (version 1, `mart.exposure_first_reported`) and the final figure (latest version, `mart.exposure_latest`) both stay.
- Only the exposure step reruns. The mask changes which hotspots count and nothing in the FIRMS data, so there is no refetch and the raw files and slices are untouched. This also spends no FIRMS transactions.
- The CLI runs one date at a time instead of a Dagster backfill. It does not contend with the `daily_refresh` queue, a failure does not trigger the Dagster failure alert, and each date writes one `meta.run` row, which makes the count of 371 easy to audit.
- The quiet window and the ship precheck: the ship restarts the stack and kills any run in flight, and the daily tick is at 02:17Z. The live steps ran from 04:00:14Z, outside 02:10Z to 04:00Z, with no Dagster run in STARTED, STARTING, QUEUED or CANCELING.
- Two builds because the checksum is the determinism test. A rebuild from unchanged history must give the same hash, and both builds gave `b016728e`.

## How to check

The luminosity commands are read-only and need the `luminosity` ssh alias. The repo gates at the end run locally.

- Mask rows and checksum, using the statement in `_CHECKSUM_SQL` in `src/fire_exposure/heat_mask.py`. Expect `b016728e73e983b652ecc67618265f0df30817c6c21aee106eb34427f2a5bd63|60`.

```
echo "SELECT encode(sha256(convert_to(coalesce(string_agg(cell_id || '|' || ST_AsText(geom) || '|' || reason, E'\n' ORDER BY cell_id), ''), 'UTF8')), 'hex'), count(*) FROM ref.static_heat_source" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- The Karratha cell is masked and the near miss is not. Expect `-1575_-2305` on the first line and `0` on the second.

```
echo "SELECT cell_id FROM ref.static_heat_source WHERE cell_id = '-1575_-2305'; SELECT count(*) FROM ref.static_heat_source WHERE cell_id = '-1490_-3684'" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- The two build runs. Expect `0d74a8da-7a48-4d96-95ae-350ceb8ce25b` and `ebcd6682-d071-4730-b724-89e617d4185b`, both manual and succeeded.

```
echo "SELECT run_id, kind, status, started_at FROM meta.run WHERE run_id IN ('0d74a8da-7a48-4d96-95ae-350ceb8ce25b', 'ebcd6682-d071-4730-b724-89e617d4185b') ORDER BY started_at" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Recompute run counts from 04:05:07Z to 04:23:43Z, manual runs only. Expect `manual|succeeded|371`, one run per date. The bounds keep the figure fixed after the daily tick.

```
echo "SELECT kind, status, count(*) FROM meta.run WHERE started_at >= '2026-11-23 04:05:07+00' AND started_at < '2026-11-23 04:23:43+00' AND kind = 'manual' GROUP BY 1, 2" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Latest history version per date, for dates up to 2026-11-22 and versions up to 2. Expect `1|3` and `2|368`. The bounds exclude what the `daily_refresh` tick adds from 2026-11-24 02:17Z, which reruns the last 5 dates (2026-11-19 to 2026-11-23).

```
echo "SELECT version_no, count(*) FROM (SELECT utc_date, max(version_no) version_no FROM mart.exposure_history_version WHERE utc_date <= '2026-11-22' AND version_no <= 2 GROUP BY 1) x GROUP BY 1 ORDER BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Version delta, with the same bounds. Expect `739|371|368`: 739 versions, 371 dates, 368 versions added after the first one per date.

```
echo "SELECT count(*), count(DISTINCT utc_date), count(*) - count(DISTINCT utc_date) FROM mart.exposure_history_version WHERE utc_date <= '2026-11-22' AND version_no <= 2" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

  Without the bounds the figures change after the 2026-11-24 02:17Z tick, because 2026-11-23 is a new date and the rerun dates can gain versions.

- History row count, with the same bounds. Expect `86077`.

```
echo "SELECT count(*) FROM mart.exposure_history WHERE utc_date <= '2026-11-22' AND version_no <= 2" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Wooroloo in the current mart. Expect `19|7`.

```
echo "SELECT buildings_exposed, hotspots FROM mart.exposure_current WHERE poa_code_2021 = '6558' AND radius_m = 1000 AND utc_date = '2021-02-01'" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Wooroloo in the history, both versions. Expect `1|19|7` and `2|19|7`.

```
echo "SELECT version_no, buildings_exposed, hotspots FROM mart.exposure_history WHERE poa_code_2021 = '6558' AND radius_m = 1000 AND utc_date = '2021-02-01' ORDER BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Totals at 1000 m, taking each date's latest version up to 2 from the history and dates up to 2026-11-22. Expect `111582|5119`. This equals `mart.exposure_current` at 1000 m until the 2026-11-24 02:17Z tick, after which the current mart moves on.

```
echo "SELECT sum(buildings_exposed), sum(hotspots) FROM mart.exposure_history h WHERE radius_m = 1000 AND utc_date <= '2026-11-22' AND version_no = (SELECT max(v.version_no) FROM mart.exposure_history_version v WHERE v.utc_date = h.utc_date AND v.version_no <= 2)" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- No FIRMS fetch. Expect `1193|1193` for `meta.fetch_log` rows and max id, and `359324` for `core.hotspot` (both hold until the next daily refresh).

```
echo "SELECT count(*), max(id) FROM meta.fetch_log; SELECT count(*) FROM core.hotspot" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

- Schedules, unchanged by the ship and the recompute. Expect daily_refresh and run_failure_alert RUNNING, osm_monthly, sp_catchup and verify_dea_weekly STOPPED.

```
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure'
```

- Repo gates, run locally with Colima running and `scripts/db-up` run:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

  `scripts/scan-identity` prints hits in the board files under `stories/` only, none in `docs/`. The 7 lines were already present at base commit e8d95bb and this story adds none.

## Likely questions

- Did the count differ from the 60 predicted by walkthrough 28? No. It was 60 with 31 cells holding SP type 2 evidence, the same as walkthrough 28 predicted. The history had grown from 356916 to 359324 rows (one more NRT date, 2026-11-22) and the rule still gave the same 60 cells and 31 with type 2 evidence.
- Why did 368 dates change and not all 371? The mask only removes hotspots inside the 60 cells, and a recompute appends a version only when the content changes. Dates 2021-05-04, 2021-05-23 and 2021-05-29 are still on version 1. Why they did not change was not examined.
- Why do the NRT dates change too? The mask is built from all of `core.hotspot`, NRT and SP, and applies to every date. All 6 NRT dates (2026-11-17 to 2026-11-22) gained a version. 2026-11-17 went from 50 to 11 hotspots at 1000 m.
- What happens to the mask as history grows, and when to rebuild? Each build reads all of `core.hotspot`, so a cell that gains 16 days across 3 months joins the mask on the next build and the checksum changes. Rebuild after each backfill with `heat_mask_job` or `fire-exposure ref build-heat-mask`, then recompute the affected dates.
- Why is Wooroloo unchanged? No masked cell lies within 1 km of any building in Postal Area 6558. All 7 hotspots within 1 km of its buildings pass the mask. Version 2 for 2021-02-01 was appended because other Postal Areas changed on that date, and 12 hotspots that day lie in masked cells elsewhere. Both versions read 19 buildings and 7 hotspots.
- What happened on 2021-02-07? It had 17 rows before and 0 after. 20 of the 21 hotspots that day lie in masked cells and the other one yields no row (the reason was not examined). History version 2 is an empty version and the date is not in `mart.exposure_current`, which has 370 dates.
- What would be needed to go back? The history keeps the pre-mask versions. `mart.exposure_first_reported` shows version 1, the figures as first reported. The history is append only, so nothing is deleted. Restoring the pre-mask figures as the current ones would need the mask emptied and the dates recomputed, which appends further versions. That was not done or tested here.
- What did the near-miss cell `-1490_-3684` (Wagerup refinery) mean for the thresholds? It has 15 days in its best window against min_days 16, so it is not masked and its hotspots still count. This story changed no threshold. Whether min_days should drop is for st-3b92, which can now measure the advisory thresholds on the post-mask mart.
- Was the percentile behind `low_buildings_per_dwelling` retaken? No. It was taken on the pre-mask mart (walkthrough 28) and the value 0.0 was kept.
