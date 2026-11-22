# 25 First full WA load on luminosity

## What changed

- `data/SOURCES.md`: the four ABS rows (`abs_mb_2021`, `abs_poa_2021`, `abs_mb_counts_2021`, `abs_mb_poa_2021`) and the `osm_buildings` row now carry a retrieved date (2026-11-22) and a sha256. They were written with `fire_exposure.source_register.upsert`, so only those cells changed. The `osm_buildings` cell reads `<source sha256> (filtered <filtered sha256>)`.
- `tests/test_abs_fetch.py`: `test_sources_register_rows` now requires a date in `retrieved` and a 64-character hex `sha256` for each ABS row, instead of requiring both to be empty.
- `tests/test_osm_fetch.py`: `test_sources_row` now also requires a date in `retrieved` and the `<64 hex> (filtered <64 hex>)` form in `sha256`. It failed before the row was filled.
- `docs/ops-log.md`: a new entry, 2026-11-22 First full WA load on luminosity, with counts and results.
- Live state on luminosity:
  - Release d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050 is shipped.
  - `ref.mesh_block` holds 43322 rows (5 without geometry), `ref.postal_area` 385, `ref.abs_edition` 1.
  - `ref.building_current` holds 388631 buildings (387 without a mesh block), from OSM extract 2026-11-21.
  - `mart.exposure_daily` holds 0 rows. The 5-date backfill (id `vxlphykv`) failed on all 5 runs at the `firms_raw` step, because the loader rejects the live FIRMS response for having no trailing newline. Follow-up: st-8907 fixes the FIRMS check; this story then reruns the backfill and starts the schedule.
  - The `daily_refresh` schedule and the `run_failure_alert` sensor are still off. The check exit codes for the 5 dates were not produced.

## Why

- ABS before OSM: the OSM load assigns each building to a mesh block, so `ref.mesh_block` has to exist first. The ABS load also has a quick independent check (the `ogrinfo` count) that confirms the reference tables before the much larger OSM download.
- The schedule goes on only after the backfill is verified: a schedule requests five dates on every tick, and a tick on an unverified load would write nothing useful or hard-to-explain rows. The backfill failed, so the schedule was left off.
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

Expected today: no rows, because the backfill failed before any hotspot data loaded. After the FIRMS loader defect is fixed and the backfill is rerun, one line per date is expected.

```
ssh luminosity 'docker exec fire-exposure-code-1 fire-exposure check --date 2026-11-21'
```

Expected today: not meaningful, there is no data for the date. Per the command's docstring a clean run exits 0.

```
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'
```

Expected today: `daily_refresh` (cron `17 2 * * *`) shows `[STOPPED]`, as do `osm_monthly`, `sp_catchup` and `verify_dea_weekly`.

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
- **What does a `fire-exposure check` exit of 4 mean?** Per the command's docstring, 0 means every check passed, 3 means a blocking check returned rows, and 4 means only advisory checks returned rows. No check was run in this story, so there is no result to read.
- **Why does the daemon memory limit matter?** The Dagster daemon has a 512 MiB limit and peaked at 221.0 MiB (43.2%), which includes the CLI processes run inside it for the backfill. The container is killed past its limit, so a real backfill with data is the step to watch. The code container is the one that came close: it peaked at 3980.3 MiB of 4096 MiB (97.2%) during the OSM clip step, and a follow-up (st-8518) covers it.
- **Why does the load run inside the code container?** The container holds the shipped release, the GDAL tools (`ogrinfo` ran there too) and the database connection settings, so the load runs against the same code and settings as the scheduled runs.
- **Why does the schedule request five dates?** `definitions.py` has the daily schedule request the five previous UTC dates, oldest first, so late near-real-time rows are picked up. This story requested the same five dates by hand (2026-11-17 to 2026-11-21) and did not start the schedule.
- **What does the NULL `mb_code_2021` share mean?** It is the share of buildings that fall outside every mesh block: 387 of 388631, or 0.100%. A high share would point at a boundary or CRS problem. This one is under the 1% line, and the 387 are the ones the loader reports as `without mesh block`.
- **What happens when Geofabrik's latest link points at a file it does not yet serve?** `fetch-osm` resolves `australia-latest` by HEAD, then fails on the dated file's HTTP 404 and downloads nothing. This happened from about 06:24Z to 07:08Z on 2026-11-22 for `australia-261121.osm.pbf`, and the retry after it cleared worked. The command has no option to pick an older extract, so the only action is to wait and rerun. Follow-up st-deb5 adds a fallback to the newest served extract.
- **What happens on an OSM refresh?** A new `ref.building_version` row is written for the new extract and the old version stays recorded. `ref.building_current` is a view over the current version. The register cell for `osm_buildings` is then updated with the new date and both hashes.
