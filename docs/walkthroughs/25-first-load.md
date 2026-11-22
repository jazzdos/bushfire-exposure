# 25 First full WA load on luminosity

## What changed

- `data/SOURCES.md`: the four ABS rows (`abs_mb_2021`, `abs_poa_2021`, `abs_mb_counts_2021`, `abs_mb_poa_2021`) and the `osm_buildings` row now carry a retrieved date (2026-11-22) and a sha256. They were written with `fire_exposure.source_register.upsert`, so only those cells changed. The `osm_buildings` cell reads `<source sha256> (filtered <filtered sha256>)`.
- `tests/test_abs_fetch.py`: `test_sources_register_rows` now requires a date in `retrieved` and a 64-character hex `sha256` for each ABS row, instead of requiring both to be empty.
- `tests/test_osm_fetch.py`: `test_sources_row` now also requires a date in `retrieved` and the `<64 hex> (filtered <64 hex>)` form in `sha256`. It failed before the row was filled.
- `docs/ops-log.md`: a new entry, 2026-11-22 First full WA load on luminosity, with counts and results.
- Live state on luminosity:
  - Release `fccb6ecaf27ee89689ba4cf57bd972d8d57a77c6` is shipped (main with st-8907 and st-8518; ship exit 0, 4 containers up, code container limit 6g). Earlier ships were `d7b4a43`, `192a3e0` and `b3abdb7`.
  - `ref.mesh_block` holds 43322 rows (5 without geometry), `ref.postal_area` 385, `ref.abs_edition` 1.
  - `ref.building_current` holds 388631 buildings (387 without a mesh block), from OSM extract 2026-11-21.
  - History: the first 5-date backfill (id `vxlphykv`) failed on all 5 runs at the `firms_raw` step on the FIRMS trailing-newline check, and st-8907 fixed it.
  - The second backfill (id `incyuanw`, 2026-11-17 to 2026-11-21) succeeded for 4 dates. The 2026-11-20 exposure query was cancelled after 44 min 45 s and the date was rerun alone (backfill `pmmeunwq`, success). Cause and follow-up: st-5424 (see Likely questions).
  - `mart.exposure_daily` holds 369 rows: 114, 57, 61, 95 and 42 for 2026-11-17 to 2026-11-21. `core.hotspot` holds 19849 rows.
  - `fire-exposure check --date <date>` exits 4 (advisory rows only, no blocking failure) for all 5 dates.
  - The `daily_refresh` schedule and the `run_failure_alert` sensor are RUNNING; `osm_monthly`, `sp_catchup` and `verify_dea_weekly` are STOPPED. The next `daily_refresh` tick is 2026-11-23T02:17:00Z.
  - Peak `docker stats` memory in this run: postgis 474.4 MiB of 2048 (23.2%), code 1312.8 MiB of 6144 (21.4%), dagster-webserver 128.9 MiB of 512 (25.2%), dagster-daemon 217.6 MiB of 512 (42.5%). No service exceeded 80% of its limit.

## Why

- ABS before OSM: the OSM load assigns each building to a mesh block, so `ref.mesh_block` has to exist first. The ABS load also has a quick independent check (the `ogrinfo` count) that confirms the reference tables before the much larger OSM download.
- The schedule goes on only after the backfill and the checks are verified: a schedule requests five dates on every tick, and a tick on an unverified load would write hard-to-explain rows. That is what happened here: the schedule and the failure sensor were started after the 5 runs had succeeded and every check had exited 4 (advisory only), and not before.
- The raw tree is never touched: the ABS files were fetched once and are the record of what was loaded. Their sha256 values are in `meta.fetch_log` and now in `data/SOURCES.md`. Deleting or refetching them would make the load unrepeatable.
- The OSM sha cell holds both hashes because `ref.building_version` records the downloaded extract (`source_sha256`) and the filtered building file (`filtered_sha256`) separately. `meta.fetch_log` holds only the filtered hash, so the register is the one place that carries both next to the dataset.
- The ABS cells hold the zip hash, and `ref.abs_edition.mb_sha256` and `poa_sha256` differ from them by design. `shapefile_sha256` in `src/fire_exposure/load/abs.py` hashes the extracted shapefile component files, each prefixed by its suffix, not the zip. The two workbooks are hashed whole, so their hashes match the fetch log.

## How to check

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT count(*) FROM ref.mesh_block"'
```

Expected: `43322`.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT count(*) FROM ref.mesh_block WHERE geom IS NULL"'
```

Expected: `5`.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT count(*) FROM ref.postal_area"'
```

Expected: `385`.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT count(*) FROM ref.building_current"'
```

Expected: `388631`.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT count(*) FROM ref.building_current WHERE mb_code_2021 IS NULL"'
```

Expected: `387`.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -At -c "SELECT utc_date, count(*) FROM mart.exposure_daily GROUP BY 1 ORDER BY 1"'
```

Expected: one line per date, `2026-11-17|114`, `2026-11-18|57`, `2026-11-19|61`, `2026-11-20|95`, `2026-11-21|42` (369 rows in total). Hotspot rows for the same dates in `core.hotspot` are 4491, 4133, 4067, 4156 and 3002 (19849 in total).

```
ssh luminosity 'docker exec fire-exposure-code-1 fire-exposure check --date 2026-11-21; echo exit=$?'
```

Expected: `exit=4` for each of 2026-11-17, 18, 19, 20 and 21 (advisory rows only, no blocking failure). The advisory rows are `low_buildings_per_dwelling` on every date and `exposure_change_vs_previous_date` on 2026-11-18, 20 and 21.
```
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'
```

Expected: `daily_refresh` (cron `17 2 * * *`) shows `[RUNNING]`, and `osm_monthly`, `sp_catchup` and `verify_dea_weekly` show `[STOPPED]`.

```
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure'
```

Expected: `run_failure_alert` shows `[RUNNING]`; it is the only sensor.

```
uv run pytest -q tests/test_abs_fetch.py::test_sources_register_rows
```

Expected: 1 passed.

```
uv run pytest -q tests/test_osm_fetch.py::test_sources_row
```

Expected: 1 passed.

## Likely questions

- **Why 43322 mesh blocks and 5 without geometry?** The ABS mesh block file has 43322 features for state code 5 (368286 for all of Australia), and the loader read the same 43322. Five of them are non-spatial categories with no geometry in the boundary file. The independent `ogrinfo` count and the table count match.
- **What does a `fire-exposure check` exit of 4 mean?** Per the command's docstring, 0 means every check passed, 3 means a blocking check returned rows, and 4 means only advisory checks returned rows. All 5 dates exited 4 with no blocking failure: `srid_not_9473` and `buildings_exposed_above_poa_buildings` passed on every date. The advisory rows are `low_buildings_per_dwelling` (postcodes where OSM buildings per ABS dwelling is low or zero, such as postcode 0872 with 0 buildings; 27 to 64 rows per date) and, on 2026-11-18, 20 and 21, `exposure_change_vs_previous_date` (28 to 33 rows; postcodes at 10 km dropping to 0 or rising from 0 between adjacent dates in this 5-date load).
- **Why do the exposed totals differ so much between dates?** Hotspot counts are close (3002 to 4491), but the summed `buildings_exposed` is 5175 to 92529 (86145 on 2026-11-17, 92529 on 2026-11-20, 5175 to 6317 on the other three), and mart rows run from 42 to 114. No date had few hotspots. The evidence records no per-date cause beyond the `exposure_change_vs_previous_date` rows above, which fit fires moving between populated and unpopulated postcodes from day to day; this was not investigated further.
- **Why was 2026-11-20 run twice?** Its first exposure query ran 44 min 45 s and was cancelled, against 43 s to 61 s for the three earlier dates. The transform starts seconds after the date's hotspots load, before autovacuum has analyzed `core.hotspot`, so the planner has no statistics for the date and picks a nested loop with an unindexed `st_dwithin` filter. The 2026-11-21 run hit the same plan and finished after 40 min 48 s. The 2026-11-20 rerun (backfill `pmmeunwq`) ran after statistics existed and its exposure step took 120 s. Cause and fix: st-5424 (analyze `core.hotspot` after the hotspot load); not fixed in this story. Until it ships, each `daily_refresh` run takes about 40 min for its new date and still completes.
- **Why does the daemon memory limit matter?** The Dagster daemon has a 512 MiB limit and peaked at 217.6 MiB (42.5%) at 11:08:12Z, which includes the CLI processes run inside it for the backfill. The container is killed past its limit. Other peaks: postgis 474.4 MiB of 2048 (23.2%), code 1312.8 MiB of 6144 (21.4%), dagster-webserver 128.9 MiB of 512 (25.2%). No service reached 80% of its limit, no container was OOM-killed or restarted, and the sampler's observed interval was about 7 s, so a shorter spike can be missed. The code limit was raised from 4g to 6g by st-8518 after the OSM clip step read 3980.3 MiB of 4096 MiB (97.2%) in the earlier attempt.
- **Why does the load run inside the code container?** The container holds the shipped release, the GDAL tools (`ogrinfo` ran there too) and the database connection settings, so the load runs against the same code and settings as the scheduled runs.
- **Why does the schedule request five dates?** `definitions.py` has the daily schedule request the five previous UTC dates, oldest first, so late near-real-time rows are picked up. This story requested the same five dates by hand (2026-11-17 to 2026-11-21), checked them, and then started the schedule; its first tick is 2026-11-23T02:17:00Z.
- **What does the NULL `mb_code_2021` share mean?** It is the share of buildings that fall outside every mesh block: 387 of 388631, or 0.100%. A high share would point at a boundary or CRS problem. This one is under the 1% line, and the 387 are the ones the loader reports as `without mesh block`.
- **What happens when Geofabrik's latest link points at a file it does not yet serve?** `fetch-osm` resolves `australia-latest` by HEAD, then fails on the dated file's HTTP 404 and downloads nothing. This happened from about 06:24Z to 07:08Z on 2026-11-22 for `australia-261121.osm.pbf`, and the retry after it cleared worked. The command has no option to pick an older extract, so the only action is to wait and rerun. Follow-up st-deb5 adds a fallback to the newest served extract.
- **What happens on an OSM refresh?** A new `ref.building_version` row is written for the new extract and the old version stays recorded. `ref.building_current` is a view over the current version. The register cell for `osm_buildings` is then updated with the new date and both hashes.
