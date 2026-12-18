# Ops log

## 2026-11-22 First deploy to luminosity

Story st-66d1 shipped main at `ecbd43d` (`ecbd43dc485a1cbeca90b0ee86c364e6bd48041b`) with `deploy/ship.sh`, then ran `systemctl --user enable --now fire-exposure`.

- **Setup before the deploy.**
  - Step H7: `/mnt/data/fire-exposure` and `/mnt/data/fire-exposure/pg` were created 1000:1000, mode 0755, through a root container (`docker run --rm --network none`), because sudo on luminosity needs a password. Jarrod approved this over the story's rule against using a root container. accu-tracker's data root was made the same way. `ship.sh` created `dagster/` and `~/logs/fire-exposure` as the login user.
  - Step H2: the `fire-exposure` item in the `luminosity` vault holds the five `.env.tpl` fields. The bind address is luminosity's tailnet IPv4, set by Jarrod at H2. This deviates from the design doc and st-20e4, which chose the LAN address because a tailnet bind fails when tailscaled is not up at boot; `Restart=on-failure` retries every 30 s, and `luminosity.local` cannot reach the UI when Tailscale is down. Follow-up story st-592f updates the design doc.
  - `KUMA_PUSH_URL` is empty: Jarrod dropped the Kuma monitor, and story st-d6af removes the Kuma code.
- **Ship.** `ship.sh` ran from 00:17:59 to 00:19:49 UTC, exited 0, and needed 1 attempt.
- **Unit.** `fire-exposure.service` is enabled and active, `systemd-analyze --user verify` reports nothing, and linger is on.
- **Containers.** Compose project `fire-exposure` runs 4 containers; postgis and code are healthy. The image is `fire-exposure:ecbd43dc485a1cbeca90b0ee86c364e6bd48041b`, and `current` points at `releases/ecbd43dc485a1cbeca90b0ee86c364e6bd48041b`.
- **Webserver.** HTTP 200 from lux at the luminosity host alias on `/` and `/server_info`. Port 3000 has one listener, on the tailnet address, not a wildcard.
- **Database.** `meta.schema_migrations` lists all 12 migrations at this commit (12 in the repo, 12 in the database, 0 missing). The `dagster` and `exposure` databases exist, so `init.sql` ran on first boot.
- **Restart test.** The check script recorded `failed`. Its reason: it counted one alert unit entry (`alert_units=1`), and that entry is a never-started `OnFailure` stub, not a fired alert, with no invocation and no journal lines. The restart itself took 6 s, ended with `Result=success`, and left the unit active with 4 healthy containers. Alert instances since the ship: 0. The restart did not fire an alert; the `failed` verdict comes from the stub being counted.
- **Other stacks.** 25 other containers before and 25 after, and 0 changed their StartedAt, 0 went missing and 0 appeared. env-health's compose project had 2 containers before and 2 containers after.
- **Dagster.** The code location loaded and the required daemons are healthy. 0 schedules and sensors are running, which story st-83f8 changes.
- **Evidence on luminosity.** `~/projects/fire-exposure/deploy-checks/2026-11-22-before.txt`, `-after.txt`, `-checks.txt` and `-summary.txt`.
- **Inventory.** `docs/handoffs/2026-11-standards-inventory-deploy.patch` records the stack in the standards repo's `inventory/luminosity.md` and `inventory/projects.md`, for Jarrod to apply (STANDARDS section 11).

## 2026-11-22 Nightly backups and restore test

Story st-0be7 installed the backup machinery from the working tree with `deploy/backup/install.sh` (the branch was unmerged, so `ship.sh` was not used). It touched no compose or `fire-exposure.service` state.

- **Timers.** Three user timers are enabled and listed by `systemctl --user list-timers`; `systemd-analyze --user verify` on the six units printed nothing.
  - `fire-exposure-backup.timer`: daily at 02:30 local.
  - `fire-exposure-logrotate.timer`: daily at 00:00 local.
  - `fire-exposure-restore-test.timer`: quarterly (`*-01,04,07,10-01 00:00:00`), next run 2027-01-01 00:00 AEDT.
- **Dump.** `fire-exposure-backup.service` ran once by hand: `Result=success`, exit 0, one `2026-11-22.dump` of 32272 bytes covering 10 tables in schemas meta, core and mart, plus a 207-byte `.counts` sidecar. Prune kept 1 and deleted 0. The dump runs inside the postgis container (`pg_dump` 17.5, matching server 17); the host's `pg_dump` is 16.15 and is not used.
- **Restore comparison.** `restore-test.sh` restored the dump into scratch database `exposure_restore_test`. Both the sidecar basis and `--live` basis printed PASS, with the same counts (identical source and restored in each run):

  | table | source | restored |
  | --- | ---: | ---: |
  | core.hotspot | 0 | 0 |
  | core.hotspot_slice | 0 | 0 |
  | mart.exposure_computed | 0 | 0 |
  | mart.exposure_daily | 0 | 0 |
  | mart.exposure_history | 0 | 0 |
  | mart.exposure_history_version | 0 | 0 |
  | meta.fetch_log | 0 | 0 |
  | meta.run | 0 | 0 |
  | meta.schema_migrations | 12 | 12 |
  | meta.verify | 0 | 0 |

  Only `meta.schema_migrations` held rows at this point, so the comparison is real for 12 rows and a structure check for the rest.
- **Tolerated `ref` errors.** 4 `pg_restore` errors, all mentioning `ref`, which is rebuilt from extracts and not dumped: 1 view creation (`relation "ref.building_version" does not exist`) and 3 foreign keys from `mart.exposure_computed`, `mart.exposure_history` and `mart.exposure_history_version` (`schema "ref" does not exist`). 0 errors of any other kind.
- **Quarterly restore unit.** `systemctl --user start fire-exposure-restore-test.service` ended `Result=success`, exit 0. Its journal holds the 4 tolerated error lines, the 10 per-table rows and the PASS summary line (rerun after the fix that prints them from the main shell), no failure line and no webhook value, and it posted one message to Discord. The scratch database no longer existed afterwards (0 rows in `pg_database`).
- **Logrotate.** `logrotate -d` against `~/.config/fire-exposure/logrotate.conf` exited 0 with no `error:` lines (the log glob matched no `.log` file yet). The same stanza against a throwaway `.log` in a temp dir exited 0 and rotated it to `.log.1` when forced.
- **Off-site.** The dumps are on luminosity's data disk only. The off-site copy is story st-6e43.

## 2026-11-22 First full WA load on luminosity

Story st-83f8 shipped the release, loaded the ABS reference data and the OSM buildings on luminosity, ran the 5-date Dagster backfill (2026-11-17 to 2026-11-21) and started the `daily_refresh` schedule and the `run_failure_alert` sensor. The work took three attempts. The first stopped at the ABS load (st-f985, st-3931), and the second loaded ABS and OSM and then failed all 5 backfill runs at `firms_raw` on the FIRMS trailing-newline check (fixed by st-8907). The third shipped main at `fccb6ec` and ran the backfill: the latest run for each of the 5 dates succeeded, `mart.exposure_daily` holds rows for every date (369 in total), and `fire-exposure check --date` exits 4 (advisory rows only, no blocking failure) for all 5. One date, 2026-11-20, needed a second one-partition backfill after its exposure query was cancelled at 44 min 45 s; the cause is filed as st-5424 and is not fixed here. All six story criteria are met; see the acceptance criteria bullet. The earlier figures are kept below as history.

- **Release.** `deploy/ship.sh d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050` (main at the time) ran from 06:20:30Z to 06:20:57Z and exited 0. `--dry-run` printed the 7 steps and exited 0. Migrations pending: none ("no migrations to apply", 12 rows in `meta.schema_migrations`, equal to the 12 migration files). All 4 fire-exposure containers were up afterwards (postgis and code healthy), `current` pointed at the shipped sha, `FIRE_EXPOSURE_GIT_SHA` in the code container matched, and `systemctl --user is-active fire-exposure` printed `active`. The host ran 29 containers before and 29 after, so other stacks were untouched.
- **Release (later ships).**
  - `b3abdb7` (`b3abdb719cd75885a04b0822bf9fd54da0b6d85a`) was shipped for st-8518 at about 09:20Z, before attempt 3. The code container then had `HostConfig.Memory` 6442450944 (6g) and `oom_kill` 0.
  - Attempt 3 shipped main at `fccb6ec` (`fccb6ecaf27ee89689ba4cf57bd972d8d57a77c6`, which includes st-8907 and st-8518). `deploy/ship.sh --dry-run` exited 0, and `deploy/ship.sh` ran from 10:09:40Z to 10:10:12Z and exited 0 ("no migrations to apply"). Afterwards `current` pointed at the shipped sha, `FIRE_EXPOSURE_GIT_SHA` in the code container matched, 4 fire-exposure containers were up (postgis and code healthy), `meta.schema_migrations` held 12 rows against 12 migration files, `ref.building_current` was still 388631, and the code container had `HostConfig.Memory` 6442450944 and OOMKilled false. The host ran 29 containers before and 29 after. All 4 schedules and the sensor were still STOPPED after the restart.
- **First attempt.** The first attempt shipped 192a3e0de61c084faf4bc2b1917f8616e997fbf1 (04:25:15Z to 04:25:38Z, exit 0, 29 containers before and after). It stopped at `load-abs` on `MB_2021_AUST_GDA2020.shp: no authoritative CRS found in .prj or .shp.xml, expected EPSG:7844`, because the mesh block `.prj` writes the EPSG code unquoted (st-f985). A scratch load then found a blank area on the non-spatial mesh blocks in the counts workbook, fixed in st-3931. Nothing was loaded in the first attempt (0 rows in `ref.mesh_block`, `ref.postal_area` and `ref.abs_edition`).
- **ABS fetch (first attempt, as_of 20261122T042845Z).** `fire-exposure ref fetch-abs` without `--yes` exited 1 in 2 s and printed the estimate: mesh block zip and postal area zip size unknown, counts workbook 15.1 MB, allocation workbook 18.6 MB, total unknown and counted as over the 200 MB threshold. With `--yes` it exited 0 in 17 s. The raw tree was 304M with one timestamp directory per dataset. The files were not fetched again and the raw tree was not touched.

  | dataset | sha256 | bytes |
  | --- | --- | ---: |
  | abs_mb_2021 | d855af24e898d355610cba930df7291f29d2d29eab83245e962c49dcf15a1895 | 228000896 |
  | abs_poa_2021 | 92182d5e491a2dc0d49bd282283722701eef8a347ae072c04c344b4aeac2c49a | 55939167 |
  | abs_mb_counts_2021 | 1ab520c2ff0e07ca88729258c30ee9f7a7133df113a81bac94812582f3b540a3 | 15147466 |
  | abs_mb_poa_2021 | e1b82115e4cb46691924f6aa996f928d3771596e1d015acc17efdd807bb12c2e | 18584662 |

- **ABS load.** `fire-exposure ref load-abs` ran inside the code container from 06:21:58Z to 06:23:39Z, rc 0, 101 s. Output: `loaded edition ASGS Edition 3 state 5`; `mesh blocks: 43322 (5 without geometry)`; `postal areas: loaded 385 of 387 selected; skipped: 9494, 9797`; `geometry repairs: 0`.
  - `ref.mesh_block` holds 43322 rows, 5 with `geom IS NULL`. An independent `ogrinfo` count of the landed mesh block zip with `STE_CODE21='5'` gives 43322 features (368286 unfiltered, whole of Australia). The two numbers match, and the 5 NULL-geometry rows are in both.
  - `ref.postal_area` holds 385 rows. The skipped postcodes 9494 and 9797 have no boundary in the postal area file. Geometry repairs: 0.
  - `ref.abs_edition` holds 1 row. Its `counts_sha256` and `allocation_sha256` equal the `meta.fetch_log` values above. Its `mb_sha256` (6be9a3ae15366c821b65af16593b2ae8049d8554df36ae55d45952e2d339d38c) and `poa_sha256` (3a77f52f82bb32ebba7c0d4ba6f60e5899003b8621e6dc03f18c028537515f85) differ from the `meta.fetch_log` zip hashes by design. `shapefile_sha256` in `src/fire_exposure/load/abs.py` hashes the extracted shapefile component files, each prefixed by its suffix, not the zip, while the two workbooks are hashed whole, so their hashes match.
- **OSM, segment 1 stop.** The first OSM attempt exited 1 in 18 s with `latest extract: australia-261121.osm.pbf` then `HEAD .../australia-261121.osm.pbf failed: HTTP 404`. Geofabrik's `australia-latest` link redirected (307) to that dated file while the directory page listed it, and the file returned HTTP 404 from two networks from about 06:24Z to 07:08Z. The 261120 file returned 200 throughout. Nothing was downloaded and no workaround was applied, because `fetch-osm` has no option to choose an extract. The 404 had cleared when the retry ran. Follow-up st-deb5 adds a fallback to the newest served extract.
- **OSM, retry.**
  - Estimate (`fire-exposure ref fetch-osm`, default 200 MB threshold, 07:13:03Z): rc 1 in 3 s. It printed `latest extract: australia-261121.osm.pbf`, the file at 977.0 MB, `estimated download 977.0 MB (threshold 200 MB)` and `refusing to download: over the threshold. Re-run with --yes to download.`
  - Fetch (`fire-exposure ref fetch-osm --yes --threshold-mb 1500`, started 07:13:11Z): rc 0 in 291 s, printed `building version 1`. The landed filtered file is `raw/osm_buildings/20261121T212051Z/australia-261121.wa-buildings.osm.pbf`, 15837755 bytes. The full 977005427 byte extract and a copy of the filtered file are under `interim/osm_buildings`.
  - Load (`fire-exposure ref load-osm`, 07:18:13Z to 07:18:58Z): rc 0 in 45 s. Output: `loaded building version 1`; `buildings: 388631 (388094 polygons, 537 points)`; `without mesh block: 387`.
  - `ref.building_version` holds 1 row: version_id 1, extract_date 2026-11-21, source_sha256 96c8b54f512cd2133cadf54d02c352cf5d56fbeaf877ec570430dd7e7c04a43b, filtered_sha256 1e5ac5c606cb93b92d4bc74f37d7b9fc0c8f9ace27eecbb52ea01bf11fd80fc8, row_count 388631. `meta.fetch_log` holds one `osm_buildings` row (as_of 20261121T212051Z, sha256 equal to the filtered_sha256, 15837755 bytes).
  - `ref.building_current` holds 388631 rows. 387 have a NULL `mb_code_2021` (0.100%, 387 of 388631, equal to the loader's `without mesh block: 387`). That is not above 1%, so no story was needed for it.
- **Dagster backfill (attempt 2, history, failed).** Backfill `vxlphykv` failed at `firms_raw` and was fixed by st-8907; attempt 3 is the next bullet. The 5 dates were 2026-11-17 to 2026-11-21. Before the backfill `daily_refresh`, `osm_monthly`, `sp_catchup` and `verify_dea_weekly` were STOPPED and `run_failure_alert` was STOPPED. Backfill id `vxlphykv` (`daily_assets`, started 07:20:21Z, bulk action COMPLETED, meaning all 5 runs were launched). All 5 runs ended FAILURE at the step `firms_raw`; `hotspots` and `exposure_daily` never started.

  | partition | start (UTC) | end (UTC) | duration | status | body chars |
  | --- | --- | --- | ---: | --- | ---: |
  | 2026-11-17 | 07:20:36.98 | 07:20:49.88 | 12.9 s | FAILURE | 154913 |
  | 2026-11-18 | 07:20:44.04 | 07:20:50.81 | 6.8 s | FAILURE | 153577 |
  | 2026-11-19 | 07:20:55.71 | 07:21:02.59 | 6.9 s | FAILURE | 148414 |
  | 2026-11-20 | 07:20:58.84 | 07:21:05.28 | 6.4 s | FAILURE | 187972 |
  | 2026-11-21 | 07:21:06.995 | 07:21:13.76 | 6.8 s | FAILURE | 127567 |

  - Every run raised `FirmsTruncatedError: GET https://firms.modaps.eosdis.nasa.gov/api/area/csv/***/VIIRS_NOAA20_NRT/112.5,-35.5,129.1,-13.5/1/<date>: body does not end with a newline (N chars)`, where N is the body size in the last column above. The key is masked in the log.
  - Cause: `src/fire_exposure/sources/firms.py` rejects any response whose body does not end with a newline (`not text.endswith("\n")`). A diagnostic GET from inside the code container for 2026-11-21 and 2026-11-17 returned 127567 and 154913 characters, no trailing newline, no CRLF, and a complete last row. The live FIRMS area CSV response has no trailing newline, so the truncation check rejects every real response. This is a loader defect and it was not fixed in this story. Follow-up: st-8907.
  - `meta.run` holds 5 rows (kind backfill, status failed, failed step `fetch:VIIRS_NOAA20`, one per date, git_sha d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050). `core.hotspot` holds 0 rows, `mart.exposure_daily` holds 0 rows for all 5 dates, `meta.fetch_log` holds 0 FIRMS rows. `mart.exposure_computed` was not read, because no run reached `exposure_daily`.
  - `fire-exposure check --date <date>` was not run for any of the 5 dates, because there is no data to check, so there is no exit code to report.
  - At the end of attempt 2, `daily_refresh` (cron `17 2 * * *`) and `run_failure_alert` were not switched on. No alert was raised.
- **Dagster backfill (attempt 3).** Backfill `incyuanw` (`daily_assets`, 2026-11-17, 18, 19, 20 and 21, launched 10:15:00Z, bulk action COMPLETED). Before it, the 4 schedules and the sensor were STOPPED, `meta.run` held 5 rows (attempt 2), and `core.hotspot` and `mart.exposure_daily` held 0 rows. Runs started 2 at a time. Run durations are end minus start; the counting run is the latest run for the date.

  | partition | counting run | start (UTC) | end (UTC) | duration | status |
  | --- | --- | --- | --- | ---: | --- |
  | 2026-11-17 | `54d83016` (incyuanw) | 10:15:12 | 10:17:40 | 148 s | SUCCESS |
  | 2026-11-18 | `3e2f9fba` (incyuanw) | 10:15:17 | 10:17:40 | 143 s | SUCCESS |
  | 2026-11-19 | `3fb77ead` (incyuanw) | 10:17:46 | 10:20:25 | 159 s | SUCCESS |
  | 2026-11-20 | `e7fcb071` (pmmeunwq) | 11:08:21 | 11:11:10 | 170 s | SUCCESS |
  | 2026-11-21 | `94dfd43d` (incyuanw) | 10:20:34 | 11:02:29 | 2515 s | SUCCESS |

  - **2026-11-20 rerun.** The first 2026-11-20 run, `2753ab8a` (incyuanw, 10:17:49Z), ended FAILURE at 11:03:48Z. The `exposure_daily` step (one SQL statement, running since 10:19:02Z) was cancelled with `pg_cancel_backend` on our own exposure database backend at 11:03:47Z, after 44 min 45 s; its `meta.run` row is `failed`, failed step `exposure`. That run stays as history. A one-partition backfill `pmmeunwq` for 2026-11-20 was launched at 11:08:07Z and its run `e7fcb071` succeeded (exposure step 11:08:56Z to 11:10:56Z, 120 s). Backfill `incyuanw` and backfill `pmmeunwq` are both COMPLETED. `core.hotspot` for 2026-11-20 held 4156 rows before and after the rerun (sensor-day slice replacement).
  - **Slow exposure step.** The 2026-11-21 exposure step ran 10:21:28Z to 11:02:16Z (40 min 48 s). The three earlier exposure steps took 52 s, 43 s and 61 s (2026-11-17, 18, 19). The cause: the exposure transform for a date starts seconds after that date's hotspots are loaded, before autovacuum has analyzed `core.hotspot`. With no `pg_stats` entry for the date the planner estimates 1 hotspot row, and the exposed CTE becomes a nested loop over every building and radius (388631 x 3 rows) with `st_dwithin` as an unindexed join filter. With statistics it uses the `hotspot_geom_gist` index. `EXPLAIN` for 2026-11-22 (not yet in `pg_stats`) showed the slow plan, and `EXPLAIN` for 2026-11-19 and 2026-11-20 (in `pg_stats`) showed the indexed plan. With statistics, the 2026-11-20 exposure step run alone took 120 s. The postgis container is capped at 1 CPU and was at 100 to 104% CPU during the slow steps; no error, OOM kill or restart occurred. Filed as story st-5424 (analyze `core.hotspot` after the hotspot load) and not fixed in st-83f8. Until it ships, each `daily_refresh` run takes the slow path for its new date (about 40 min at current hotspot counts) and still completes.
  - **Per-date data** (2026-11-22, after the backfills). The exposed total is the sum of `buildings_exposed` over all postcodes and radii in `mart.exposure_daily`. The `meta.run` column gives the status of the rows for the counting run; `fire-exposure check --date <date>` exit codes are 0 clean, 4 advisory only, 3 blocking, 1 error.

    | date | `core.hotspot` rows | `mart.exposure_daily` rows | exposed total | `meta.run` status | `check` exit | advisory failures (rows) |
    | --- | ---: | ---: | ---: | --- | ---: | --- |
    | 2026-11-17 | 4491 | 114 | 86145 | 3 succeeded | 4 | `low_buildings_per_dwelling` 64 |
    | 2026-11-18 | 4133 | 57 | 5857 | 3 succeeded | 4 | `exposure_change_vs_previous_date` 33, `low_buildings_per_dwelling` 32 |
    | 2026-11-19 | 4067 | 61 | 6317 | 3 succeeded | 4 | `low_buildings_per_dwelling` 32 |
    | 2026-11-20 | 4156 | 95 | 92529 | 3 succeeded (rerun) | 4 | `exposure_change_vs_previous_date` 29, `low_buildings_per_dwelling` 49 |
    | 2026-11-21 | 3002 | 42 | 5175 | 3 succeeded | 4 | `exposure_change_vs_previous_date` 28, `low_buildings_per_dwelling` 27 |

  - **Totals.** `core.hotspot` 19849 (rows exist only for these 5 dates), `mart.exposure_daily` 369 (114 + 57 + 61 + 95 + 42), `mart.exposure_computed` 5 (1 per date), `meta.run` 23 (5 attempt-2 failed, 17 succeeded, 1 failed exposure row from the cancelled run; none running), Dagster runs 11 (SUCCESS 5, FAILURE 6: the 5 attempt-2 runs and `2753ab8a`). No date has zero `mart.exposure_daily` rows, and no check exited 3 or 1.
  - **Check output.** The blocking checks `srid_not_9473` and `buildings_exposed_above_poa_buildings` pass on all 5 dates, as do `nrt_slice_after_sp_fetch` and `hotspot_count_above_p99` (advisory). `low_buildings_per_dwelling` lists postcodes where OSM buildings per ABS dwelling is low or zero (for example postcode 0872 with 0 buildings). `exposure_change_vs_previous_date` compares adjacent dates in this 5-date backfill; for 2026-11-18 and 2026-11-21 it lists postcodes at 10 km dropping to 0, and for 2026-11-20 it lists rises from 0. Both are advisory by design. The raw output is saved on luminosity under `load-checks/`, with no secrets in it.
- **Schedule and sensor.** After the 5 runs succeeded and every check exited 4, `dagster schedule start daily_refresh` and `dagster sensor start run_failure_alert` ran at 11:18:18Z. `daily_refresh` (cron `17 2 * * *`) is RUNNING and `run_failure_alert` is RUNNING (the only sensor). `osm_monthly`, `sp_catchup` and `verify_dea_weekly` were left STOPPED. The next tick of `daily_refresh`, read from the webserver `futureTicks`, is 2026-11-23T02:17:00Z. No tick has happened yet, so no scheduled run has been observed. Dagster held 11 runs before and 4 minutes after the start, so no run was launched. The daemon container stayed running (RestartCount 0, OOMKilled false, 118 MiB of 512 MiB at the last sample).
- **Resources (attempt 2).** These are the figures from the failed attempt-2 backfill, kept as history; the attempt-3 figures follow.

  | measure | before (06:20Z) | after (07:21Z) |
  | --- | --- | --- |
  | `df -h /mnt/data` | 7.3T size, 5.0T used, 2.3T avail, 69% | 7.3T size, 5.0T used, 2.3T avail, 69% |
  | raw | 304M (the ABS files, from attempt 1) | 319M |
  | interim | 8.0K | 947M |
  | dagster | 4.0K | 68K |
  | `pg_database_size('exposure')` | 16 MB | 62 MB after the ABS load, 181 MB after the OSM load |
  | dagster database | not measured | 9523 kB |

  Peak `docker stats` memory over the whole story, from two sampler windows on luminosity: 06:21:23Z to 06:38:17Z (segment 1, stopped by the orchestrator at 06:38:19Z) and 07:10:39Z to 07:21:56Z (segment 2, stopped at 07:21:58Z at the end of the Dagster step). Both samplers were stopped and none is running. The nominal interval was 5 s and observed samples were about every 7 s per container, so a short spike can be missed. The larger of the two windows is shown.

  | service | peak (MiB) | mem_limit (MiB) | 80% of limit (MiB) | used |
  | --- | ---: | ---: | ---: | ---: |
  | postgis | 441.0 | 2048 | 1638.4 | 21.5% |
  | code | 3980.3 | 4096 | 3276.8 | 97.2% |
  | dagster-webserver | 128.1 | 512 | 409.6 | 25.0% |
  | dagster-daemon | 221.0 | 512 | 409.6 | 43.2% |

  The code container exceeded 80% of its limit: 3980.3 MiB at 07:16:53Z, during the osmium clip step of the OSM fetch (it stayed between 2174 and 3395 MiB until 07:17:42Z, dipped to 63.7 MiB at 07:17:49Z, read 2185 MiB at 07:17:56Z, and was about 54 MiB from 07:18:03Z, after the fetch ended at 07:18:02Z). The container was not OOM-killed (OOMKilled false, restart count 0) and stayed healthy. `docker stats` usage can include page cache from reading the 977 MB extract, so the figure is an upper bound on anonymous memory. The cgroup counters read afterwards show memory.peak at the 4 GiB limit, 682 `max` events (reclaim at the limit) and 0 OOM kills. Follow-up: st-8518. The daemon peak includes the Dagster CLI processes run inside it for the backfill and listings. postgis, dagster-webserver and dagster-daemon stayed under 80%.
- **Resources (attempt 3).** Measured on luminosity at 11:22Z on 2026-11-22, after the backfills and the schedule start.

  | measure | value |
  | --- | --- |
  | `df -h /mnt/data` | 7.3T size, 5.0T used, 2.3T avail, 69% |
  | raw | 321M |
  | interim | 947M |
  | dagster | 392K |
  | `pg_database_size('exposure')` | 188 MB |
  | `pg_database_size('dagster')` | 11 MB |

  The `pg` data directory size was not recorded (the directory is not readable by the login user).

  Peak `docker stats` memory in attempt 3, from one sampler on luminosity (10:11:15Z to 11:22:17Z, 606 samples per container). The nominal interval was 5 s and the observed interval was about 7 s (572 gaps of 7 s, 30 of 8 s, 3 of 6 s), so a spike shorter than about 7 s can be missed. The sampler was stopped at 11:22:17Z and none is running. The code `mem_limit` is now 6g.

  | service | peak (MiB) | peak time (UTC) | mem_limit (MiB) | 80% of limit (MiB) | used |
  | --- | ---: | --- | ---: | ---: | ---: |
  | postgis | 474.4 | 10:19:28Z | 2048 | 1638.4 | 23.2% |
  | code | 1312.8 | 10:16:12Z | 6144 | 4915.2 | 21.4% |
  | dagster-webserver | 128.9 | 10:11:51Z | 512 | 409.6 | 25.2% |
  | dagster-daemon | 217.6 | 11:08:12Z | 512 | 409.6 | 42.5% |

  No service exceeded 80% of its limit; the highest is the daemon at 42.5%, so no discovered-work story is needed for memory. At 11:22Z all four containers had OOMKilled false, RestartCount 0 and status running (postgis and code healthy), and the cgroup `memory.events` for code and postgis read `oom` 0, `oom_kill` 0, `max` 0 and `high` 0.
- **Queries.**

  ```sql
  SELECT count(*) FROM ref.mesh_block;                          -- 43322
  SELECT count(*) FROM ref.mesh_block WHERE geom IS NULL;       -- 5
  SELECT count(*) FROM ref.postal_area;                         -- 385
  SELECT count(*) FROM ref.building_current;                    -- 388631
  SELECT count(*) FROM ref.building_current
   WHERE mb_code_2021 IS NULL;                                  -- 387
  SELECT * FROM ref.building_version;                           -- 1 row
  SELECT dataset, as_of, sha256, bytes FROM meta.fetch_log
   WHERE dataset LIKE 'abs_%' OR dataset = 'osm_buildings' ORDER BY dataset;
  SELECT utc_date, count(*), sum(buildings_exposed)
    FROM mart.exposure_daily GROUP BY 1 ORDER BY 1;
  -- 2026-11-17 114 86145, 2026-11-18 57 5857, 2026-11-19 61 6317,
  -- 2026-11-20 95 92529, 2026-11-21 42 5175 (369 rows in total)
  SELECT utc_date, count(*) FROM core.hotspot GROUP BY 1 ORDER BY 1;
  -- 4491, 4133, 4067, 4156, 3002 (19849 in total)
  ```

  Check and schedule commands, run from the login shell on luminosity:

  ```
  docker exec fire-exposure-code-1 fire-exposure check --date 2026-11-21   # exit 4 for each of the 5 dates
  docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure
  docker exec fire-exposure-dagster-daemon-1 dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure
  ```

  The schedule and sensor were started with `dagster schedule start daily_refresh` and `dagster sensor start run_failure_alert` inside the daemon container; the full flags of those two calls were not recorded.

- **Acceptance criteria.** All six are met.
  1. Met. `ref.mesh_block` holds 43322 rows, equal to the ABS WA mesh block count of 43322 (`ogrinfo`, `STE_CODE21='5'`), 5 of them without geometry in both.
  2. Met. `ref.postal_area` holds 385 rows, `ref.building_current` holds 388631, and 387 have a NULL `mb_code_2021` (0.100%, under 1%), so no story was filed for the share.
  3. Met. `mart.exposure_daily` holds rows for each of the 5 latest dates (2026-11-17 to 2026-11-21: 114, 57, 61, 95 and 42), and `fire-exposure check --date` exits 4 for all 5 (advisory rows only, no blocking failure).
  4. Met. `daily_refresh` is RUNNING (cron `17 2 * * *`) and its next tick is 2026-11-23T02:17:00Z. No scheduled tick has been observed yet. `run_failure_alert` is RUNNING; the other 3 schedules are STOPPED.
  5. Met. The ABS rows and the `osm_buildings` row in `data/SOURCES.md` carry a retrieved date and a sha256; `tests/test_abs_fetch.py::test_sources_register_rows` and `tests/test_osm_fetch.py::test_sources_row` check this.
  6. Met. `docs/walkthroughs/25-first-load.md` exists with the four headings What changed, Why, How to check and Likely questions.

  Open follow-ups: st-5424 (slow exposure plan for a newly loaded date), st-deb5 (Geofabrik fallback) and the advisory check rows above.
- **Register.** `data/SOURCES.md` rows for the four ABS datasets and `osm_buildings` now carry retrieved dates and sha256. The `osm_buildings` cell holds `<source sha256> (filtered <filtered sha256>)`, with retrieved date 2026-11-22.

## 2026-11-22 Code container memory measurement

Story st-83f8 saw `docker stats` for the code container read 3980.3 MiB of its 4 GiB limit (97.2%) during the OSM extract step, with `memory.peak` 4294967296, `memory.events` max 682 and oom_kill 0. `docker stats` includes page cache, so it does not say how much anonymous memory osmium needs. Story st-8518 measured the anonymous figure separately for the two osmium commands that `fire-exposure ref fetch-osm` runs, to choose the code container `mem_limit`.

- **Preflight.** All 4 `fire-exposure` containers were up (postgis and code healthy); the only processes in the code container were the Dagster code server and its gRPC child, with 0 osmium processes. Code container before the runs: `memory.max` 4294967296, `memory.current` 391913472, `memory.peak` 4294967296, `memory.events` max 682, oom 0, oom_kill 0. `free -m` on luminosity: 15769 total, 10181 available.
- **Method.** The code container ran both commands against the existing Australia extract `australia-261121.osm.pbf` (977.0 MB, not downloaded again), one at a time, with `-v` added and otherwise the arguments `clip_and_filter` uses. Output went to a new scratch directory under `interim/osm_buildings`, outside the raw tree, which was removed afterwards. Nothing under the raw tree was written, and the 3 existing items in `interim/osm_buildings` were unchanged (same names, sizes and times).
  - Extract: `osmium extract --bbox=112.5,-35.5,129.1,-13.5 --strategy=smart --overwrite -o clipped.osm.pbf australia-261121.osm.pbf` (the WA bbox from `areas.toml`).
  - Filter: `osmium tags-filter --overwrite -o filtered.osm.pbf clipped.osm.pbf 'nwr/building!=no'`.
  - a. osmium's own `-v` "Peak memory used" line. This is osmium's peak virtual size (`VmPeak`), an upper bound for that one process, not a resident or anonymous figure.
  - b. A sampler reading `VmHWM` and `VmRSS` from `/proc/<osmium pid>/status` every 1 s, keeping the maximum.
  - c. A sampler reading `anon`, `file`, `active_file` and `inactive_file` from the container's `memory.stat`, and `memory.current` and `memory.swap.current`, every 1 s, keeping the maximum of each.
  - d. A Python wrapper using `subprocess` that printed `resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss` (KiB on Linux), one process per command.
- **Repeat.** The extract ran twice. The first run lost its method b, c and d output to a truncated terminal capture, so it was repeated with the samplers saved. Run 1 reported 4140 MBytes in `-v` and run 2 reported 4177 MBytes. The figures below are from run 2 (and the filter's single run). The filter ran on the clipped file from run 2.
- **Figures** (MiB unless stated):

  | figure | extract | filter |
  | --- | ---: | ---: |
  | osmium `-v` peak (`VmPeak`) | 4177 | 2447 |
  | `VmHWM` max | 3899.3 | 2181.8 |
  | `VmRSS` max | 3888.9 | 2152.8 |
  | cgroup anon peak (resident) | 3976.0 | 2189.6 |
  | cgroup swap peak | 164.4 | 164.2 |
  | cgroup anon plus swap peak | 4140.2 | 2353.8 |
  | cgroup file peak | 893.3 | 288.9 |
  | cgroup active_file peak / inactive_file peak | 140.8 / 836.8 | 6.0 / 282.8 |
  | cgroup `memory.current` peak | 4096.0 | 2498.4 |
  | anon at the moment of peak `memory.current` | 3465.0 | 2189.6 |
  | `ru_maxrss` | 3899.3 (3992916 KiB) | 2181.8 (2234116 KiB) |
  | wall time | 72.0 s | 12.4 s |
  | output size | 116882071 bytes (111.5 MiB) | 15837755 bytes (15.1 MiB) |

  - The container's idle baseline was 81.4 MiB anon and 125.5 MiB swap before the extract (42.5 MiB anon and 164.2 MiB swap before the filter). These are included in the cgroup figures.
  - During the extract `memory.current` sat at the 4096 MiB limit from about 25 s to the end, resident anon held near 3900 MiB, and the kernel reclaimed page cache and swapped (container swap rose from 125.5 to 164.4 MiB). The resident anon figure is therefore bounded by the limit; the anon plus swap figure (4140.2 MiB) is the anonymous demand. The cgroup figure includes about 207 MiB of idle baseline (81.4 MiB anon and 125.5 MiB swap), and `VmHWM` for osmium alone peaked at 3899.3 MiB. osmium's `-v` figure (4140 to 4177 MBytes) is its peak virtual size (`VmPeak`), a different quantity, and is only the same order of magnitude as the anonymous demand.
  - The filtered file is 15837755 bytes, the same size as the existing `australia-261121.wa-buildings.osm.pbf`.
  - The `memory.peak` file read 4294967296 before, between and after the runs. It was already at the limit before this story, and the cgroup mount is read-only in the container so it cannot be reset; it carries no information about these runs.
- **OOM counters.** `memory.events` oom_kill was 0 before and 0 after both commands (oom 0 before and after). `max` rose from 682 to 3106 (1617 after the first extract run, 3106 after the second, no change during the filter) and `sock_throttled` from 0 to 10, which shows the 4 GiB limit was reached and reclaim engaged without a kill.
- **Host memory when the limit was chosen.** `free -m` on luminosity: 15769 total, 5343 used, 10425 available, swap 3285 of 8191 used.
- **Choice.** The anonymous peak is 4140.2 MiB (extract, anon plus swap). The smallest whole-gigabyte limit with that peak at or below 80% is 6g: 4140.2 MiB is 67.4% of 6144 MiB, and 80.9% of the 5120 MiB that 5g gives. Using the resident anon figure alone (3976.0 MiB, bounded by the limit) would give 5g (77.7% of 5120 MiB), but that figure was squeezed by the limit, so the swapped anon is counted. osmium's `-v` peak virtual size (`VmPeak`) of 4177 MBytes is 81.6% of 5120 MiB and 68.0% of 6144 MiB, an upper bound for the osmium process that is consistent with this result. The choice rests on the 4140.2 MiB figure alone. The limit takes effect at the next ship. The stack's limits become 6g, 2g, 512m and 512m, 9 GiB in total against 10425 MiB available, and the limits are caps rather than steady use.
- **Limit change.** The code container `mem_limit` changes from 4g to 6g. When it was set, luminosity had 10425 MiB of memory available. The measured anonymous peak of 4140.2 MiB is 67.4% of the new 6144 MiB limit (4140.2 / 6144), which is at most 80%. The code container `cpus` stays 1.5. `deploy/compose.yaml` and `tests/test_deploy_config.py` carry the change. The limit takes effect when main is next shipped with `deploy/ship.sh`; it has not been shipped at the time of writing.

## 2026-11-22 Exposure plan for a newly loaded date

Story st-83f8 saw the exposure step for 2026-11-20 run 44 min before it was cancelled, and the one for 2026-11-21 took 41 min, while 2026-11-17 to 19 took 52 to 61 s. A rerun at 11:08Z with current statistics took 120 s for the 2026-11-20 exposure step. Story st-5424 found the cause and changed the loader.

- **Symptom.** Exposure step times: 2026-11-20 44 min (cancelled), 2026-11-21 41 min, 2026-11-17 to 19 52 to 61 s, 2026-11-20 rerun at 11:08Z 120 s.
- **Cause.** The daily asset loads a date's hotspots, then `compute_exposure` plans `exposure_daily.sql` seconds later, before autovacuum has analyzed `core.hotspot`. With no `pg_stats` entry for the new `utc_date`, the planner estimates 1 hotspot row. In the exposed CTE it then chooses a Nested Loop Semi Join over every building and radius (388631 x 3 rows) against a Materialize of the date's hotspots, with `st_dwithin` as an unindexed join filter. That is about 4 billion distance calls for 3589 passing hotspots on the 1 CPU postgis container. With statistics the planner uses an index scan on `hotspot_geom_gist`.
- **Evidence.**
  - Autoanalyze of `core.hotspot` ran at about :06 past each minute, 3 autoanalyzes in the run.
  - The 2026-11-20 exposure step started 10:19:02Z, 4 s before the analyze that first included that date.
  - The 2026-11-19 exposure step started 10:19:07Z and took 61 s.
  - The 2026-11-21 exposure step started 10:21:28Z, before the 10:22:06Z analyze.
  - `EXPLAIN` for a date not yet in `pg_stats` (2026-11-22) showed the slow plan.
  - Every `daily_refresh` tick computes exposure for a date loaded seconds earlier, so every daily run took this path. Peak-season hotspot counts would push it to hours.
- **Fix.** `replace_slice` runs `ANALYZE core.hotspot` as its own autocommit statement after the slice transaction commits, outside the `compute_exposure` transaction. `ANALYZE` holds `ShareUpdateExclusiveLock` until commit and that lock conflicts with itself, so inside the exposure transaction it would serialize two concurrent runs. It also runs for unchanged and empty slices. A failed `ANALYZE` logs a warning and does not fail the load. The cost is small because `ANALYZE` samples a fixed number of rows.
- **Test.** `tests/test_hotspot_analyze.py`.
- **Deployment.** The fix takes effect when main is next shipped with `deploy/ship.sh`; it has not been shipped at the time of writing.
- **Correction (st-38b3).** ANALYZE alone did not restore the indexed plan. See "2026-11-22 Exposure transform probes the building index" below.

## 2026-11-22 Exposure transform probes the building index

Story st-38b3 changed `exposure_daily.sql` so that each passing hotspot and radius probes the building partition GiST index. This entry corrects the st-5424 entry above.

- **Symptom.** 2021-02-02 run alone: exposure step 229 s for 533 hotspots. The first 2020-07 dates of the st-a4a6 backfill (2 concurrent runs): 516 to 963 s each. NRT dates with 2000 to 4400 hotspots: 40 min or more per daily_refresh run. The 365-date backfill projected at 35 to 90 h, so its queued runs were cancelled after 13 dates.
- **Correction to the st-5424 entry.** ANALYZE alone did not restore the indexed plan. Statistics were fresh: `core.hotspot` last_analyze 13:43:39Z, after the 2021-02-02 slice commit, with the date's index scan estimated at 533 rows. The planner still estimated the passing-hotspot filter at 1 row and chose a Nested Loop Semi Join over 388631 x 3 building and radius rows, with st_dwithin as an unindexed join filter. A plan-only EXPLAIN for 2026-11-19 (4063 hotspots) gave the same shape. The 1-row estimate comes from the instrument and confidence expressions in the filter, which have no statistics and get default selectivity, so it does not depend on statistics freshness. Missing `pg_stats` for a new date was not the whole cause.
- **Fix.** The date's passing hotspots are a MATERIALIZED CTE (`passing_set`). `nearby` joins them with each radius to the buildings through the partition's GiST index. `exposed` counts each building once per radius by DISTINCT, and `hit` counts distinct hotspots from the same set. `passing`, `buffer_union` and the dwellings calculation are unchanged. The cost grows with the date's passing hotspots, not with the building table or the number of dates loaded.
- **Test.** `tests/test_exposure_plan.py`: the plan with analyzed statistics and an underestimated filter (3 and 10 loaded dates), and the plan with and without ANALYZE after a load. Each case asserts a GiST index scan on the building partition, no Nested Loop with an st_dwithin join filter, and no seq scan of the partition. All 4 failed against the previous SQL and pass now. The existing exposure tests pass unchanged.
- **Method.** A read-only script in `load-checks/st-38b3/` on luminosity ran the new SQL in the code container, with the parameters `compute_exposure` passes, inside one transaction that was rolled back, so nothing was written.
  - Preconditions: no Dagster run active, no other active exposure statement, outside the daily_refresh window (checks at 16:36Z to 16:38Z), and for both dates the mart run finished after the latest slice load (2021-02-02: slice 13:43:39Z, run 13:47:48Z; 2026-11-17: slice 10:15:34Z, run 10:17:17Z).
  - Comparison: EXCEPT ALL in both directions against `mart.exposure_current` for every Postal Area and radius, plus the history checksum against the latest `mart.exposure_history_version`.
  - Timing: `EXPLAIN (ANALYZE, BUFFERS)`, 3 runs for 2021-02-02 and 1 for the NRT date. The NRT date is 2026-11-17, the densest loaded NRT date by passing hotspots.
- **Results.**
  - Passing hotspots per NRT date: 2026-11-17 4357, 2026-11-18 3648, 2026-11-19 3515, 2026-11-20 3589, 2026-11-21 2386. 2021-02-02: 518.
  - 2021-02-02: 33 new rows and 33 mart rows, rows only in new 0 and only in mart 0, checksum equal.
  - 2026-11-17: 114 new rows and 114 mart rows, rows only in new 0 and only in mart 0, checksum equal.
  - 2021-02-02 Execution Time: 10.94 s, 10.55 s and 11.27 s, median 10.94 s. Against 229 s for the previous form, that is 21 times faster.
  - 2026-11-17 Execution Time: 5.44 s for 4357 passing hotspots.
- **Plans.** The old form for 2021-02-02 (plan-only, from the st-a4a6 check):

```
Nested Loop Semi Join  (cost=253.15..14642890.04 rows=1166 width=16)
  Join Filter: st_dwithin(b.geom, h.geom, (r.radius_m)::double precision)
  ->  Nested Loop  (cost=0.00..39863.78 rows=1165893 width=194)
        ->  Seq Scan on building_v1 b  (cost=0.00..16545.89 rows=388631 width=190)
        ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4)
  ->  Materialize  (cost=253.15..11875.37 rows=1 width=32)
        ->  Bitmap Heap Scan on hotspot h  (cost=253.15..11875.36 rows=1 width=32)
              ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..253.15 rows=533 width=0)
```

  The new form for 2021-02-02:

```
CTE passing_set
  ->  Bitmap Heap Scan on hotspot h_1  (cost=443.04..12465.21 rows=1 width=73) (actual time=0.365..5.517 rows=518 loops=1)
        Recheck Cond: (utc_date = '2021-02-02'::date)
        ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..443.04 rows=540 width=0) (actual time=0.209..0.209 rows=533 loops=1)
CTE nearby
  ->  Nested Loop Left Join  (cost=5.00..2327.90 rows=1166 width=51) (actual time=0.629..7085.716 rows=1348409 loops=1)
        ->  Nested Loop  (cost=4.71..1927.40 rows=1166 width=58) (actual time=0.595..1858.904 rows=1348409 loops=1)
              ->  Nested Loop  (cost=0.00..0.11 rows=3 width=68) (actual time=0.370..7.206 rows=1554 loops=1)
                    ->  CTE Scan on passing_set p  (cost=0.00..0.02 rows=1 width=64) (actual time=0.366..6.070 rows=518 loops=1)
                    ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.001 rows=3 loops=518)
              ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.129..1.062 rows=868 loops=1554)
                    ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.117..0.117 rows=1218 loops=1554)
        ->  Index Scan using mesh_block_pkey on mesh_block m_1  (actual time=0.003..0.003 rows=1 loops=1348409)
Execution Time: 10940.405 ms
```

  The new form for 2026-11-17:

```
CTE passing_set
  ->  Bitmap Heap Scan on hotspot h_1  (cost=443.04..93864.30 rows=7 width=73) (actual time=0.413..9.569 rows=4357 loops=1)
        Recheck Cond: (utc_date = '2026-11-17'::date)
        ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..443.04 rows=4468 width=0) (actual time=0.292..0.293 rows=4491 loops=1)
CTE nearby
  ->  Nested Loop Left Join  (cost=5.00..16294.72 rows=8161 width=51) (actual time=60.528..1032.613 rows=143042 loops=1)
        ->  Nested Loop  (cost=4.71..13491.55 rows=8161 width=58) (actual time=60.482..440.442 rows=143042 loops=1)
              ->  Nested Loop  (cost=0.00..0.55 rows=21 width=68) (actual time=59.781..74.037 rows=13071 loops=1)
                    ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=59.362..59.370 rows=3 loops=1)
                    ->  CTE Scan on passing_set p  (cost=0.00..0.14 rows=7 width=64) (actual time=0.139..4.285 rows=4357 loops=3)
              ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.014..0.026 rows=11 loops=13071)
                    ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.013..0.013 rows=15 loops=13071)
        ->  Index Scan using mesh_block_pkey on mesh_block m_1  (actual time=0.004..0.004 rows=1 loops=143042)
Execution Time: 5438.722 ms
```

  Neither new plan has a Seq Scan on building_v1 or an st_dwithin Join Filter. The `st_dwithin` condition appears only as a Filter on the bitmap heap scan of the building partition, after the index condition.
- **Deployment.** The fix takes effect when main is next shipped with `deploy/ship.sh`; it has not been shipped at the time of writing.

## 2026-11-22 Backfill of the 2020-21 WA season from FIRMS SP

Story st-a4a6 loaded the 365 daily partitions from 2020-07-01 to 2021-06-30 from FIRMS SP in two attempts. Attempt 2 was stopped after 15 dates because the exposure step was too slow. Attempt 3 ran after st-5424 and st-38b3 were shipped: 365 of 365 runs succeeded in 16619 s (4 h 37 min), with no retries and no blocking check failure.

- **Attempt 2 (stopped).**
  - Timing backfill jfqimhwv (2021-02-02, launched 13:43:14Z): run 274 s, fetch 6 s, load 2 s, exposure 229 s. SP slices MODIS 31, VIIRS_NOAA20 203 and VIIRS_SNPP 299 rows, 533 hotspots, no NOAA-21 slice. `core.hotspot` last_analyze was 13:43:39Z, after the slice commit.
  - Main backfill bxptqylm (launched 13:51:01Z, 365 runs with `dagster/priority` -1): at 15:15Z 13 partitions had succeeded and 0 had failed when its 350 QUEUED runs were cancelled with SAFE_TERMINATE (TerminateRunSuccess 350). The 2 started runs finished. It drained at 15:40:51Z with 15 succeeded (2020-07-01 to 2020-07-15), 350 cancelled and 0 active.
  - Exposure steps took 516 to 1514 s (2020-07-15 slowest) at 2 concurrent runs. The realistic total was 35 to 90 h, over the 24 h stop rule. The poll projection of about 11000 s was wrong because a negative slope was clamped.
  - Cause and fix: see "2026-11-22 Exposure transform probes the building index" (st-38b3).
  - FIRMS use: mapkey_status before 0, peak 18 at 13:51:26Z, 874657 bytes over 15 dates. Memory peaks in MiB: postgis 455, code 943, webserver 130, daemon 225.
- **Release.** Main 32287f6 was shipped to luminosity at about 17:29Z on 2026-11-22. Attempt 2 ran on b9c5c24, which already included st-5424, so this release added st-38b3. No migrations. Check backfill stmibsxt (2021-02-02, 17:33:54Z): SUCCESS, run 63 s, fetch 5 s, load 2 s, exposure 15 s. Afterwards the date had 1 history version and 33 rows in `mart.exposure_current`.
- **Attempt 3 run.**
  - Backfill cxwrczyr, range 2020-07-01 to 2021-06-30, `dagster/priority` -1, launched 17:53:33Z. Runs started 17:53:43Z and the last one ended 22:30:32Z. Wall duration from launch 16619 s.
  - Backfill runs: SUCCESS 365. Latest run per partition in the range: SUCCESS 365.
  - `meta.run`: 1095 rows succeeded on git sha 32287f6, one per step (fetch, load and exposure) for each of the 365 dates. All 365 dates record VIIRS_NOAA21 under `counts.unavailable`.
  - Run time median 76 s, maximum 100 s. Exposure step median 3 s, maximum 17 s. Fetch step at most 16 s, load step at most 6 s. At the queue limit of 2 concurrent runs, 16619 s over 365 dates is 45.5 s per date.
  - No run failed and none was retried.
- **Per-month run and exposure times (seconds).**

  | Month | Dates | Run median | Run max | Exposure median | Exposure max |
  | --- | --- | --- | --- | --- | --- |
  | 2020-07 | 31 | 82 | 97 | 4 | 12 |
  | 2020-08 | 31 | 82 | 94 | 4 | 7 |
  | 2020-09 | 30 | 83 | 92 | 4 | 14 |
  | 2020-10 | 31 | 76 | 89 | 3 | 7 |
  | 2020-11 | 30 | 75.5 | 96 | 3 | 14 |
  | 2020-12 | 31 | 71 | 86 | 2 | 7 |
  | 2021-01 | 31 | 69 | 84 | 2 | 6 |
  | 2021-02 | 28 | 74 | 100 | 1.5 | 17 |
  | 2021-03 | 31 | 71 | 88 | 2 | 9 |
  | 2021-04 | 30 | 77.5 | 100 | 5 | 15 |
  | 2021-05 | 31 | 76 | 92 | 5 | 16 |
  | 2021-06 | 30 | 72 | 85 | 2 | 8 |

- **Ten slowest dates by run time.** Hotspots are all sensors in `core.hotspot` for the date.

  | Date | Run s | Exposure s | Hotspots |
  | --- | --- | --- | --- |
  | 2021-02-02 | 100 | 17 | 533 |
  | 2021-04-27 | 100 | 15 | 3204 |
  | 2020-07-15 | 97 | 7 | 3323 |
  | 2020-11-07 | 96 | 14 | 1505 |
  | 2021-04-18 | 95 | 6 | 4422 |
  | 2020-08-26 | 94 | 5 | 430 |
  | 2020-11-18 | 94 | 5 | 718 |
  | 2021-04-06 | 94 | 5 | 1969 |
  | 2020-07-16 | 93 | 6 | 2416 |
  | 2020-09-14 | 92 | 14 | 322 |

  2021-05-27 also ran 92 s (exposure 6 s, 3174 hotspots), tying 2020-09-14 for tenth place. The densest date is 2021-04-24 with 9048 hotspots. Run time does not follow hotspot count; the exposure step is a small part of each run now.
- **2021-02-02 across the three runs.** Attempt 2 (jfqimhwv): run 274 s, exposure 229 s. Check run stmibsxt after the release: run 63 s, exposure 15 s. Attempt 3 at 2 concurrent runs: run 100 s, exposure 17 s.
- **Routing.** Each date makes 3 SP calls, one per sensor. The WA bbox is one 60 degree tile, so VIIRS_SNPP_SP and VIIRS_NOAA20_SP cost 2 transactions each and MODIS_SP costs 1. `sensors_for` lists NOAA-21 because `areas.toml` gives it no first date, but `route()` returns None for it. FIRMS lists VIIRS_NOAA21_SP from 2023-03-01 and VIIRS_NOAA21_NRT from 2024-01-17. The step records NOAA-21 as unavailable in the `meta.run` counts and sends no request.
- **Slice coverage (2020-07-01 to 2021-06-30).**

  | Sensor | Product | Slices | Hotspots | First date | Last date |
  | --- | --- | --- | --- | --- | --- |
  | MODIS | SP | 365 | 30738 | 2020-07-01 | 2021-06-30 |
  | VIIRS_NOAA20 | SP | 365 | 153844 | 2020-07-01 | 2021-06-30 |
  | VIIRS_SNPP | SP | 365 | 152485 | 2020-07-01 | 2021-06-30 |

  - VIIRS_NOAA21 slices 0 and hotspots 0 in the range. Dates with fewer than 3 SP sensors: 0. `core.hotspot` rows in the range: 337067 (the sum of the three sensors).
  - `mart.exposure_computed` rows for the default profile: 365, all on building_version_id 1. `mart.exposure_history_version`: 1 version for each of 365 dates. `mart.exposure_daily` rows: 46519.
- **Already-loaded dates.** The 16 dates loaded before attempt 3 (2020-07-01 to 2020-07-15 and 2021-02-02) were run again. Their slice sha, `loaded_at` and history lines are identical before and after (`comm -23` of the before and after listings is empty), so no new history version was added and the old and new exposure SQL agree on them.
- **FIRMS cost.**

  | Dataset | Calls | Bytes |
  | --- | --- | --- |
  | firms_modis_sp | 365 | 2488934 |
  | firms_viirs_noaa20_sp | 365 | 12589399 |
  | firms_viirs_snpp_sp | 365 | 12171108 |
  | Total | 1095 | 27249441 |

  - Transactions: 365 x 1 + 365 x 2 + 365 x 2 = 1825, with no retries.
  - Availability GETs: none in the window. The one cached `data_availability` file is dated 2026-11-22 and was written at 07:20Z, before the launch, and the window ended before 2026-11-23.
  - mapkey_status (limit 5000 per 10 minutes): 0 before, maximum 84 at 18:03:45Z (1.7 percent of the limit; 70 of the 283 one-minute samples read 84), 18 at about 22:42Z, after the re-materialization and while the checks ran.
- **Containers.** Peak memory and CPU from 1038 `docker stats` samples about 17 s apart (17:52Z to 22:47Z), with the container limit:

  | Container | Peak memory (MiB) | Limit (MiB) | 80 percent (MiB) | Peak CPU |
  | --- | --- | --- | --- | --- |
  | fire-exposure-postgis-1 | 589 | 2048 | 1638 | 106 percent |
  | fire-exposure-code-1 | 1476 | 6144 | 4915 | 159 percent |
  | fire-exposure-dagster-webserver-1 | 130 | 512 | 410 | 1 percent |
  | fire-exposure-dagster-daemon-1 | 224 | 512 | 410 | 39 percent |

  - None is over 80 percent of its limit. OOMKilled false and RestartCount 0 for all four, with the same StartedAt (17:29Z) as before the backfill.
- **Daily tick and backup.** No `daily_refresh` run started inside the window: the next 02:17Z tick is after it. The nightly backup ran at 15:30:21Z to 15:30:25Z (Result=success, 2513724 bytes), before the launch, so none ran inside the window. The next one is at 15:30Z on 2026-11-23.
- **Disk and database size.** `/mnt/data` 7.3T with 2.3T free (70 percent used). Database `exposure` 330 MB, `dagster` 103 MB, PostgreSQL data directory 582 MB.
- **Wooroloo.** The point at longitude 116.31, latitude -31.80, transformed to EPSG:9473 and looked up with `ST_Covers` on `ref.postal_area`, lies in Postal Area 6558. `mart.exposure_current` at 1000 m for 2021-01-31 to 2021-02-06: 2021-02-01 19 buildings exposed and 7 hotspots; 2021-02-03 0 and 0; no other row in the range at that radius.
- **Re-materialization.** Backfill vyzsybdz (launched 22:36:17Z) ran 2020-10-30, 2021-03-16 and 2021-04-18: 3 SUCCESS, runs of 91, 74 and 56 s. The history digest expression `_HISTORY_HASH_SQL` was evaluated over `mart.exposure_daily` before and after and compared in full. First 16 hex characters: 2020-10-30 8d80795fe6844506 (216 rows), 2021-03-16 efd703a83aa7820c (183 rows), 2021-04-18 b4b12ec2984f655f (292 rows). Each equals the latest history `content_sha256` before and after. The combined digest of all 46519 rows is 80d9767171132e24 before and after. Version counts stay 1 per date and the total over the season stays 365. Slice sha and `loaded_at` per sensor are unchanged. The diff of the before and after output is empty. FIRMS use: 9 calls, 15 transactions, 447176 bytes.
- **Checks.** `fire-exposure check --date` for each of the 365 dates: exit code 4 (advisory failures only) on 365, none with 1 or 3. `srid_not_9473` and `buildings_exposed_above_poa_buildings` passed on every date, and so did `nrt_slice_after_sp_fetch`. Advisory failures: `low_buildings_per_dwelling` 365 dates, `exposure_change_vs_previous_date` 343 dates, `hotspot_count_above_p99` 17 dates.
- **Acceptance criteria.**
  1. Every partition succeeded, with status and duration recorded: Met. 365 SUCCESS in backfill cxwrczyr, latest run per partition 365 SUCCESS, wall duration 16619 s, run median 76 s.
  2. SP rows for every date for VIIRS S-NPP, NOAA-20 and MODIS, and no NOAA-21 row: Met. 365 slices each, 0 NOAA-21 slices and 0 NOAA-21 hotspots, 0 incomplete dates.
  3. The peak mapkey_status transaction count is recorded: Met. Attempt 3 peak 84 at 18:03:45Z and attempt 2 peak 18 at 13:51:26Z, against 5000 per 10 minutes.
  4. Wooroloo buildings exposed at 1 km above 0: Met. Postal Area 6558, 19 on 2021-02-01.
  5. Re-materialization leaves checksums unchanged: Met. Per-date and combined digests, version counts, slice sha and `loaded_at` identical before and after for 3 dates.
  6. `fire-exposure check` has no blocking failure: Met. 365 dates, 0 blocking failures.
  7. Walkthrough 27 exists with the four headings: Met. `docs/walkthroughs/27-backfill.md`.
- **Follow-ups.**
  - `low_buildings_per_dwelling` fails on all 365 dates and `exposure_change_vs_previous_date` on 343 of 365. These advisory checks do not separate normal from odd dates on this season, so their thresholds need a review before anyone reads the advisory count as a signal.
  - `hotspot_count_above_p99` failed on 17 dates: 2020-11-04, 2020-11-09, 2020-11-10, 2021-04-06, 2021-04-14 to 2021-04-25 and 2021-05-04. It compares a sensor's count with the percentile over the earlier dates (291 earlier dates for 2021-04-18).
  - Evidence files stay on luminosity in `load-checks/st-a4a6/` and `load-checks/st-a4a6/attempt3/`. The ship freeze can be lifted.

## 2026-11-23 Static heat-source mask built and mart recomputed

Story st-7547 shipped main e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8 (previous release 32287f6) to luminosity, built the static heat-source mask twice (60 cells, the same checksum both times) and recomputed the exposure mart for all 371 dates with no FIRMS call. 368 dates gained a history version. The story changed no code, SQL, test or migration.

- **Ship.**
  - Quiet window: the live steps ran outside 02:10Z to 04:00Z, from 04:00:14Z, with no Dagster run active. Active runs: 0 after the ship, 0 at the mask precheck (04:03:23Z), 0 at the recompute precheck (04:05:07Z) and 0 at the check 10 minutes into the recompute.
  - Ship started 04:00:52Z and ended 04:01:19Z, exit code 0. Migrations pending 0, with 12 applied and 12 migration files.
  - The code container, the Dagster webserver and the Dagster daemon run the image for e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8. The PostGIS service was up and healthy. The code location loaded and `heat_mask_job` was listed.
  - Schedules and sensor before and after the ship, and again after the recompute: daily_refresh RUNNING, run_failure_alert RUNNING, osm_monthly STOPPED, sp_catchup STOPPED, verify_dea_weekly STOPPED. The listings are identical.
  - Before the ship: `ref.static_heat_source` 0 rows, `core.hotspot` 359324 rows, `core.hotspot_slice` 1113 rows (latest `loaded_at` 2026-11-23 02:20:32Z), `meta.fetch_log` 1193 rows, 2386 raw files, `mart.exposure_history_version` 371 rows, `mart.exposure_history` 46939 rows.
- **Mask build 1 (heat_mask_job).**
  - Dagster run 8d561683-ae5a-4eba-b51f-0aafe5d464bd launched 04:03:23Z, status SUCCESS. `meta.run` 0d74a8da-7a48-4d96-95ae-350ceb8ce25b, kind manual, succeeded, 04:03:37Z to 04:03:39Z.
  - Cells 60, thresholds min_days 16 and min_months 3, checksum b016728e73e983b652ecc67618265f0df30817c6c21aee106eb34427f2a5bd63. Cells with SP type 2 evidence in `reason`: 31.
  - Walkthrough 28 predicted 60 cells and 31 with type 2 on the same history. Both figures match, although the build ran on 359324 `core.hotspot` rows against the 356916 of that dry run (the extra 2408 rows are the NRT date 2026-11-22).
  - Cell `-1575_-2305` (Karratha) is masked. Cell `-1490_-3684` is absent: it was the near miss at 15 days in walkthrough 28. An independent run of the checksum statement against `ref.static_heat_source` gave the same hash and 60 rows.
- **Mask build 2 (CLI).**
  - `fire-exposure ref build-heat-mask` ran 04:03:57Z to 04:03:59Z, `meta.run` ebcd6682-d071-4730-b724-89e617d4185b, kind manual, succeeded. Output: `static heat source: 60 cells (min_days 16, min_months 3) | checksum: b016728e73e983b652ecc67618265f0df30817c6c21aee106eb34427f2a5bd63`.
  - The checksum equals build 1 and the cell lists are identical (60 cells). `core.hotspot` is 359324 rows before, between and after the two builds.
- **Recompute.**
  - Method: one `fire-exposure exposure --date D --profile default` per date in the code container, one date at a time, with `default` as the only profile. No Dagster backfill was used, so no run triggered the failure alert.
  - Dates: 371. That is the 365 season dates 2020-07-01 to 2021-06-30 and 6 NRT dates already in `mart.exposure_current`, 2026-11-17 to 2026-11-22.
  - Started 04:05:07Z, ended 04:23:42Z, wall time 1115 s (sum of per-date times 1113 s). Per-date median 2 s, longest 20 s.
  - Dates ok 371, retried once 0, failed 0. stderr was empty. `meta.run` since the start: 371 manual runs, all succeeded, for 371 distinct dates.
- **No FIRMS fetch.**

  | Measure | Before | After |
  | --- | --- | --- |
  | `meta.fetch_log` rows, max id | 1193, 1193 | 1193, 1193 |
  | Raw files | 2386 | 2386 |
  | `core.hotspot_slice` rows, max `loaded_at` | 1113, 2026-11-23 02:20:32Z | 1113, 2026-11-23 02:20:32Z |
  | `core.hotspot` rows | 359324 | 359324 |

  - Recompute `meta.run` rows with a fetch step: 0. No FIRMS call was made.
- **Effect on history.**
  - Dates changed: 368 (season 362, NRT 6). Dates unchanged: 3 (2021-05-04, 2021-05-23, 2021-05-29), still on version 1.
  - `mart.exposure_history_version`: 371 rows before, 739 after, 368 versions added, equal to the dates changed. `mart.exposure_history`: 46939 rows before, 86077 after, 39138 rows added.
  - Season dates (365): 3 with 1 version, 362 with 2. NRT dates (6): 0 with 1 version, 6 with 2.
  - `mart.exposure_current` default profile: 46939 rows before (season 46519, NRT 420), 39291 after (season 38897, NRT 394).
  - Date 2021-02-07: 17 rows before, 0 after. 20 of the 21 hotspots that day lie in masked cells and the other one yields no row (reason not examined). History version 2 for that date is empty and the date is not in `mart.exposure_current`, which now has 370 dates.
  - At 1000 m, summed over Postal Area rows:

    | Measure | Before | After |
    | --- | --- | --- |
    | Buildings exposed | 210572 (season 207165, NRT 3407) | 111582 (season 109906, NRT 1676) |
    | Hotspots | 9557 (season 9299, NRT 258) | 5119 (season 5006, NRT 113) |

    A hotspot near two Postal Areas counts once per Postal Area in the hotspot sums.
  - The ten dates with the largest hotspot reduction at 1000 m:

    | Date | Hotspots before | Hotspots after |
    | --- | --- | --- |
    | 2026-11-17 | 50 | 11 |
    | 2020-09-15 | 95 | 57 |
    | 2021-06-22 | 43 | 5 |
    | 2020-11-28 | 39 | 4 |
    | 2020-12-02 | 37 | 4 |
    | 2020-11-20 | 40 | 8 |
    | 2020-08-08 | 32 | 1 |
    | 2021-05-15 | 48 | 18 |
    | 2020-11-26 | 43 | 15 |
    | 2021-03-23 | 35 | 7 |
- **Wooroloo.** Postal Area 6558 at 1 km on 2021-02-01: 19 buildings exposed and 7 hotspots before, 19 and 7 after. The figure did not change. The 7 hotspots within 1 km of buildings in the area pass the mask and no masked cell lies within 1 km of any building in 6558. 12 hotspots on that date lie in masked cells elsewhere. Version 2 was appended for the date because other Postal Areas changed, and history versions 1 and 2 both read 19 and 7.
- **Acceptance criteria.**
  1. Mask cells and checksum recorded: Met. 60 cells, checksum b016728e73e983b652ecc67618265f0df30817c6c21aee106eb34427f2a5bd63, 31 cells with type 2 evidence.
  2. Second rebuild gives the same checksum, both runs recorded: Met. Dagster run 8d561683-ae5a-4eba-b51f-0aafe5d464bd with `meta.run` 0d74a8da-7a48-4d96-95ae-350ceb8ce25b, and CLI `meta.run` ebcd6682-d071-4730-b724-89e617d4185b, both b016728e.
  3. Every date recomputed after the rebuild with no FIRMS fetch: Met. 371 of 371 dates ok, 0 fetch steps, `meta.fetch_log`, raw files, slices and `core.hotspot` unchanged.
  4. Dates changed and versions added recorded: Met. 368 dates changed (362 season, 6 NRT), 368 versions added, 3 dates unchanged.
  5. Wooroloo before and after recorded: Met. 19 and 7 before, 19 and 7 after, with the reason.
  6. Walkthrough 46 exists with the four headings: Met. `docs/walkthroughs/46-heat-mask-live.md`.
  7. `scripts/scan-identity` adds no lines beyond the baseline: Met. The scan output in the worktree equals the 7 lines present at base commit e8d95bb, all in board files under stories/. This story adds none, and the st-06f9 line has been removed from the board through the story CLI.
- **Follow-ups.**
  - st-3b92 can now measure the advisory thresholds on the post-mask mart.
  - The mask grows with the history, so rebuild it after each backfill and then recompute the affected dates.
  - The percentile that set `low_buildings_per_dwelling` was taken on the pre-mask mart (walkthrough 28) and was not retaken here.
  - Cell `-1490_-3684` stays unmasked at 15 days with min_days 16. No threshold was changed.
  - The ship freeze can be lifted.
  - Scratch evidence stays on luminosity in `load-checks/st-7547/`.

## 2026-11-23 Advisory check thresholds tuned

Story st-3b92 changed two advisory data checks so that their failing-date count carries signal: `exposure_change_vs_previous_date` now compares only Postal Areas present on both dates with at least 50 buildings exposed each, and `low_buildings_per_dwelling` now fires at a ratio under 0.1 with at least 250 dwellings exposed, once per Postal Area, radius and building version. `hotspot_count_above_p99` is unchanged. Nothing was shipped and no code ran on luminosity.

- **Data basis.**
  - Copy taken from luminosity release e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8 (previous release 32287f6), read-only, 11:25:27Z to 11:25:31Z, into a scratch database on a local test server. The scratch database was dropped afterwards.
  - Rows in the scratch database: `exposure_daily` 38897, `exposure_computed` 365, `exposure_current` in the window 38897, hotspot slices 1095, `core.hotspot` 337067, buildings 388244, mesh blocks 378, `meta.fetch_log` 1193, building versions 1.
  - The mart tables, hotspot slices, fetch log and building version were copied row for row. Hotspot, building and mesh block rows are synthetic, built from copied counts: hotspots per sensor and date, which is all `hotspot_count_above_p99` reads, and buildings per Postal Area (388244 buildings mapped to Postal Areas through mesh blocks, one synthetic mesh block per Postal Area), which is all the blocking check reads.
  - 364 of the 365 dates have a previous computed date.
- **Method.** One `fire-exposure check --date D` per date from 2020-07-01 to 2021-06-30, run once with the code at base commit 20afff0 (before, unchanged checks since e8d95bb) and once with the story code (after). A luminosity spot check of 2021-02-01 matched the before replay: exit code 4, `exposure_change_vs_previous_date` 3 violations. 2020-07-01 passes every check.
- **Failing dates of 365, before and after.**

  | Check | Before | After |
  | --- | --- | --- |
  | `exposure_change_vs_previous_date` | 316 | 50 |
  | `low_buildings_per_dwelling` | 0 (disabled by `min_ratio` 0.0) | 116 |
  | `hotspot_count_above_p99` | 17 | 17 |
  | `srid_not_9473` | 0 | 0 |
  | `buildings_exposed_above_poa_buildings` | 0 | 0 |
  | `nrt_slice_after_sp_fetch` | 0 | 0 |

  - Context: the pre-mask st-a4a6 attempt 3 with `min_ratio` 0.3 gave `low_buildings_per_dwelling` 365 of 365, `exposure_change_vs_previous_date` 343 of 365 and `hotspot_count_above_p99` 17 of 365. On the post-mask mart the old `min_ratio` 0.3 fails `low_buildings_per_dwelling` on 364 of 365 dates.
  - Direct read of the post-mask mart before the change: `exposure_change_vs_previous_date` failed on 316 dates with 6511 violating rows, of which 3122 were a key absent the day before, 3115 a key absent the day after and 274 had both days positive, on 109 dates.
- **Exit codes of 365 dates.** Before: 0 on 48 dates and 4 on 317. After: 0 on 216 dates and 4 on 149. Never 1 or 3.
- **Thresholds chosen.**
  - `exposure_change_vs_previous_date`: new `min_base` 50, with `min_ratio` 10 and `min_abs_change` 500 unchanged. A key must have a row on both dates and both figures at least 50. A key on one date only is a fire starting or ending, and a computed date with no rows is no longer reported. Trade-off: a whole computed date collapsing to no rows is not flagged by this check.
  - `low_buildings_per_dwelling`: `min_ratio` 0.1 and new `min_dwellings` 250. Story st-06f9 had set `min_ratio` to 0.0 because the 5th percentile of the ratio is exactly 0 (21348 of 46143 rows on the pre-mask mart, 20113 of 38516 non-null rows on the post-mask mart), which disabled the check. The gap is a static property of a Postal Area under one building version, so it is reported once, on the first date at or before the checked date on which it qualifies. Under 250 exposed dwellings the ratio is noise: the median exposed dwellings of the zero-ratio rows is about 1.2. Trade-off: a date computed out of order is judged on earlier dates only, and a new building version reports its gaps again.
  - `hotspot_count_above_p99`: unchanged (percentile 0.99, `min_history_days` 30). It fails on 17 of 365 dates before and after.
- **Dates still failing on 183 or more.** Neither check does: `exposure_change_vs_previous_date` fails on 50 of 365 and `low_buildings_per_dwelling` on 116 of 365.
- **Effect on luminosity.** The change reaches luminosity only at the next ship after merge. Until then any check run there uses the old thresholds.
- **Acceptance criteria.**
  1. Before and after recorded per check: Met. See the table above.
  2. Both changed checks fail on fewer than 183 dates, or a reason is given: Met. 50 and 116 of 365.
  3. Exit codes are 0 or 4 only: Met. 0 on 216 dates and 4 on 149, none 1 or 3.
  4. Unit tests cover each changed threshold and reporting rule: Met. `tests/test_checks.py` covers `min_base` at 49 and 50, one-sided keys, a computed empty date, `min_dwellings`, the ratio boundary, the once-per-version rule and the newer building version.
  5. `uv run pytest -q` passes: Met. 1112 passed, 1 skipped, 3 deselected. `ruff check`, `ruff format --check` and `mypy` are clean.
  6. Walkthrough 47 exists with the four headings: Met. `docs/walkthroughs/47-advisory-check-thresholds.md`.

## 2026-11-23 osm_monthly schedule started

Story st-e5b7 started the Dagster schedule `osm_monthly` on luminosity after the first OSM load from st-83f8. No code was changed or shipped.

- **Preflight** (17:40:39Z to 17:40:55Z, read-only).
  - Schedule states: `daily_refresh` RUNNING (cron `17 2 * * *`), `osm_monthly` STOPPED (cron `41 3 3 * *`), `sp_catchup` STOPPED (cron `23 4 * * 0`), `verify_dea_weekly` STOPPED (cron `13 3 * * 1`). Sensor `run_failure_alert` RUNNING, the only sensor.
  - Deployed release: `e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8` (commit e8d95bb), as expected. Main is at 4bb236e, ahead of it by docs, the st-3b92 check thresholds and the st-deb5 OSM fallback and skip.
  - `ref.building_version` holds 1 row: version 1, `extract_date` 2026-11-21, fetched 2026-11-22 07:18Z, `row_count` 388631.
  - Dagster runs in progress (STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING): none. Run count before: 752 (CANCELED 350, FAILURE 6, SUCCESS 396).
- **Start** at 17:41:14Z (finished 17:41:20Z, output `Started schedule osm_monthly`, exit 0). The command ran inside the Dagster daemon container, through `ssh luminosity`:

  ```
  dagster schedule start osm_monthly -w /opt/dagster/workspace.yaml -l fire_exposure
  ```

  Only `osm_monthly` was started. `--start-all` was not used, so `sp_catchup` and `verify_dea_weekly` stayed STOPPED. The luminosity clock read 17:40:36Z before the start, inside the quiet-window rule (04:00Z to 02:10Z).
- **After** (17:41:25Z, re-read at 17:44:44Z with the same values).
  - The schedule list shows `osm_monthly` RUNNING, `daily_refresh` RUNNING, `sp_catchup` STOPPED and `verify_dea_weekly` STOPPED. `run_failure_alert` is RUNNING.
  - The next tick of `osm_monthly`, read from the Dagster webserver `futureTicks`, is 2026-12-03T03:41:00Z, then 2027-01-03T03:41:00Z. The next `daily_refresh` tick is unchanged at 2026-11-24T02:17:00Z.
  - Run count after: 752 (CANCELED 350, FAILURE 6, SUCCESS 396), equal to the count before, so the start launched no run. No run is in progress.
- **What the first tick runs.** The tick runs the code deployed on luminosity, commit e8d95bb. That code lacks the st-deb5 fallback and skip (`osm.resolve_served`, `osm.skip_reason`) unless the owner ships main before 2026-12-03T03:41Z. Shipping is not part of this story. The job `osm_buildings_job` runs with `threshold_mb` 1500.
- **Risk findings** (optional check, read-only, nothing changed).
  - `osm_buildings` has never run under Dagster: no run of `osm_buildings_job` exists, and the runs table holds only `daily_assets` (751 runs) and `heat_mask_job` (1 run). The OSM fetch and load ran once by CLI on 2026-11-22, so the first tick is also the first Dagster execution of that job.
  - The code container memory limit is 6 GiB (6442450944 bytes) and its use during the check was 225.9 MiB. The entry for the first OSM load records osmium demand of about 4.1 GB at the earlier 4 GiB limit with no OOM kill, so 6 GiB leaves headroom. Runs execute in the code container.
  - The data volume has 7.3T size, 5.0T used and 2.2T available (70%). The OSM directories are `raw/osm_buildings` 16M and `interim/osm_buildings` 947M (the 977 MB Australia extract and filtered copies).
  - Nothing found would make the first tick fail for certain. Residual risks: the deployed code lacks the st-deb5 fallback, so if the Geofabrik latest link points at an unserved file (as on 2026-11-22, HTTP 404) the first tick fails at the HEAD check; it also lacks the skip for an extract not newer than the loaded version; and it is the first Dagster execution of the job. The `threshold_mb` of 1500 is above the 977 MB extract, so no download refusal is expected. None of this is fixed here.
- **Acceptance criteria.**
  1. `dagster schedule list` shows `osm_monthly` RUNNING in the deployed instance: Met. The list at 17:41:25Z and 17:44:44Z shows it RUNNING.
  2. This entry exists with no container names, IP addresses or home paths: Met.
  3. `scripts/scan-identity` prints no new hit from this story's files and exactly the 6 baseline lines, all in `stories/` board files: Met, read this way. The 6 lines are st-445e:54, st-6527:17 three times, st-6527:33 and st-a4a6:187. Their clearing belongs to story st-6527, which is parked for Jarrod's choice, not to this story.

## 2026-11-28 Shipped main for the OSM fallback

Story st-ae73 shipped main d6e082b9440b2154df65beaea72d49f9d61b0503 (commit d6e082b, previous release e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8) to luminosity with `deploy/ship.sh`, ahead of the first `osm_monthly` tick at 2026-12-03T03:41:00Z. Main now includes the st-deb5 OSM fallback and skip (`osm.resolve_served`, `osm.skip_reason`) and the st-3b92 check thresholds. The story changed no code, SQL, test or migration. Story st-845d is not included and needs its own later ship.

- **Preflight** (read-only, from 05:09:20Z).
  - Luminosity clock at the start of the preflight: 2026-11-28T05:09:20Z, outside 02:10Z to 04:00Z. The ship start reading below, 05:10:01Z, is also outside it.
  - Deployed release: `e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8`. The code container, the Dagster webserver and the Dagster daemon ran the image for that sha, and the PostGIS service was healthy.
  - Dagster runs in progress (STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING): none. Run count 777 (SUCCESS 421, CANCELED 350, FAILURE 6).
  - Schedule states: `daily_refresh` RUNNING (cron `17 2 * * *`), `osm_monthly` RUNNING (cron `41 3 3 * *`), `sp_catchup` STOPPED, `verify_dea_weekly` STOPPED. Sensor `run_failure_alert` RUNNING, the only sensor.
  - Next `osm_monthly` ticks: 2026-12-03T03:41:00Z, then 2027-01-03T03:41:00Z.
  - Main was d6e082b9440b2154df65beaea72d49f9d61b0503, and 648e650 (st-deb5) and 6d09563 (st-3b92) are both ancestors of it. The sha is the main commit, not the story branch.
- **Ship.**
  - `deploy/ship.sh --dry-run` exited 0 and printed the 8 expected commands.
  - Luminosity clock reading at the start of `deploy/ship.sh`: 2026-11-28T05:10:01Z, outside 02:10Z to 04:00Z, with no Dagster run in progress.
  - Ship ended 05:11:53Z, exit code 0. The migrate step printed "no migrations to apply".
- **Restart and database recovery.**
  - The migrate step recreated the PostGIS container. The later service restart sent a fast shutdown to PostgreSQL at 05:11:42Z, and the stop timeout cut it off during a checkpoint.
  - PostgreSQL then ran crash recovery on start. The "syncing data directory (fsync)" step took about 19 minutes, on a slow disk with a host load average of 9 to 12 and a data directory of about 530 MB. PostgreSQL was ready at 05:30:41Z, the code container was healthy at about 05:31Z, and the Dagster webserver and daemon were up at 05:31:25Z.
  - The stack was down from about 05:11:53Z to 05:31:25Z (19.5 minutes), and the PostGIS healthcheck showed unhealthy meanwhile. No manual intervention was taken. No scheduled tick fell inside the outage: `daily_refresh` runs at 02:17Z and `osm_monthly` at 03:41Z on the 3rd.
  - Expect the same on a future ship until it is fixed. Follow-up story st-1551 (discovered from st-ae73) covers it. The options it lists are a PostGIS stop grace period in `deploy/compose.yaml` kept under `TimeoutStopSec=120` in `deploy/systemd/fire-exposure.service`, `--no-deps` on the migrate step, and a PostGIS health wait in `deploy/ship.sh`. None is changed here. Story st-845d needs its own ship and will hit the same restart unless st-1551 lands first.
- **Post-ship checks** (05:31Z to 05:33Z).
  - `current` points at `d6e082b9440b2154df65beaea72d49f9d61b0503`. The release directory for e8d95bb is kept on the host for rollback.
  - The code container, the Dagster webserver and the Dagster daemon run the image for `d6e082b9440b2154df65beaea72d49f9d61b0503`, and `FIRE_EXPOSURE_GIT_SHA` in the code container matches. The PostGIS service (`postgis/postgis:17-3.5`) is healthy.
  - Migrations pending 0: `meta.schema_migrations` holds 12 rows (highest version 3801) against 12 migration files.
  - The code location `fire_exposure` loads in Dagster (GraphQL workspace entry LOADED). Jobs listed: `__ASSET_JOB`, `daily_assets`, `heat_mask_job`, `osm_buildings_job`, `sp_catchup_assets`, `verify_dea_job`.
  - The deployed image holds `src/fire_exposure/sources/osm.py` with `resolve_served` (line 193) and `skip_reason` (line 247).
  - Run count after: 777 (SUCCESS 421, CANCELED 350, FAILURE 6), equal to before. No run is in progress.
- **Schedules and sensor before and after.** The two listings are identical. `daily_refresh`, `osm_monthly` and `run_failure_alert` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED.
- **Next tick.** `osm_monthly` is still due at 2026-12-03T03:41:00Z (then 2027-01-03T03:41:00Z), read from the Dagster webserver `futureTicks`. That tick now runs the shipped code, with the st-deb5 fallback to the newest served OSM extract when the Geofabrik latest link points at an unserved file (HTTP 404 on 2026-11-22) and the skip for an extract not newer than the loaded version. It is still the first Dagster execution of `osm_buildings_job`.
- **Not included.** Story st-845d is not in the shipped commit and needs its own later ship.
- **Acceptance criteria.**
  1. `deploy/ship.sh` ships a main commit that contains the st-deb5 and st-3b92 changes and finishes before 2026-12-03T03:41Z: Met. Sha d6e082b9440b2154df65beaea72d49f9d61b0503, ship end 2026-11-28T05:11:53Z, exit 0.
  2. The ship starts outside 02:10Z to 04:00Z with no Dagster run in progress, and the ops-log records the clock reading at the start: Met. Start 05:10:01Z, preflight 05:09:20Z, 0 runs in progress.
  3. After the ship the code container, the Dagster webserver and the Dagster daemon run the image for the shipped commit, PostGIS is healthy and the code location loads: Met. Read at 05:31Z to 05:33Z, after the database recovery above.
  4. Schedule states are unchanged by the ship: Met. `daily_refresh`, `run_failure_alert` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED, before and after.
  5. This entry exists with the shipped sha, the previous release and the checks above, and no container names, IP addresses, home paths or MAP_KEY: Met.
  6. `docs/walkthroughs/50-ship-osm-fallback.md` exists with the four H2 sections: Met.
  7. `scripts/scan-identity` adds no lines beyond the accepted baseline: Met, read this way. It adds no lines beyond the 6-line baseline in `stories/` board files (st-445e:54, st-6527:17 three times, st-6527:33, st-a4a6:187), and none come from this story's files.

## 2026-12-04 Verification ships for the PostGIS clean restart

Story st-f0bf carries the runtime acceptance criteria of story st-1551: the 60 s PostGIS `stop_grace_period` in `deploy/compose.yaml`, `--no-deps` on the migrate step, and a CHECKPOINT before the restart in `deploy/ship.sh`. Two ships were run with Jarrod's approval, the first on 2026-12-02 and the second on 2026-12-04, after his decision to ship main and judge AC2 on that restart. The first ship could not show the 60 s path. The second did.

Story text slip: docker has no `HostConfig.StopTimeout`. The field read in both ships is `.Config.StopTimeout`.

### Ship 1, 2026-12-02

Shipped `c238c9939c5d918ade1321a5d7b5e4afb9b1b157` (contains st-1551, not st-845d) from release `d6e082b9440b2154df65beaea72d49f9d61b0503`.

- **Preflight** (06:57Z).
  - All four containers up, PostGIS and code healthy. 0 Dagster runs in progress.
  - The old PostGIS stop timeout key was absent, so the Docker default of 10 s applied.
- **Ship.**
  - `deploy/ship.sh` ran 06:57:58Z to 06:58:45Z, exit 0.
  - The migrate step with `--no-deps` had nothing to apply.
  - CHECKPOINT ran 06:58:07.6 to 06:58:32.1 (24.4 s; write 0.115 s, sync 0.185 s, 41 buffers).
- **Restart and database recovery.**
  - Old PostGIS log: fast shutdown request 06:58:35.198, shutdown checkpoint 06:58:36.333 to 06:58:44.099 (7.9 s, 14 buffers). There is no "database system is shut down" line.
  - Docker events: SIGINT 06:58:35.199 and SIGKILL 06:58:45.216, exit 137. That is the old 10 s timeout.
  - New PostGIS log: "database system was shut down at 2026-12-02 06:58:42 UTC", ready at 06:58:53.45, no recovery line. New stop timeout 60.
  - Stack downtime about 41 s, against 19 min on 2026-11-28.
  - Cause of the kill: the systemd unit has no `ExecStop`, so `systemctl --user restart` signals the foreground `docker compose up` started on 2026-11-28 from the `compose.yaml` that predated st-1551. That process stops PostGIS with the old 10 s. The 60 s grace applies from the next restart.
- **Post-ship checks** (07:00Z).
  - `current` points at c238c99, the images and the git sha in the code container match, and all containers are healthy.
  - 0 pending migrations, code location `fire_exposure` LOADED, schedules and sensor unchanged, run counts unchanged.
- **Acceptance criteria on this ship.** AC1 met (st-1551 shipped, st-845d not included, time and run rules held) and AC3 met. AC2 not met on this ship, for the reason above.

### Ship 2, 2026-12-04

Shipped `5a11dc5c0c167a1a85089a05c02653423cf15cff` (main, previous release `c238c9939c5d918ade1321a5d7b5e4afb9b1b157`). The wording "not st-845d" in the story description and in AC1 applied to the first ship only. AC1 was met on 2026-12-02.

Changes since c238c99 in shipped code: only `src/fire_exposure/sql/transforms/exposure_daily.sql` (st-845d and st-970e). No migrations and no deploy changes.

- **Preflight** (luminosity clock 12:55:34Z to 12:56:01Z, inside the 04:30Z to 15:00Z window).
  - Deployed release c238c99. Four containers up: code and PostGIS healthy, Dagster webserver and daemon up.
  - 0 Dagster runs in progress, rechecked at 12:56:01Z. Run counts 808 (SUCCESS 452, CANCELED 350, FAILURE 6).
  - Schedules: `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED. Sensor `run_failure_alert` RUNNING. Code location LOADED. The next `daily_refresh` tick, 2026-12-05T02:17Z, was not touched.
  - PostGIS `.Config.StopTimeout` was 60.
  - Old release `exposure_daily.sql` sha256 `5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec`.
  - `deploy/ship.sh --dry-run` exited 0 with 8 commands: `--no-deps` on migrate (command 4), CHECKPOINT at command 7 between `daemon-reload` and the restart.
- **Ship.**
  - Luminosity clock at the start of `deploy/ship.sh`: 12:56:06Z, no Dagster run in progress. Ended 12:56:22Z, exit 0, wall 16.4 s.
  - The migrate step printed "no migrations to apply". CHECKPOINT printed its result.
- **Restart and database recovery.**
  - Old PostGIS log, captured before the container was removed: CHECKPOINT (immediate force wait) 12:56:17.13 to 12:56:18.47 (1.337 s). "received fast shutdown request" 12:56:21.41. Shutdown checkpoint 12:56:21.75 to 12:56:22.45 (0.918 s, 1 buffer). "database system is shut down" 12:56:22.64.
  - Docker events: kill signal 2 (SIGINT) at 12:56:21, stop and die at 12:56:22 with exit code 0, destroy at 12:56:24. No signal 9 and no exit 137.
  - Stop order: Dagster daemon 12:56:18, webserver 12:56:18, code 12:56:20, PostGIS 12:56:21.
  - New PostGIS log: no "automatic recovery", "not properly shut down", "redo starts" or "invalid record" line. "database system was shut down at 2026-12-04 12:56:22 UTC" at 12:56:26.72, "database system is ready to accept connections" at 12:56:27.28. New `.Config.StopTimeout` 60.
  - Downtime: PostGIS down 12:56:22 to 12:56:27.3 (about 5 s). Whole stack from the first stop (12:56:18) to the code container healthy (12:56:43), about 25 s. Webserver and daemon up at 12:56:43.
- **Post-ship checks** (12:57:15Z).
  - `current` points at `5a11dc5c0c167a1a85089a05c02653423cf15cff`. The code, webserver and daemon images are for that sha, and `FIRE_EXPOSURE_GIT_SHA` in the code container matches.
  - Code container healthy, PostGIS healthy, webserver and daemon up.
  - Migrations pending 0: `meta.schema_migrations` holds 12 rows against 12 migration files.
  - Code location `fire_exposure` LOADED. Schedules and sensor identical to the preflight listing. Run counts unchanged at 808 (SUCCESS 452, CANCELED 350, FAILURE 6), none in progress.
  - Deployed `exposure_daily.sql` sha256 `d65e3fb3e9d62c395818ae1645e942e30b20d819c50b35d095ee1abd4448a34c`. It equals the same file at the shipped commit and the value st-970e measured (`d65e3fb3e9d62c395818ae1645e942e30b20d819c50b35d095ee1abd4448a34c`).
- **Cleanup.** The detached log follower was stopped and its file on luminosity removed. The raw logs and readings are kept outside the repo. No tracked file was edited by either ship.
- **Acceptance criteria.**
  1. A ship of a main commit that contains st-1551 runs on luminosity under the approved time and run rules: Met. Ship 1 (c238c99, which also excludes st-845d as the criterion states) on 2026-12-02 and ship 2 (5a11dc5) on 2026-12-04 both started inside the allowed window with 0 runs in progress.
  2. The old PostGIS log captured before removal shows the fast shutdown request followed by "database system is shut down": Not met on ship 1, met on ship 2. Ship 1 was SIGKILLed 10 s after SIGINT and logged no "database system is shut down" line, because the running compose process predated st-1551. Ship 2 logged the request at 12:56:21.41 and "database system is shut down" at 12:56:22.64, with exit code 0 and no SIGKILL.
  3. The new PostGIS log has no automatic recovery line and the new stop timeout reads 60: Met on both ships. Ship 1 read 60 on the new container, and ship 2 read 60 before and after.
  4. This entry exists with the readings, and walkthrough 52 records the result under How to check: Met.
  5. `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` adds no line: Met. Its output is byte-identical to the output before the doc edits (8 lines, all in `stories/` board files, none from this story's files).

## 2026-12-05 PostGIS data directory moved to the root SSD

Story st-2bfd moved the PostGIS data directory from `/mnt/data/fire-exposure/pg` (the USB disk measured in st-7b54) to `/srv/fire-exposure/pg` on the root SSD filesystem. It ran under Jarrod's approval of 2026-12-04 and his answers of 2026-12-05. The path is in the untracked `~/.config/fire-exposure/host.env` (st-1950). No PostgreSQL setting, tracked config or code changed. Times are UTC unless stated.

### Ship of main with the host env file

- **Host env file.** Written 05:58:11Z with `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg` (49 bytes, mode 644). It was absent before, and `/srv/fire-exposure` was absent.
- **Preflight** (luminosity clock 05:57:52Z, inside the 04:30Z to 15:00Z ship window).
  - Four containers up, PostGIS and code healthy. PostGIS `.Config.StopTimeout` 60, data mount `/mnt/data/fire-exposure/pg`.
  - 0 Dagster runs in progress, rechecked at 05:58:17Z. Run counts 813 (FAILURE 7, SUCCESS 456, CANCELED 350). Code location `fire_exposure` LOADED. `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED, sensor `run_failure_alert` RUNNING. Next `daily_refresh` tick 2026-12-06T02:17Z.
  - Next timer 13:00Z (logrotate), last backup 15:30Z the previous day. `deploy/ship.sh --dry-run` exited 0 with 9 commands, the first being the host env check.
- **Ship.** Shipped `60e7819609e765b03bb158c07dcd76fd96feb963` (main, containing st-1950). Previous release `5a11dc5c0c167a1a85089a05c02653423cf15cff`. Clock at the start about 05:58:17Z, returned before 05:58:45Z, exit 0. The migrate step printed "no migrations to apply". CHECKPOINT ran once. The ship ran once and was not retried.
- **Ship CHECKPOINT** (old disk). 05:58:29.497 to 05:58:31.149: wrote 26 buffers, write=0.187 s, sync=0.069 s, total=1.653 s.
- **Old PostGIS log.**
  - 05:58:34.914 "received fast shutdown request".
  - 05:58:35.348 shutdown checkpoint starting, 05:58:35.601 complete (0 buffers, total=0.289 s).
  - 05:58:35.696 "database system is shut down". No "terminated by signal".
- **Docker events.** Kill signal 2 at 05:58:34, stop and die (exit 0) at 05:58:35, destroy at 05:58:37. No signal 9 and no exit 137.
- **New PostGIS.** `.Config.StopTimeout` 60. The data mount source was still `/mnt/data/fire-exposure/pg`. No recovery line (automatic recovery, not properly shut down, redo starts, invalid record, database system was interrupted). "database system was shut down at 2026-12-05 05:58:35 UTC" at 05:58:38.976, ready to accept connections at 05:58:39.311.
- **Downtime.** PostGIS from the kill at 05:58:34 to ready at 05:58:39.3, about 4.6 s. Stack from the ship restart to the code container healthy at 05:58:54, about 20 s.
- **Post-ship checks** (05:59:04Z).
  - PostGIS and code healthy, webserver and daemon up. `current` points at the shipped sha. The code, webserver and daemon images are for that sha, and `FIRE_EXPOSURE_GIT_SHA` in the code container matches.
  - The unit has `EnvironmentFile=%h/.config/fire-exposure/host.env`. `fire-exposure.service` active, NRestarts 0.
  - Dagster: 0 in progress, runs unchanged at 813, location LOADED, schedules and sensor identical to the preflight listing, including next ticks.

### Move

- **Preflight** (luminosity clock 06:00:02Z, inside the 04:30Z to 12:00Z move window).
  - 0 Dagster runs in progress, rechecked at 06:00:32Z. No RUNNING schedule within 90 minutes: the next tick is `daily_refresh` at 2026-12-06T02:17Z.
  - Timers: logrotate 13:00Z, backup 15:30Z, restore-test 2027-01-01. All more than 60 minutes away.
  - host.env held the old path. `/srv` was 0:0 755. `/` is ext4 on the root logical volume with 247,873,970,176 bytes free. The old data directory was 999:1000 700.
- **AC1 dump.**
  - File `/mnt/data/fire-exposure/curated/pgdump/2026-12-05.dump`, 30,581,934 bytes, taken 2026-12-04T15:30:35Z. `backup.sh` names dumps by luminosity's local date (AEDT), so this is the 02:30 AEDT dump of 2026-12-05.
  - `pg_restore --list` read it: exit 0, 75 lines, 10 TABLE DATA entries. The matching `2026-12-05.counts` file exists.
- **AC1 row counts** (06:00Z, before the stop).

  | Table | Rows |
  |---|---|
  | `ref.mesh_block` | 43322 |
  | `mart.exposure_current` | 40138 |
  | `mart.exposure_history` | 87171 |
  | `ref.building` | 778828 |
  | `core.hotspot` | 394419 |

  The other tables: `core.hotspot_slice` 1146, `mart.exposure_computed` 386, `mart.exposure_daily` 40385, `mart.exposure_history_version` 754, `meta.fetch_log` 1374, `meta.run` 1745, `meta.schema_migrations` 12, `meta.verify` 0.
- **Stop.**
  - `systemctl --user stop fire-exposure.service` ran 06:00:37.6 to 06:00:40.5 (2.9 s), exit 0. All four containers Exited (0).
  - Old PostGIS log: 06:00:39.804 "received fast shutdown request", 06:00:39.926 shutdown checkpoint starting, 06:00:40.331 complete (61 buffers), 06:00:40.352 "database system is shut down".
  - Docker events: kill signal 2, stop, die with exit 0. No signal 9 and no exit 137.
- **Directory.** One root container (no network, only `/srv` mounted, the pinned PostGIS image already on luminosity) ran `mkdir`, `chown` and `chmod` for the two directories, exit 0. This was done in place of human step H7 for this path, as on 2026-11-22. It read back `/srv/fire-exposure` 1000:1000 755 and `/srv/fire-exposure/pg` 999:1000 700, on the root filesystem.
- **Copy.** One uid 999 container with `--network none` and the source mounted read-only. Start 06:00:56.7, end 06:01:26.7 (30.0 s), exit 0, no output. `sync -f /srv/fire-exposure` completed at 06:01:45.8.
- **Manifests.** Both trees were read by uid 999 read-only containers between 06:01:46Z and 06:02:20Z, all exit 0 with empty stderr. Directory sizes are masked, because ext4 directory sizes reflect history.
  - 2580 entries: 31 directories and 2549 files (787,409,578 bytes), no other types. `cmp` of the two manifests: identical.
  - 2549 sha256 lines. `cmp` of the two sha256 lists: identical.
  - The root entry is 999:1000 mode 700. One entry is 999:1000 and 2579 are 999:999.
- **Switch and start.** host.env set to `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg`. `systemctl --user start fire-exposure.service` issued 06:02:39.3, exit 0. PostGIS healthy by 06:02:52, code healthy by 06:03:02 (not at 06:02:57), webserver and daemon up at 06:03:02.
- **AC2.**
  - `findmnt -T /srv/fire-exposure/pg`: `/` on `/dev/mapper/ubuntu--vg-ubuntu--lv`, ext4, rw,relatime. `/mnt/data` is on `/dev/sdb1`.
  - `lsblk -s`: the logical volume, `sda3` and `sda` all ROTA 0.
  - PostGIS mount source `/srv/fire-exposure/pg=>/var/lib/postgresql/data`. `.Config.StopTimeout` 60.
  - New log: "database system was shut down at 2026-12-05 06:00:40 UTC", inside the old shutdown (06:00:39.926 to 06:00:40.352). Ready to accept connections at 06:02:41.386. The recovery grep printed nothing.
  - The old directory is still 999:1000 700 with mtime 06:00:40Z (the clean shutdown), and no fire-exposure container lists it as a mount source. The code container mounts its parent `/mnt/data/fire-exposure` for curated data and logs, as before the move.
- **AC3.** Row counts before (06:00Z) and after (06:03Z):

  | Table | Before | After |
  |---|---|---|
  | `core.hotspot` | 394419 | 394419 |
  | `ref.building` | 778828 | 778828 |
  | `ref.mesh_block` | 43322 | 43322 |
  | `mart.exposure_current` | 40138 | 40138 |
  | `mart.exposure_history` | 87171 | 87171 |

  The ten-table lists are identical. The five-row list came back in a different order, so it was compared after sorting. PostGIS and code healthy, webserver and daemon up at 06:03:16Z. Dagster: 0 in progress, runs unchanged at 813, location LOADED, schedules and sensor identical to the preflight listing, including next ticks. NRestarts 0.
- **Downtime.** From the start of the stop (06:00:37.6) to PostGIS ready (06:02:41.4): 123.8 s. To PostGIS healthy: about 134 s. To code healthy: between 140 s and 145 s.

### fsync and CHECKPOINT on the new filesystem

Run 06:04:36Z to 06:08:44Z with no Dagster run in progress (rechecked before each run), clock inside the 04:30Z to 15:00Z window. Method as st-7b54: a throwaway PostGIS container, `--network none`, `--pull never`, `--user 1000:1000`, `pg_test_fsync -s 5` with the test file in `/srv/fire-exposure/fsync-test`. `findmnt` for the test directory and for `/srv/fire-exposure/pg` both show the root logical volume, ext4. All three runs exited 0. Host IO pressure ("some") was about 20 percent throughout, from other services, so the system was not quiet.

`pg_test_fsync`, microseconds per operation. The ratio is the st-7b54 data-volume median divided by the new median.

| Test | Run 1 | Run 2 | Run 3 | New median | st-7b54 data volume | st-7b54 root control | Ratio |
|---|---|---|---|---|---|---|---|
| fdatasync, one 8 kB write | 422 | 423 | 415 | 422 | 133,474 | 411 | 316 |
| fsync, one 8 kB write | 824 | 777 | 784 | 784 | 892,002 | 793 | 1,138 |
| open_datasync, one 8 kB write | 437 | 429 | 409 | 429 | 50,729 | 398 | 118 |
| fdatasync, two 8 kB writes | 447 | 460 | 449 | 449 | 1,067,351 | 443 | 2,377 |
| fsync, two 8 kB writes | 827 | 869 | 845 | 845 | 2,912,361 | 851 | 3,447 |

Every new median is within 8 percent of the st-7b54 root-volume control, as expected on the same root filesystem. Against the old data-volume medians, fsync latency is 118 to 3,447 times lower.

CHECKPOINT, one reading each. The time depends on how many buffers were dirty.

| Reading | Buffers | write | sync | total |
|---|---|---|---|---|
| New data directory, manual CHECKPOINT 2026-12-05 06:08:53Z (psql time 9.145 ms) | 24 | 0.003 s | 0.003 s | 0.009 s |
| Ship CHECKPOINT on the old disk, 2026-12-05 05:58:29Z | 26 | 0.187 s | 0.069 s | 1.653 s |
| Ship CHECKPOINT 2026-12-04 | not recorded | not recorded | not recorded | 1.337 s |
| CHECKPOINT 2026-12-02 | 41 | 0.115 s | 0.185 s | 24.441 s |

Buffer counts are similar (24 against 26 on the old disk the same morning), so fewer dirty buffers do not explain the drop from 1.653 s to 0.009 s. This is one reading, not a benchmark. No timed checkpoint fell in the window.

Removal check: the test file and `/srv/fire-exposure/fsync-test` were removed at 06:08:49Z (exit 0), `/srv/fire-exposure` lists only `pg`, and no container from the test remains.

### Rollback and removal of the old directory

Rollback:

1. Set `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg` in `~/.config/fire-exposure/host.env`.
2. Run `systemctl --user restart fire-exposure.service`.

Any write since the move is lost on rollback unless the data is first copied back: stop the stack cleanly, then run the same uid 999 copy in reverse. Never roll `current` back past st-1950.

`/mnt/data/fire-exposure/pg` has been untouched since the clean stop at 06:00:40Z.

Removal condition: one successful `daily_refresh` (next at 02:17Z) and one `pg_dump` (next at 15:30Z) from the new location. Then Jarrod approves, because removal needs uid 999 or root. Removal is not part of this story.

### Acceptance criteria

1. A `pg_dump` taken that day exists and `pg_restore --list` reads it, with row counts recorded: Met. The 2026-12-05 dump (30,581,934 bytes) read as 75 lines with exit 0, and the counts are above.
2. `findmnt` shows the root SSD, the old log shows a clean shutdown and the new log has no recovery line: Met. `findmnt` and `lsblk` (ROTA 0), the shutdown at 06:00:40.352, and an empty recovery grep.
3. Row counts match, containers are healthy and the code location loads: Met. All ten tables equal before and after, PostGIS and code healthy, `fire_exposure` LOADED, schedules and run counts unchanged.
4. `pg_test_fsync` and CHECKPOINT are recorded and compared with st-7b54: Met. Three runs and one CHECKPOINT, in the tables above.
5. This entry and walkthrough 55 exist: Met. `docs/walkthroughs/55-postgis-data-on-ssd.md` has the four H2 sections.
6. `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing: Met. `uv run pytest -q` 1202 passed and 1 skipped, ruff check, ruff format --check and mypy clean, and `scripts/scan-identity` printed nothing (exit 0).

## 2026-12-06 H4: S3 and CloudFront applied

Human step H4 was applied on 2026-12-06 with the `fire-exposure-tf` AWS profile, in region ap-southeast-2. It created the private site bucket and the CloudFront distribution that serve the public page, and a private versioned backup bucket. Nothing is uploaded yet.

- **Bootstrap apply.** `infra/bootstrap` ran first and created 4 resources, including the state bucket for `infra`. Its Terraform state is local and untracked, so the state file stays on the applying machine and is not in the repo.
- **Main apply.** `infra` ran second and created 16 resources, with its state in the state bucket made by the bootstrap.
- **Outputs.**
  - `site_bucket`: `jazzdos-fire-exposure-site`
  - `backup_bucket`: `jazzdos-fire-exposure-backup`
  - `distribution_domain`: `dezbazxl8aqhc.cloudfront.net`
  - `distribution_id`: `EOI8ASOXCUZUN`
- **Keys.** Two IAM access keys were created by hand, one per uploader user. Their values are in the existing 1Password item `fire-exposure` in vault `luminosity`, never in the repo. `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY` are the site uploader used by story st-bd54. `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` are the backup uploader, used later by story st-6e43; they are not wired into `.env.tpl` or the compose file yet.
- **Identity.** No AWS account id is recorded in this repo.

### Checks after the apply

- Each key authenticates as its own uploader user, and the site key can list the site bucket.
- A direct S3 request for `index.html` returns 403, so the bucket is not public.
- The CloudFront `index.html` returns 403 because the bucket is empty.
- Plain http redirects to https with 301.

### Next steps

The site bucket stays empty until the first `site` run after this story merges and ships. That run, a 200 on the distribution `index.html` and the `status.json` date are a follow-up after the merge, because `deploy/ship.sh` ships only main. The standards inventory change is the patch `docs/handoffs/2026-12-standards-inventory-site.patch`, which Jarrod applies at merge.

## 2026-12-06 Site publisher shipped and live site confirmed

Story st-168e was split from st-bd54 on 2026-12-06 with Jarrod's approval. st-bd54 adds the S3 client, the `site` asset, the `site_after_daily` sensor (registered stopped) and the site-key wiring, but its first acceptance criterion needs a live run on luminosity, and `deploy/ship.sh` ships only commits on main. This entry records the ship, the first `site_job` run, the live checks, the sensor start and the first daily tick after it. No tracked code changed. Segment A ran on 2026-12-06 and segment B on 2026-12-07 after the daily tick had finished.

- **Ship.** `deploy/ship.sh` was run once for main `6d070698ae23648d11606a09768134a4bd296800`. The previous release was `60e7819`, so `current` pointed at `releases/60e7819609e765b03bb158c07dcd76fd96feb963` before and at `releases/6d070698ae23648d11606a09768134a4bd296800` after. It started at 06:21:30Z on the luminosity clock, was backgrounded with nohup and exited 0. The output ended with "no migrations to apply" and "CHECKPOINT", and a scan of its 188 lines for secret, password, key, dsn and home path found nothing.
- **Preflight.** Dagster had 0 runs in progress (checked at 05:50Z and again at 06:21:26Z). The location `fire_exposure` was LOADED. `daily_refresh` was RUNNING with the next tick at 2026-12-07T02:17Z. Local main was the shipped sha, an ancestor check passed and `deploy/ship.sh --dry-run` exited 0. Before the ship, CloudFront `index.html` and the direct S3 `index.html` both returned `403`.
- **Health afterward.** At 06:22:35Z the first poll was healthy: postgis Up (healthy), code Up (healthy), dagster-webserver Up, dagster-daemon Up. The code, webserver and daemon images were all `fire-exposure:6d070698ae23648d11606a09768134a4bd296800`, and `FIRE_EXPOSURE_GIT_SHA` in the code container matched. The five site names (`SITE_AWS_ACCESS_KEY_ID`, `SITE_AWS_SECRET_ACCESS_KEY`, `FIRE_EXPOSURE_SITE_BUCKET`, `FIRE_EXPOSURE_SITE_DISTRIBUTION_ID`, `FIRE_EXPOSURE_SITE_REGION`) were set in the code container; only names were checked. `fire-exposure.service` was active with NRestarts 0. The location was LOADED, `site_job`, the `site` asset and the `site_after_daily` sensor (STOPPED) were listed, and the schedules and the run counts were unchanged.
- **Manual site run.** `site_job` was launched once by hand at 06:23:09Z with the `launchRun` mutation. Run id `b2ad2df1-689b-44da-9017-c95e506b43f5` was QUEUED, then STARTING at 06:23:13Z, then SUCCESS at 06:24:14Z, a duration of about 65 s. Its single step `site` succeeded. The `site` materialization recorded uploaded 388, unchanged 0, deleted 0 and latest_date 2026-12-05. Afterward 0 runs were in progress.
- **AC1 curl, 06:24:23Z.** The first request, so there was no 403 caching delay.
  - `curl -s -o /dev/null -w '%{http_code}' https://dezbazxl8aqhc.cloudfront.net/index.html` printed `200`.
  - `curl -s https://dezbazxl8aqhc.cloudfront.net/status.json` showed `latest_date` 2026-12-05, the same as the run's latest_date metadata. Its `last_daily_run` had status succeeded and partition_date 2026-12-05.
- **AC2 direct S3.** `curl -s -o /dev/null -w '%{http_code}' https://jazzdos-fire-exposure-site.s3.ap-southeast-2.amazonaws.com/index.html` printed `403`. The bucket stays private and is reached only through CloudFront.
- **Sensor start.** The code was checked first. `site_after_daily` looks only at runs tagged `dagster/schedule_name=daily_refresh`, and only groups those that carry the `fire_exposure/tick_date` tag. The 2026-12-06 daily runs were made by the old code and have no tick tag, so the first evaluation had to skip. The manual run has no schedule tag, so it is not counted either. `startSensor` was sent once at 06:24:38Z and returned status RUNNING. The first tick, at 06:24:41Z, was SKIPPED with the reason "no daily tick has finished since the last site publish". It requested no run (run ids empty, no error). The run total stayed at 819.
- **Next-tick check, 2026-12-07 at 04:45Z.** Nothing was shipped, launched or changed. `current` was unchanged and all four services were up.
  - Six runs carried `fire_exposure/tick_date=2026-12-07`: five `daily_refresh` partition runs (2026-12-02 to 2026-12-06) and one `site` run. Statuses were SUCCESS for 2026-12-02, 2026-12-03, 2026-12-05 and 2026-12-06, and FAILURE for 2026-12-04.
  - All five daily runs finished, the last at 02:20:49Z. A failed run counts as finished for the sensor, as specified.
  - The sensor requested exactly one run at its 02:21:15Z tick, 26 s after the last daily run ended: run `857d644b-e070-4cd7-b585-cbc7cc993f71`, job `site_job`, run key `site:2026-12-07`, tags `dagster/sensor_name=site_after_daily` and `fire_exposure/tick_date=2026-12-07`. It ran from 02:21:22Z to 02:21:32Z and succeeded. Runs tagged with the sensor name: 1. Runs with run key `site:2026-12-07`: exactly one.
  - The materialization recorded uploaded 7, unchanged 382, deleted 0 and latest_date 2026-12-06 (7 plus 382 is 389 files, against 388 before).
  - Of the last 80 sensor ticks, 79 were SKIPPED and 1 was SUCCESS. The ten most recent (03:56Z to 04:41Z, every 5 minutes) were all SKIPPED with no error.
  - CloudFront `index.html` printed `200`, and `status.json` showed `latest_date` 2026-12-06 with a `last_daily_run` of status succeeded, partition_date 2026-12-06, started 2026-12-07T02:20:31Z and finished 2026-12-07T02:20:38Z. That is the 2026-12-07 tick's data. The first poll needed no wait. The direct S3 `index.html` printed `403`.
  - Dagster had 0 runs in progress at the end, with SUCCESS 466, FAILURE 9 and CANCELED 350 (825 in all).
- **Sensor state.** `site_after_daily` is RUNNING with a minimum interval of 300 s.

### Deviations and observations

- The preflight rule "no timer fires within the next 20 minutes" could not hold on 2026-12-06, because the user timers on luminosity recur every 15 to 30 minutes. None of them is a fire-exposure unit. The nearest fire-exposure timers were logrotate at 13:00Z and the backup at 15:30Z. The ship went ahead on that reading, as in the st-2bfd ship.
- The 2026-12-04 daily partition run `67843bd7-740d-4b44-a5a6-a47c670fde7a` failed at step `hotspots` (step `firms_raw` succeeded) between 02:18:58Z and 02:19:13Z on 2026-12-07. The sensor treated it as finished and published what the mart held. This is a daily pipeline matter outside this story and was not fixed here.
- Nothing was uploaded to S3 and no invalidation was made by hand. Only the Dagster `site` runs did that.

### Acceptance criteria

1. After the manually launched `site` run succeeds, the CloudFront `index.html` prints 200 and `status.json` shows that run's date: Met. `200` at 06:24:23Z and `latest_date` 2026-12-05, equal to the run's latest_date metadata.
2. The direct S3 URL for `index.html` still returns 403: Met. `403` on 2026-12-06 and again on 2026-12-07.
3. The `site_after_daily` sensor is running and, after the next `daily_refresh` tick finishes, has requested exactly one `site` run with run key `site:<tick date>`: Met. Status RUNNING, and exactly one run with run key `site:2026-12-07` (run `857d644b-e070-4cd7-b585-cbc7cc993f71`, SUCCESS), with `status.json` then showing the 2026-12-06 data.
4. A dated `docs/ops-log.md` entry records the ship, the site run, both curl results and the sensor state, with no em dash, IP or 12-digit number: Met. This entry, checked by `tests/test_site_live_records.py`.
5. `docs/walkthroughs/59-site-live.md` exists with the four walkthrough headings in order: Met.

## 2026-12-07 Old PostGIS data directory removed from the USB disk

Story st-470e removed `/mnt/data/fire-exposure/pg`, the copy that st-2bfd left for rollback when it moved the PostGIS data directory to `/srv/fire-exposure/pg` on 2026-12-05. The removal condition in the 2026-12-05 entry was met: daily_refresh runs and nightly `pg_dump` dumps from the new location succeeded, and Jarrod approved the removal on 2026-12-07. No root and no root container were used. Nothing was shipped, restarted or stopped, and host.env, compose, the units and the timers did not change. Times are UTC by the luminosity clock.

### Preflight

- **Clock.** 07:45:19Z at the start, inside the 04:30Z to 15:00Z window. The read-only checks ran 07:45:27Z to 07:45:31Z, the Dagster listing at 07:45:31Z.
- **Dagster** (07:45:31Z).
  - 0 runs in progress. Run counts 825 (SUCCESS 466, FAILURE 9, CANCELED 350).
  - Code location `fire_exposure` LOADED.
  - Schedules: `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED. Sensors: `run_failure_alert` and `site_after_daily` RUNNING.
- **Configuration.** One host.env line names `/srv/fire-exposure/pg`. The PostGIS data mount source is `/srv/fire-exposure/pg`. PostGIS stop timeout 60.
- **Health.** PostGIS and code healthy. Code, PostGIS, webserver and daemon up 25 hours. `fire-exposure.service` active, NRestarts 0.
- **Containers.** 29 containers checked, running and stopped. 0 list `/mnt/data/fire-exposure/pg` or a path under it as a mount source, and 0 volumes name it. The code container mounts the parent `/mnt/data/fire-exposure`, as before.
- **daily_refresh runs.** Eight SUCCESS runs started after 2026-12-05 06:03Z, all from the new location.

  | Partition | Start | End |
  |---|---|---|
  | 2026-12-01 | 2026-12-06T02:17:06Z | 2026-12-06T02:18:33Z |
  | 2026-12-02 | 2026-12-06T02:17:10Z | 2026-12-06T02:18:46Z |
  | 2026-12-03 | 2026-12-06T02:18:46Z | 2026-12-06T02:19:44Z |
  | 2026-12-05 | 2026-12-06T02:19:29Z | 2026-12-06T02:20:29Z |
  | 2026-12-02 | 2026-12-07T02:17:09Z | 2026-12-07T02:18:51Z |
  | 2026-12-03 | 2026-12-07T02:17:12Z | 2026-12-07T02:18:56Z |
  | 2026-12-05 | 2026-12-07T02:19:01Z | 2026-12-07T02:20:05Z |
  | 2026-12-06 | 2026-12-07T02:19:37Z | 2026-12-07T02:20:49Z |

- **Dumps after the move.** 16 dumps are present (2026-11-22 to 2026-12-07). Two were written after 06:03Z on 2026-12-05. `backup.sh` names dumps by luminosity's local date.

  | Dump | Bytes | Written (UTC) |
  |---|---|---|
  | 2026-12-06.dump | 30,586,706 | 2026-12-05 15:30:27Z |
  | 2026-12-07.dump | 30,859,774 | 2026-12-06 15:30:37Z |

  `pg_restore --list` on the newest (2026-12-07.dump): exit 0, 75 lines, 10 TABLE DATA entries.
- **Old directory.**
  - Owner 999:1000, mode 700, mtime 2026-12-05 06:00:40Z, on `/dev/sdb1` (ext4). The new directory is on the root logical volume (ext4).
  - A uid 999 read-only reader (exit 0) counted 31 directories, 2,549 files, 0 other types, and 787,409,578 bytes.
  - 0 entries have an mtime after 2026-12-05 06:00:41Z. The newest mtime is 2026-12-05 06:00:40Z, the clean shutdown of st-2bfd.
  - The counts match the st-2bfd manifest of 2549 files and 31 directories, and its 787,409,578 bytes.
- **Parent `/mnt/data/fire-exposure`.** Owner 1000:1000, mode 755. Names: curated, dagster, interim, pg, raw.
- **Free space.** `/mnt/data` had 2,146,017,521,664 bytes free.

### Removal

- **Checks before the delete.** The script aborts unless each holds: the path is exactly `/mnt/data/fire-exposure/pg`, it is a plain directory and not a link, it is 999:1000 mode 700, its inode differs from `/srv/fire-exposure/pg`, host.env names `/srv/fire-exposure/pg`, the PostGIS mount source is `/srv/fire-exposure/pg`, and 0 containers mount the old path. All held.
- **Dry run.** Clock 07:45:36Z, no abort, parent 1000:1000 mode 755, 0 runs in progress at 07:45:38Z. It printed the two commands it would run, both naming only `/mnt/data/fire-exposure/pg`.
- **Recheck.** 0 Dagster runs in progress at 07:45:42.945Z, immediately before the delete.
- **Delete.** One uid 999 container with `--network none`, `--pull never`, `--read-only` and `--cap-drop ALL`, using the pinned PostGIS image already on luminosity and with only `/mnt/data/fire-exposure/pg` mounted, ran `find /old -mindepth 1 -delete`. Start 07:45:42.949Z, end 07:45:47.454Z (about 4.5 s), exit 0, no output.
- **rmdir.** The ssh user ran `rmdir /mnt/data/fire-exposure/pg` at 07:45:47.459Z, exit 0. The path no longer exists.
- **Parent afterwards.** Names: curated, dagster, interim, raw.
- **Free space.** `/mnt/data` free before 2,146,017,521,664 bytes, after 2,146,805,428,224 bytes, a difference of 787,906,560 bytes. That is 496,982 bytes above the 787,409,578 bytes of file content, which fits directory blocks and block rounding. Free space was read once before and once after, so this is not an exact accounting.

### After removal

- **Clock.** 07:45:51Z for the host checks, 07:45:53Z for the Dagster listing.
- **Health.** PostGIS and code healthy. Code, PostGIS, webserver and daemon still up 25 hours, so none restarted. NRestarts 0, unchanged. `fire-exposure.service` active.
- **Configuration.** The PostGIS data mount source is still `/srv/fire-exposure/pg`. One host.env line names `/srv/fire-exposure/pg`, unchanged.
- **Dagster.** Code location `fire_exposure` LOADED, 0 runs in progress. Run counts, the eight daily_refresh runs, schedule states and sensor states are identical to the preflight listing: a diff of the two listings without the clock line is empty. No run started between the checks.
- **Containers.** 29 containers checked, 0 mount the old path.
- **Free space.** `/mnt/data` 2,146,805,428,224 bytes free.

### Rollback and recovery

The rollback in the 2026-12-05 entry (set host.env back to `/mnt/data/fire-exposure/pg` and restart) no longer applies, because that directory no longer exists. That entry stays unchanged as history.

- Recovery is now from the nightly `pg_dump` in `/mnt/data/fire-exposure/curated/pgdump`. It covers the meta, core and mart schemas of the `exposure` database.
- `ref` is rebuilt from the OSM and ABS extracts. The `dagster` database, which holds run history, is not in the dump.
- A host.env that names the removed path would fail the start rather than start an empty cluster, because the compose bind has `create_host_path: false` and `deploy/ship.sh` checks that the data path is a directory.

### Acceptance criteria

1. Preflight readings: clock 07:45:19Z inside the window, 0 runs in progress (rechecked at 07:45:42.945Z), host.env and the mount source both `/srv/fire-exposure/pg`, 0 of 29 containers mounting the old path, eight daily_refresh SUCCESS runs after 06:03Z, `pg_restore --list` exit 0 on 2026-12-07.dump, 0 entries with an mtime after 2026-12-05 06:00:41Z, and 2,549 files and 787,409,578 bytes: Met.
2. Removed without root through the uid 999 container and `rmdir`, and the path no longer exists. Free space 2,146,017,521,664 bytes before and 2,146,805,428,224 bytes after: Met.
3. After removal PostGIS and code are healthy, the mount source is unchanged, the code location is LOADED, 0 runs are in progress, and run counts and schedule and sensor states are unchanged: Met.
4. This entry exists with the readings and the rollback statement, and no earlier section was edited: Met.
5. `docs/walkthroughs/61-old-pg-dir-removed.md` has the four H2 sections, and `tests/test_old_pg_dir_records.py` pins the heading and the headings: Met.
6. The gates pass and `scripts/scan-identity` prints nothing: the full pytest run gave 1316 passed, 1 skipped and 3 deselected, ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` printed nothing: Met.

## 2026-12-07 Daily hotspots failure for partition 2026-12-04

Story st-5b19 recorded and fixed, in the repo, the failure of the daily hotspots step for partition 2026-12-04. It was found by st-168e segment B. The readings below are read-only, made on 2026-12-07 between 11:05Z and 11:15Z, outside the no-touch windows. They were Dagster GraphQL queries through the webserver container. There were 0 changes to luminosity, nothing was left on the host, and no container environment was read. The fix is in this branch and is not shipped. No ship, no run and no Dagster launch happened in this story. Times are UTC by the luminosity clock.

### Failed runs

- **Count.** Dagster had 9 runs with status FAILURE on 2026-12-07. Exactly three were created since 2026-12-05 00:00Z. The other six are the backfill and golden-run failures of 2026-11-17 to 2026-11-21, before the window.
- **Shape.** All three are job `daily_assets` with the tag schedule `daily_refresh`, partition 2026-12-04, failure_reason `STEP_FAILURE` at step `hotspots`. Step `firms_raw` was SUCCESS in each.

  | Tick | Run id | Partition | Step | Error class |
  |---|---|---|---|---|
  | 2026-12-05 (02:20:18Z to 02:20:32Z) | 38f45ecf-6202-4bcd-9c0d-2538697c93c9 | 2026-12-04 | hotspots | dagster._core.definitions.events.Failure |
  | 2026-12-06 (02:18:53Z to 02:19:22Z) | e97a3489-b924-442d-8160-b8938f1fe4de | 2026-12-04 | hotspots | dagster._core.definitions.events.Failure |
  | 2026-12-07 (02:18:58Z to 02:19:13Z) | 67843bd7-740d-4b44-a5a6-a47c670fde7a | 2026-12-04 | hotspots | dagster._core.definitions.events.Failure |

- **Error text.** Identical in all three and it holds no secrets. The `Failure` is raised by `steps.failures_scrubbed`, which hides the original exception with `from None`. The message is `DuplicateHotspotError: hotspot_id 02f31f308eabc918696743d05696ddf618c78ab2 appears twice with different values in: frp, bright_ti4, bright_ti5`.
- **Skipped downstream.** The five `hotspots_*` asset checks, `exposure_daily` and its three checks.

### Root cause

`validate_slice` in `src/fire_exposure/load/hotspots.py` refused the whole body when two rows shared a `hotspot_id` with different values (rule 5 of the loader re-run rules in that module, walkthrough 10). The id is the sha1 of longitude and latitude at 5 dp, the UTC minute, the instrument and the satellite.

- **The body.** The landed file `raw/firms_viirs_noaa20_nrt/<stamp>/VIIRS_NOAA20_NRT_2026-12-04.csv` has 2468 data lines and the same content on all three ticks. It holds two pairs of separate detections, both from N20 at 16:28Z.

  | Latitude | Longitude | bright_ti4 | bright_ti5 | frp | hotspot_id |
  |---|---|---|---|---|---|
  | -19.5337 | 123.60883 | 343.33 and 345.04 | 266.53 and 268.81 | 5.38 and 4.43 | 02f31f308eabc918696743d05696ddf618c78ab2 |
  | -19.52851 | 123.61006 | 346.7 and 349.99 | 273.06 and 274.28 | 10.42 and 11.2 | 18edda615d590dd684363122d7109551bd3aa967 |

  Within each pair scan 0.35, track 0.57, confidence n, version 2.0NRT and daynight N are equal. The second id is not named in the error, because the first conflict aborts validation.
- **Scope of the data problem.** A scan of all 1398 landed FIRMS CSV files found conflicting ids in this one file only. The NOAA21 and MODIS 2026-12-04 bodies have none.
- **Effect.** The check runs before the transaction, and NOAA20 precedes NOAA21 and MODIS in the load order (SNPP ended 2026-11-02). So `core.hotspot_slice` has no slice for 2026-12-04 for any sensor. The slices for 2026-12-02, 2026-12-03, 2026-12-05 and 2026-12-06 all exist for all three sensors. There is no 2026-12-04 exposure.
- **Classification.** The check is a deliberate blocking data check on upstream FIRMS data, and the loader had no policy for this case. The failure was correct as a refusal of ambiguous data and wrong in scope. Exposure filters on confidence class and position, not on FRP or brightness, so either row gives the same exposure.

### Fix

In this branch, not shipped.

- **Rule.** Conflicting same-id rows are resolved by keeping the higher `confidence_pct`, then the higher `frp`, then the first seen. Identical duplicates still collapse as before.
- **Visibility.** Each discarded row is logged at WARNING with the id and the differing field names. `conflicts_resolved` is returned on `SliceLoadResult`, stored in the `loaded` run counts, and shown in the CLI line.
- **Removed.** `DuplicateHotspotError` no longer exists.
- **Tests.** `tests/test_load_hotspots.py` reproduces the failure with the four real rows. It fails with `DuplicateHotspotError` before the fix and passes after.

### Repair path and approvals

Nothing was shipped or run in this story. Jarrod chose this design on 2026-12-07: keep the row with the higher confidence, then the higher FRP, log a WARNING and count `conflicts_resolved`. It replaces the refusal in rule 5 of the loader re-run rules in `src/fire_exposure/load/hotspots.py`. He also approved shipping main once as soon as this story merges, with `deploy/ship.sh`, inside 04:30Z to 15:00Z and with no run in progress. That means today if ready before 15:00Z, otherwise 2026-12-08 after 04:30Z. There is no manual single-partition run.

- **Retry window.** Each daily tick covers the five days before the tick date. The 2026-12-08 tick covers 2026-12-03 to 2026-12-07, and the 2026-12-09 tick covers 2026-12-04 to 2026-12-08. Either tick retries 2026-12-04 after the ship, and the 2026-12-10 tick is the first that no longer covers it.
- **Ship today.** The 2026-12-08 tick repairs 2026-12-04.
- **Ship on 2026-12-08.** That tick fails once more the same way, and the 2026-12-09 tick repairs 2026-12-04.
- **Follow-up.** The ship and the check that 2026-12-04 loaded are a follow-up story, because `deploy/ship.sh` ships only main commits.

### Acceptance criteria

1. The three failed runs are recorded with tick, run id, partition, step, error class and the error text, and the other six FAILURE runs are placed before the window: Met.
2. The root cause is stated with the two conflicting id pairs, and the test `tests/test_load_hotspots.py` reproduces it with the four real rows: Met.
3. The repair path, the retry window and Jarrod's approvals are recorded, and nothing was shipped, run or launched: Met.
4. This entry exists, `docs/walkthroughs/62-hotspots-partition-failure.md` has the four H2 sections, `docs/walkthroughs/10-slice-replace.md` points to it, and `tests/test_hotspots_partition_failure_records.py` pins them, with no earlier section edited: Met.
5. The gates pass and `scripts/scan-identity` prints nothing: the full pytest run gave 1342 passed, 1 skipped and 3 deselected, ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` printed nothing: Met.

## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded

Story st-34c7 is the follow-up to st-5b19, which fixed the loader in the repo but could not ship it, because `deploy/ship.sh` ships only commits on main. Jarrod approved shipping main once on 2026-12-07, inside 04:30Z to 15:00Z and with no run in progress. There was no manual partition run, no manual site run, and no hand S3 upload or invalidation. Segment A shipped on 2026-12-07. Segment B read the results after the 2026-12-08 daily tick, at 11:34Z to 11:35Z by the luminosity clock. No tracked code changed in this story. The shipped main carries the st-5b19 resolution rule for same-id hotspot rows and the st-550e Emergency WA notice on the site. Times are UTC by the luminosity clock.

### Ship

- **Sha.** `deploy/ship.sh` was run once for main `b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`. The previous release was `6d070698ae23648d11606a09768134a4bd296800`, so `current` pointed at `releases/6d070698ae23648d11606a09768134a4bd296800` before and at `releases/b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3` after.
- **Dry run.** `deploy/ship.sh --dry-run` for that sha exited 0 and printed 9 lines. Then one ship followed.
- **Run.** It started at 2026-12-07T13:37:14Z, was backgrounded with nohup and exited 0. The output was 80 lines and ended with "no migrations to apply" and "CHECKPOINT". A scan of it for secret, password, key, dsn and home path found nothing. The build used cached layers and took 0.5 s.
- **Rollback.** None was needed and none was run. The ship was not repeated.

### Preflight

- **Clock.** The luminosity clock read 13:37:00Z on 2026-12-07, inside 04:30Z to 15:00Z and outside the 01:50Z to 04:30Z and 15:20Z to 16:10Z no-action windows. It was rechecked at 13:37Z just before the start.
- **Runs.** Dagster had 0 runs in progress. Runs by status were SUCCESS 466, FAILURE 9 and CANCELED 350.
- **Tick margin.** The next schedule tick was `daily_refresh` at 2026-12-08T02:17Z, about 12 h 40 min after the start, so the 90 minute margin was clear.
- **Timers.** The nearest fire-exposure timers were the backup at 15:30Z (about 113 minutes after the start) and logrotate at 13:00Z the next day. None was within 30 minutes. User timers that are not fire-exposure units were ignored, as in the st-2bfd and st-168e ships.
- **Local main.** `git rev-parse main` printed the shipped sha, the ancestor check (`git merge-base --is-ancestor`) exited 0, and the working tree was clean.
- **Before.** Postgis and code were healthy on `fire-exposure:6d070698ae23648d11606a09768134a4bd296800`. `fire-exposure.service` was active with NRestarts 0 and the location `fire_exposure` was LOADED.

### Health after the ship

- **Services.** The first healthy poll was at 13:37:59Z, 45 s after the start. Postgis was Up (healthy), code was Up (healthy), and dagster-webserver and dagster-daemon were Up. The end clock was 13:38:07Z, before 15:00Z.
- **Release.** `current` pointed at `releases/b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`. The code, dagster-webserver and dagster-daemon images were all `fire-exposure:b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`, and `FIRE_EXPOSURE_GIT_SHA` in the code container was the same sha. Only that one variable was printed.
- **Unit.** `fire-exposure.service` was active with NRestarts 0.
- **Dagster.** The code location `fire_exposure` was LOADED and 0 runs were in progress at 13:38Z. `daily_refresh` was RUNNING (next 2026-12-08T02:17Z) and `osm_monthly` was RUNNING (next 2027-01-03T03:41Z). `sp_catchup` and `verify_dea_weekly` stayed STOPPED. The sensors `site_after_daily` and `run_failure_alert` were RUNNING. Schedules and sensors were unchanged and the run counts were unchanged at SUCCESS 466, FAILURE 9 and CANCELED 350.

### The 2026-12-08 tick

The segment B reading on 2026-12-08 at 11:34Z found the stack unchanged: the same release, all four services up, 0 runs in progress, the location LOADED, `daily_refresh` RUNNING (next 2026-12-09T02:17Z) and `site_after_daily` RUNNING. The ship was on 2026-12-07, so the 2026-12-08 tick ran the new code. Six runs carry the tag `fire_exposure/tick_date=2026-12-08`: five `daily_assets` partition runs and one `site_job` run. All six succeeded.

| Partition | Status | Start | End |
|---|---|---|---|
| 2026-12-03 | SUCCESS | 02:17:08Z | 02:18:44Z |
| 2026-12-04 | SUCCESS | 02:17:10Z | 02:18:44Z |
| 2026-12-05 | SUCCESS | 02:18:49Z | 02:20:18Z |
| 2026-12-06 | SUCCESS | 02:18:53Z | 02:20:22Z |
| 2026-12-07 | SUCCESS | 02:20:26Z | 02:21:22Z |
| site (`site_job`) | SUCCESS | 02:23:07Z | 02:23:18Z |

- **The 2026-12-04 run.** Run `200b4139-d9b2-4595-bbdf-e524489acbda` was SUCCESS, from 02:17:10Z to 02:18:44Z. Its step `firms_raw` succeeded and fetched MODIS 1526 bytes, VIIRS_NOAA20 209676 bytes and VIIRS_NOAA21 145414 bytes. Its step `hotspots` succeeded and `exposure_daily` succeeded. Each daily run has 11 steps and all were SUCCESS, none skipped: `firms_raw`, `hotspots`, five hotspot checks, `exposure_daily` and three exposure checks.
- **Totals.** At the end of the reading 0 runs were in progress. Runs by status were SUCCESS 472 (466 plus the 6 tick runs), FAILURE 9 and CANCELED 350. The FAILURE count did not change, so no tick run failed.

### Conflicts resolved

- **From `meta.run`.** For partition 2026-12-04 the `hotspots` step run (started 02:17:24Z, finished 02:17:27Z) stored these `loaded` counts: MODIS action created, row_count 16, conflicts_resolved 0, duplicates_collapsed 0. VIIRS_NOAA20 action created, row_count 2466, conflicts_resolved 2, duplicates_collapsed 0. VIIRS_NOAA21 action created, row_count 1716, conflicts_resolved 0, duplicates_collapsed 0.
- **From Dagster.** The metadata of the `hotspots` asset in run `200b4139-d9b2-4595-bbdf-e524489acbda` holds the same `loaded` values and an empty `unlanded`. So conflicts_resolved 2 is the total, all in VIIRS_NOAA20, and it matches the two conflicts expected from the st-5b19 readings.
- **WARNING lines.** The Dagster event log of the run (118 events) holds no message with the text conflict and no WARNING or ERROR event. The captured compute log for step `hotspots` was empty. The code container log for 02:17Z to 02:19Z, filtered on hotspot ids, holds the two WARNING lines, and they name the two ids from st-5b19:
  - `02f31f308eabc918696743d05696ddf618c78ab2` appears twice with different values in: frp, bright_ti4, bright_ti5.
  - `18edda615d590dd684363122d7109551bd3aa967` appears twice with different values in: frp, bright_ti4, bright_ti5.
  - The info line read "VIIRS_NOAA20: created 2466 rows from VIIRS_NOAA20_NRT (0 duplicates collapsed, 2 conflicts resolved)". The lines for the other partitions in the same window show 0 conflicts resolved.

### Loaded data for 2026-12-04

- **Slices.** `core.hotspot_slice` for utc_date 2026-12-04 has three rows, all product NRT and all from the `hotspots` step run of the 2026-12-04 run:

  | Sensor | Source | row_count | loaded_at |
  |---|---|---|---|
  | MODIS | MODIS_NRT | 16 | 2026-12-08 02:17:27Z |
  | VIIRS_NOAA20 | VIIRS_NOAA20_NRT | 2466 | 2026-12-08 02:17:24Z |
  | VIIRS_NOAA21 | VIIRS_NOAA21_NRT | 1716 | 2026-12-08 02:17:26Z |

  The neighbour dates 2026-12-03 and 2026-12-05 to 2026-12-07 each have three slices as well.
- **Hotspots.** `core.hotspot` for 2026-12-04 has MODIS 16, VIIRS_NOAA20 2466 and VIIRS_NOAA21 1716 rows, equal to the slice row counts.
- **Exposure.** `mart.exposure_daily` for 2026-12-04 has 94 rows, with sum(buildings_exposed) 13192 and sum(hotspots) 949. The `exposure_daily` asset wrote 94 rows with building_version_id 2 and history_version_no 1, and unassigned_buildings_exposed was 0 for 1000, 5000 and 10000.
- **Computed and current.** `mart.exposure_computed` has one row for 2026-12-04, filter_profile default and building_version_id 2. `mart.exposure_current` has 94 rows for 2026-12-04.

### Site

- **Run.** The sensor `site_after_daily` requested exactly one run with run key `site:2026-12-08`: run `1c99132a-4fe9-493b-b4b4-ace5ea4ac738`, job `site_job`, tagged `dagster/sensor_name=site_after_daily`. It was SUCCESS from 02:23:07Z to 02:23:18Z, after the last daily run of the tick ended at 02:21:22Z. Its step `site` succeeded.
- **Materialization.** uploaded 8, unchanged 383, deleted 0 and latest_date 2026-12-07. The uploaded count is at least 1 because `index.html` changed with the notice.
- **Sensor ticks.** Of the 200 most recent ticks, from 2026-12-07T18:57Z, the tick at 2026-12-08T02:23:00Z was SUCCESS and requested that run. The other 199 were SKIPPED with the reason "no daily tick has finished since the last site publish", and none had an error. The ticks at 11:33Z and the 11 before it were all SKIPPED. `site_after_daily` is RUNNING.
- **CloudFront.** `https://dezbazxl8aqhc.cloudfront.net/index.html` returned `200`. It holds one element with `id="emergency-wa-notice"` and one link `https://www.emergency.wa.gov.au/` (www.emergency.wa.gov.au). The notice was there on the first read, so no polling was needed.
- **Status.** `status.json` shows latest_date 2026-12-07, which is the tick date minus one day. Its `last_daily_run` has partition_date 2026-12-07, status succeeded, started 2026-12-08T02:21:06Z, finished 2026-12-08T02:21:10Z and failed_step null. `status.html` also holds one notice element.
- **Direct S3.** The direct S3 `index.html` returned `403`. The bucket stays private.

### Deviations and observations

- Segment B read the stack at 11:34Z to 11:35Z on 2026-12-08, about nine hours after the 02:17Z tick, and the checks needed no polling. The readings were read-only and nothing was launched.
- The 2026-12-04 partition was also covered by the 2026-12-09 tick. That is the second of the two ticks that the five-day lookback gives, and it is not needed now. The 2026-12-10 tick is the first that no longer covers 2026-12-04.
- The Dagster event log and the compute log do not carry the WARNING lines. They are in the code container log only.
- Otherwise there were no deviations. There was no manual partition run, no manual site run, no hand S3 upload or invalidation, and no change to a schedule or sensor. The ship was done once and not repeated.

### Acceptance criteria

1. Main was shipped once after a clean dry run, with the preflight and post-ship readings recorded: Met. The dry run exited 0, the ship exited 0 at 13:37:14Z on 2026-12-07 with no rollback, and the stack was healthy at the shipped sha by 13:37:59Z.
2. After the first tick following the ship, the 2026-12-04 run is SUCCESS, the three slices exist, the exposure rows exist and the conflicts resolved count is recorded: Met. Run `200b4139-d9b2-4595-bbdf-e524489acbda` is SUCCESS, the three `core.hotspot_slice` rows exist, `mart.exposure_daily` has 94 rows, and conflicts_resolved 2 is recorded for VIIRS_NOAA20.
3. The sensor-requested site run succeeded and the live `index.html` has the `emergency-wa-notice` element and the Emergency WA link: Met. Run `1c99132a-4fe9-493b-b4b4-ace5ea4ac738` (run key `site:2026-12-08`) is SUCCESS, and `index.html` has 1 notice element and the link.
4. This section and walkthrough 63 exist and a test pins them, with no manual partition or site run and no hand S3 upload or invalidation: Met. The files are `docs/walkthroughs/63-hotspots-fix-shipped.md` and `tests/test_hotspots_fix_shipped_records.py`.
5. The gates pass and `scripts/scan-identity` prints nothing: the full pytest run gave 1371 passed, 1 skipped and 3 deselected, ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` printed nothing: Met.

## 2026-12-08 History rewritten to remove home paths

Story st-5344 rewrote local main to remove six absolute home paths from story board files before the repo goes public (H6). Jarrod chose option (a) of the story question on 2026-12-08: rewrite local main with git-filter-repo and replace the paths with `.worktrees/st-<id>`. It ran in the first gap with no other story in progress, after st-34c7 closed. Nothing was pushed and no visibility changed. Pushing main and the flip stay Jarrod's.

### Why

Six commits that were not on origin each added one home path in a story board file. A scan of every commit's added lines with the `scripts/scan-identity` patterns found no email, no IP and no other identity hit. The earlier `scripts/scan-history` checked identity on the working tree only, so these commits were not caught.

| Old id | New id | Date | File under `stories/` |
|---|---|---|---|
| `e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8` | `49695b79f37310671ae6fa5daf94bd4e6b98d37c` | 2026-11-23 | `st-06f9-build-the-static-heat-source-mask-from-d.md` |
| `8cc7c5c796a7ef94163ff0b4c2d013c5097a3d0a` | `aa3a5104f218b09643d565522f126e7445f431e1` | 2026-11-28 | `st-ae73-ship-main-to-luminosity-before-the-first.md` |
| `c238c9939c5d918ade1321a5d7b5e4afb9b1b157` | `67b0e72413f5c8c1d20287cdae2f0704a7d3085c` | 2026-12-02 | `st-845d-switch-the-exposure-building-count-to-th.md` |
| `85e85ebd0675a6a7b317815836537d5bb74bac0b` | `ec325715e99849ba45f92b8b413c099315564621` | 2026-12-02 | `st-845d-switch-the-exposure-building-count-to-th.md` |
| `6d070698ae23648d11606a09768134a4bd296800` | `07097cf350010152725d5622d2e9f62a526f6790` | 2026-12-06 | `st-bd54-publish-the-site-to-s3-after-each-daily.md` |
| `75ed2e2d7efc05f968a1ea30490aa6eb85f05294` | `112ace955e2dbab73e6d0a174ff7f8b6d63f89f1` | 2026-12-07 | `st-550e-point-site-readers-to-emergency-wa-for-c.md` |

### Method

- **Backup.** A bundle of all refs, `pre-rewrite-all.bundle`, was made outside the repo with `git bundle create --all`. Its sha256 is `6edb3e5756e1de82a20b4953812870c85c92e553013dd89531c767b2f8960586`. No backup ref was made in the repo, because a ref there could be pushed.
- **Rewrite.** It ran in a throwaway clone made with `git clone --no-local`, never in the main checkout. The tool was git-filter-repo with `--refs` set to main and story/st-5344, `--replace-text` replacing the worktree home path with `.worktrees/st-<id>`, and `--preserve-commit-hashes`.
- **Moving the refs.** The clone's branches were fetched into temporary refs. Then `git update-ref <ref> <new> <old>` moved main and story/st-5344, and the temporary refs were deleted. The main checkout was not reset, so its uncommitted board files stayed.

### Result

| | Old | New |
|---|---|---|
| main tip | `a4a68c7177f6e6cb7cfd002d72c16dd4880f1ff3` | `51ec69c6945e8a37c16b0613f90f9ed49e24cfb7` |
| story/st-5344 tip | `a4a68c7177f6e6cb7cfd002d72c16dd4880f1ff3` | `51ec69c6945e8a37c16b0613f90f9ed49e24cfb7` |
| tree id | `b962cba340a5b2f02f965990a2dfe9b7cfb8ba81` | `b962cba340a5b2f02f965990a2dfe9b7cfb8ba81` |

- **Count.** The history has 203 commits before and after.
- **Ids.** 72 commit ids changed, from e8d95bb to the tip. The 131 commits before e8d95bb keep their ids.
- **Trees.** 25 of the 72 commits have a different tree. Every difference is under `stories/` and is one of 36 path lines. The other 47 changed ids differ only because a parent id changed. The final trees are equal, so no board-file line differs at the tip.
- **Origin.** `origin/main` 8cfd44b is still an ancestor of main, so the next push of main is a fast-forward and needs no force.
- **Checks that passed.** The per-commit identity scan found nothing. The tree ids are equal. The ancestor check exited 0. The commit count is unchanged. The commits before e8d95bb are unchanged.

### Scan from now on

`scripts/scan-history` now runs `scripts/scan-identity --history`, which checks the added lines and the message of every commit. A home path added in any commit is flagged before H6, even if a later commit removes it. If one appears, the same procedure runs again: a bundle outside the repo, a rewrite in a throwaway clone, the four checks, then `git update-ref` with the old value, and a new section here.

### Old-to-new commit ids

Any old commit id quoted anywhere in the repo, in a commit message or in the evidence files is read through this map. The quoted ids in current docs were deliberately not edited, because a commit message cannot be edited without a further rewrite and one place that stays old would be less clear than one rule. The table covers every id of 7 characters or more in a tracked file on the old main that named a renumbered commit. Each new id has the same length as the quoted one.

| Quoted id | New id | Subject |
|---|---|---|
| `0902644` | `5ff1e91` | st-2bfd: Record the PostGIS data move to the root SSD on luminosity |
| `20afff0` | `8e92ffb` | story st-1380: board update |
| `21ac92a` | `b5a2de3` | story st-6527: board update |
| `27b80a2` | `c81fb81` | story st-1551: Stop deploy/ship.sh restarts from killing PostgreSQL mid-checkpoint |
| `46802e7` | `86ce0a2` | story st-7b54: board update |
| `4bb236e` | `a8194e4` | story st-deb5: board update |
| `515445e` | `e455237` | story st-592f: board update |
| `59bb6e8` | `f3b6e22` | story st-ae73: Ship main to luminosity before the first osm_monthly tick |
| `5a11dc5` | `54774c3` | story st-970e: board update |
| `5a11dc5c` | `54774c33` | story st-970e: board update |
| `5a11dc5c0c167a1a85089a05c02653423cf15cff` | `54774c33645cabd3aed4e7a7c10ae1db7a945726` | story st-970e: board update |
| `60e7819` | `f9f13ee` | story st-1950: board update |
| `60e7819609e765b03bb158c07dcd76fd96feb963` | `f9f13eec9a8ca31a0c866c7832297b7f22f10ce1` | story st-1950: board update |
| `648e650` | `0d7bba5` | st-deb5: Fall back to the newest served OSM extract and skip extracts not newer than the loaded version |
| `669abdf` | `a7db581` | st-845d: Record the join-order diff, timings and walkthrough 51 |
| `68febdd` | `34ef649` | st-bd54: Publish the site to S3 and CloudFront after each daily run |
| `6d07069` | `07097cf` | story st-bd54: board update |
| `6d070698ae23648d11606a09768134a4bd296800` | `07097cf350010152725d5622d2e9f62a526f6790` | story st-bd54: board update |
| `6d09563` | `f6cf7cc` | st-3b92: tune the advisory data checks so they separate normal from odd dates |
| `75ed2e2` | `112ace9` | story st-550e: board update |
| `8009144` | `b74b328` | st-12b3: Finish the README for the public repo |
| `85e85eb` | `ec32571` | story st-845d: board update |
| `88f2cce` | `aaf6a8b` | story st-168e: board update |
| `8bfc6c9` | `38038cd` | story st-694b: board update |
| `8cc7c5c` | `aa3a510` | story st-ae73: board update |
| `9170c77` | `324570a` | st-f0bf: Record the clean PostGIS restart on the 5a11dc5 ship |
| `9c2631f` | `5201acd` | story st-f0bf: board update |
| `b4332c4` | `3ff0f78` | story st-5b19: board update |
| `b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3` | `3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57` | story st-5b19: board update |
| `c1e3c74` | `19fe8b3` | st-34c7: Record the hotspots conflict fix ship and the 2026-12-04 load |
| `c238c99` | `67b0e72` | story st-1551: board update |
| `c238c9939c5d` | `67b0e72413f5` | story st-1551: board update |
| `c238c9939c5d918ade1321a5d7b5e4afb9b1b157` | `67b0e72413f5c8c1d20287cdae2f0704a7d3085c` | story st-1551: board update |
| `ce2b40f` | `f6a270c` | story st-2bfd: board update |
| `d6e082b` | `61455cc` | story st-e5b7: board update |
| `d6e082b9440b2154df65beaea72d49f9d61b0503` | `61455ccbd4b7e9071da42a410e981d294ba4cd7c` | story st-e5b7: board update |
| `d87ae8c` | `c03bfdf` | st-1950: Read the PostGIS data path from untracked host config |
| `e8d95bb` | `49695b7` | story st-06f9: board update |
| `e8d95bbe` | `49695b79` | story st-06f9: board update |
| `e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8` | `49695b79f37310671ae6fa5daf94bd4e6b98d37c` | story st-06f9: board update |
| `ec6ca54` | `5e37a6f` | story st-3b92: board update |
| `ef87507` | `b36d176` | st-ae73: Record the OSM fallback ship to luminosity |
| `fd323fa` | `6144305` | st-845d: Join mesh blocks after DISTINCT in the exposure building count |

### Releases on luminosity

- **Names.** The release directories and the images on luminosity stay named by the old shas. Nothing was changed there.
- **Re-shipping.** `deploy/ship.sh` requires the sha to be on main, so the old shipped sha `b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3` (new id `3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57`) cannot be shipped again by its old id.
- **Next ship.** The next ship uses a new id from this map or a later commit.
- **Rollback.** A rollback still uses `deploy/ship.sh`, as in walkthrough 24b, but with the new id of the target commit from the map above (the id that is on main now). It builds a new release directory under that id. Repointing `current` by hand is not enough on its own, because it does not reinstall the units or restart `fire-exposure.service`, so the running release would not change.

### Old objects

The old objects remain in the local object database, and the old main stays reachable through the reflog of main in the main checkout and through the bundle. The reflog copy lasts about 30 days by default, because the gc settings are unset, and after that auto gc can prune the unreachable commits. The bundle sits in the orchestrator scratchpad on lux, which a reboot of lux clears, so it is not durable as it stands. Jarrod should copy the bundle to a durable place outside the repo and check its sha256 against the value above, if he wants the old history kept past those 30 days. The home paths remain in the old objects until they are pruned or the bundle is deleted.

### Acceptance criteria

1. Jarrod's chosen approach is recorded in a story note before anything is rewritten: Met. The note of 2026-12-08 on st-5344 records option (a), the timing and the steps.
2. The rewrite ran after an outside-the-repo backup, the identity scan of every commit is clean, `git merge-base --is-ancestor origin/main main` exits 0, and the new main tree equals the old one: Met. The bundle is `pre-rewrite-all.bundle`, the tree id is the same on both sides, and the only tree differences in earlier commits are the 36 path lines under `stories/`.
3. This section records the rewrite, the date and the old-to-new id map for every quoted id: Met. Quoted ids in current docs are covered by the map and were not edited.
4. `scripts/scan-history` also scans the added lines of every commit, with a test that pins it: Met. `scripts/scan-identity --history` is wired into `scripts/scan-history`, and `tests/test_scan_history.py` and `tests/test_scan_identity.py` pin it.
5. The gates pass and `scripts/scan-identity` prints nothing: Met. The full pytest run gave 1496 passed, 1 skipped and 3 deselected, ruff check, ruff format --check and mypy are clean, `scripts/scan-identity` and `scripts/scan-identity --history` printed nothing, and `scripts/scan-history` exited 0 with all three summary lines clean.

## 2026-12-08 Off-site sync added, not yet shipped

Story st-6e43 adds a weekly off-site copy of the newest `pg_dump` and every raw FIRMS file to the private versioned bucket `jazzdos-fire-exposure-backup` in ap-southeast-2. The code, tests, deploy files and records merge to main with this story. Nothing was shipped to luminosity and nothing was run against the real bucket, so this section claims no run results.

### What landed in the code

- **Command.** `fire-exposure offsite-sync [--dry-run]` in `src/fire_exposure/cli/offsite.py`, backed by `src/fire_exposure/offsite.py`. It copies every file under the `firms_*` raw datasets, plus the newest nightly dump and its `.counts` sidecar. The key is the path relative to the data root. Presence is checked by key only, so a key already in the bucket is never uploaded again, and nothing is ever deleted. With no dump it syncs the raw files, then exits 1 so the alert unit fires.
- **Keys.** `.env.tpl` now references `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY`, the fields of the backup uploader already in the 1Password item `fire-exposure` in vault `luminosity`. The compose `code` service passes both.
- **Timer.** `deploy/systemd/fire-exposure-offsite.service` and `.timer` run the command weekly, `Sun *-*-* 05:11:00 UTC`, through `docker compose -p fire-exposure exec -T code`, with `OnFailure=fire-exposure-alert@%n.service`. `deploy/backup/install.sh` now installs and enables the pair.

### Deviation: bucket name and region are literals

The story text had the bucket name and region as `op://` references. They are literals in `deploy/compose.yaml` (`FIRE_EXPOSURE_BACKUP_BUCKET` and `FIRE_EXPOSURE_BACKUP_REGION`), as for the site. If an `op://` reference named a field that does not exist, `op run` would fail for the whole stack and for the Discord alert unit. The bucket name is already tracked in `infra/variables.tf`, so it is not a secret.

### Split to a follow-up story

The luminosity part moves to a follow-up story that the orchestrator files: ship, `deploy/backup/install.sh`, the first sync, the object count, the timer listing and the restore comparison. The reason is that `deploy/ship.sh` ships only commits on main, so none of it can happen before this story merges. The acceptance criterion that needs a run on luminosity moves with it.

### Restore credential gap

The backup uploader policy in `infra/iam.tf` allows only `s3:PutObject` and `s3:ListBucket`. It has no `s3:GetObject`, so it cannot download, and it was not widened. Restoring from the bucket needs a credential that can read it. The options for Jarrod:

- **(A)** Use the existing operator AWS profile on lux, the one used for H4, for a one-off read-only download of the dump and its `.counts` sidecar. Then run `restore-test.sh <dump>` on luminosity against the downloaded dump.
- **(B)** Add a read-only policy and key by hand, as a new human step.
- **(C)** Compare only the object sizes from a listing. This does not restore anything and does not meet the story.

No key was created and no policy was changed.

### What the follow-up will record

- The first-run object count in the bucket, against the file count from `fire-exposure offsite-sync --dry-run` before the run.
- The output of `systemctl --user list-timers` showing `fire-exposure-offsite.timer`.
- The restore comparison: the dump restored from the bucket and its `.counts` sidecar checked by `restore-test.sh`.

### Standards inventory

The inventory change is the patch `docs/handoffs/2026-12-standards-inventory-offsite.patch`. Jarrod applies it at merge with `git am -3`. Nothing in `~/Documents/standards` was changed.

## 2026-12-11 History rewritten to remove a home path

Story st-9c33 rewrote local main to remove one absolute home path that commit ff4ea26 added in a story board file. Jarrod's standing answer on st-5344 (2026-12-08) covers this case: if a new home path lands in a commit before H6, the same procedure runs again. It ran with no other story in progress. Nothing was pushed and no visibility changed. Pushing main and the flip to public stay Jarrod's.

### Why

`scripts/scan-identity --history` printed one line on 2026-12-11. Commit ff4ea26 (story st-9fcb: board update) added a heading line in `stories/st-d8eb-check-the-first-reported-and-latest-view.md` that named the st-d8eb worktree by its absolute path. The st-d8eb orchestrator had recorded a planner plan with that path. The later commit 8385b28 (story st-d8eb: board update) had already fixed the line in the tree, and the tree scan printed nothing, but the line stayed in the added lines of ff4ea26 and so in history. The repo goes public at H6, so history had to be fixed as well.

| Old id | New id | Date | File under `stories/` |
|---|---|---|---|
| `ff4ea26e5186535fb872ec5216d0438f8e76fa0c` | `76f8b113f9ba2c0009cffaf5de0c8929796fd602` | 2026-12-11 | `st-d8eb-check-the-first-reported-and-latest-view.md` |

### Method

- **Backup.** A bundle of all refs, `pre-rewrite-all.bundle`, was made outside the repo with `git bundle create --all`. It is kept in the orchestrator scratchpad on lux. Its sha256 is `b3a084a9e5b8fd79f0aae0341779a4bfe6373d22e29f146694f10275afff618d`. No backup ref was made in the repo, because a ref there could be pushed.
- **Rewrite.** It ran in a throwaway clone made with `git clone --no-local`, never in the main checkout or a worktree. The tool was git-filter-repo with `--refs` set to main and story/st-9c33, `--replace-text` mapping the absolute home prefix of the worktree path to nothing so that the line reads `.worktrees/st-d8eb`, and `--preserve-commit-hashes`.
- **Moving the refs.** The clone's branches were fetched into temporary refs. Then `git update-ref <ref> <new> <old>` moved main and story/st-9c33, and the temporary refs were deleted. The main checkout was not reset.

### Result

| | Old | New |
|---|---|---|
| main tip | `8385b2869ba2252b528793193493e4c917b417c1` | `bde52ff328bc2d1ccd383e478621a13136de3a5d` |
| story/st-9c33 tip | `8385b2869ba2252b528793193493e4c917b417c1` | `bde52ff328bc2d1ccd383e478621a13136de3a5d` |
| tree id | `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7` | `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7` |

- **Count.** The history has 261 commits before and after.
- **Ids.** Three commit ids changed: ff4ea26, the merge 42d16f4 of story/st-d8eb, and 8385b28. Every commit before ff4ea26 keeps its id, and so do the commits f51a665 and c77cdf0 of the merged st-d8eb side branch.
- **Origin.** `origin/main` 8cfd44b is still an ancestor of main, so the next push of main is a fast-forward and needs no force.
- **Checks that passed.** The per-commit identity scan of the clone found nothing. The two tips have the same tree id before and after. The ancestor check exited 0. The commit count is unchanged. `scripts/scan-identity --history` and `scripts/scan-identity` on the main checkout printed nothing. No other ref moved, no temporary ref is left, and `origin/main` is unchanged.

### Old-to-new commit ids

Any old commit id quoted anywhere in the repo is read through this map. The old ids are quoted only in the board files of st-9c33, st-9fcb and st-d8eb under `stories/`. Quoted ids are not edited, as in the st-5344 rewrite, because a commit message cannot be edited without a further rewrite. Each new id has the same length as the quoted one.

| Quoted id | New id | Subject |
|---|---|---|
| `ff4ea26` | `76f8b11` | story st-9fcb: board update |
| `ff4ea26e5186535fb872ec5216d0438f8e76fa0c` | `76f8b113f9ba2c0009cffaf5de0c8929796fd602` | story st-9fcb: board update |
| `42d16f4` | `32a4cbd` | story st-d8eb: Check the first-reported and latest views after a building version change |
| `42d16f4c7df625224a69dd4599deb3089028624b` | `32a4cbdc339b3f0414fe19a06e9048bec19e2aba` | story st-d8eb: Check the first-reported and latest views after a building version change |
| `8385b28` | `bde52ff` | story st-d8eb: board update |
| `8385b2869ba2252b528793193493e4c917b417c1` | `bde52ff328bc2d1ccd383e478621a13136de3a5d` | story st-d8eb: board update |

### Releases on luminosity

None of the rewritten ids was shipped. `deploy/ship.sh` ships only ids that are on main, and luminosity was not touched.

### Old objects

The old objects remain in the local object database. The old main stays reachable through the reflog of main for about 30 days by default, because the gc settings are unset, and through the bundle. The bundle sits in the orchestrator scratchpad on lux, which a reboot of lux clears, so it is not durable as it stands. Jarrod can copy the bundle to a durable place outside the repo and check its sha256 against the value above, if he wants the old history kept. The home path remains in the old objects until they are pruned or the bundle is deleted.

### Acceptance criteria

1. `scripts/scan-identity --history` prints nothing and exits 0: Met. It printed nothing after the rewrite.
2. main has the same tree id before and after the rewrite and origin/main 8cfd44b is still an ancestor of main: Met. The tree id is `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7` on both sides and the ancestor check exited 0.
3. `docs/ops-log.md` records the rewrite with the old-to-new id map for every rewritten commit: Met. This section maps all three rewritten commits.
4. Nothing is pushed: Met. Nothing was pushed and `origin/main` is still 8cfd44b.

## 2026-12-17 Off-site sync shipped, first copy confirmed and restored

Story st-191c is the follow-up to st-6e43, whose luminosity part could not ship because `deploy/ship.sh` ships only commits on main. The ship, the install and the first two syncs ran on 2026-12-09, inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. The story then parked, because the operator AWS session on lux had expired and the bucket could not be listed. After the session was renewed, the bucket checks and the restore comparison ran on 2026-12-17, also inside the window. There was no manual partition run, no manual site run, no hand upload to the site bucket, no CloudFront invalidation and no delete in the backup bucket. No tracked code changed in this story. Times are UTC by the luminosity clock unless a line says AEDT, the host zone (Australia/Sydney, UTC+11).

### Preflight

- **Sha.** `git rev-parse main` printed `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece` at 04:36Z on 2026-12-09, and `git merge-base --is-ancestor` exited 0. The story worktree was at the same commit.
- **Clock.** The luminosity clock read 04:36:45Z, inside 04:30Z to 15:00Z. The next `daily_refresh` tick was at 02:17Z the next day, so the margin was hours. The nearest fire-exposure timers were logrotate at 13:00Z (about 503 minutes away) and backup at 15:30Z (about 654 minutes away). The restore-test timer was weeks away.
- **Before.** `current` pointed at `releases/b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`. The code, dagster-webserver, dagster-daemon and postgis containers were up for 39 hours, with code and postgis healthy. `fire-exposure.service` was active with NRestarts 0. `/mnt/data` had 1.8T available (76% used).
- **Dagster.** A read-only GraphQL query showed 0 runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING. Runs by status were SUCCESS 478, FAILURE 9 and CANCELED 350. The location `fire_exposure` was LOADED, `daily_refresh` and `osm_monthly` were RUNNING, and `sp_catchup` and `verify_dea_weekly` were STOPPED. The sensors `run_failure_alert` and `site_after_daily` were RUNNING.
- **Field names.** The labels on the 1Password item `fire-exposure` in vault `luminosity` were listed by name only. Both `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` are present. No value was printed or saved. The first attempt found no `op` on the non-interactive ssh path and printed nothing; the second added the `.local/bin` directory to the path, as `deploy/ship.sh` does.
- **Dry run.** `deploy/ship.sh --dry-run 28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece` exited 0 and printed 9 planned lines, at 04:37:40Z. The checks were repeated at 04:37:46Z: clock inside the window and 0 runs in progress.

### Ship

- **Run.** `deploy/ship.sh` was run once for `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`. It started at about 04:37:47Z, ended at 04:38:08Z (about 21 s, build layers cached) and exited 0. The output was 83 lines and ended with "no migrations to apply" and "CHECKPOINT".
- **Scan.** A scan of the output for secret, password, key, dsn, token and home path matched one line, the docker build progress line for the registry token pull of the uv image. It names a step and holds no value. No secret, path or address was in the output.
- **Rollback.** None was needed and none was run. The ship was not repeated.

### Health after the ship

- **First poll.** The first healthy poll was at 04:38:42Z. `current` pointed at `releases/28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`. Dagster-webserver, dagster-daemon and code ran image `fire-exposure:28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`, and postgis (restarted with the compose project) and code were healthy.
- **Second check.** At 04:38:51Z `FIRE_EXPOSURE_GIT_SHA` in the code container equaled the shipped sha. The variables `BACKUP_AWS_ACCESS_KEY_ID`, `BACKUP_AWS_SECRET_ACCESS_KEY`, `FIRE_EXPOSURE_BACKUP_BUCKET` and `FIRE_EXPOSURE_BACKUP_REGION` were set, and only their names were read. `fire-exposure.service` was active with NRestarts 0.
- **Dagster.** 0 runs were in progress, the location was LOADED, and the run counts, schedules and sensors were unchanged from the preflight reading.

### Install and timer

- **Install.** `bash ~/projects/fire-exposure/current/deploy/backup/install.sh` ran on luminosity from the new release at 04:40:25Z and exited 0. It printed two lines: a symlink-created line for the offsite timer, and `install: scripts in ~/.local/lib/fire-exposure/backup, units in ~/.config/systemd/user, timers enabled`. Before the install there was no offsite timer.
- **Timer line.** `fire-exposure-offsite.timer` was listed with its next tick Sun 2026-12-13 16:11:00 AEDT, which is Sunday 2026-12-13 05:11 UTC. `systemctl --user cat` showed `OnCalendar=Sun *-*-* 05:11:00 UTC` and `Persistent=true`. The service description is "Copy the newest fire-exposure dump and raw FIRMS files off-site".
- **Other timers.** `fire-exposure-logrotate.timer` next Thu 2026-12-10 00:00 AEDT, `fire-exposure-backup.timer` next Thu 2026-12-10 02:30 AEDT and `fire-exposure-restore-test.timer` next Fri 2027-01-01 00:00 AEDT.

### Off-site sync

- **Precheck.** At 04:40:42Z the newest dump was `2026-12-09.dump` at 31930526 bytes, with its sidecar `2026-12-09.counts` at 233 bytes. Its sha256, recorded for the restore comparison, is `ad5c39d36b2fa6884dba738b7fe2700b71139a36ea6a8eca65fcd7a01f37ca27`. There were 2856 regular files under `raw/firms_*`, 55936617 bytes in total. The byte estimate for the first upload was 55936617 + 31930526 + 233 = 87867376 bytes, about 84 MiB. Free space on `/mnt/data` was 1.8T.
- **Dry run.** `fire-exposure offsite-sync --dry-run`, run with the unit's command through `op run` and `docker compose exec` in the code container, ran from 04:40:53Z to 04:40:56Z and exited 0 with an empty stderr. The final line was `dry run: 2858 would be uploaded, 0 already present`. The 2858 are the 2856 raw files, the dump and its sidecar, and nothing was uploaded.
- **First real run.** The same command without `--dry-run` ran from 04:41:11Z to 04:47:31Z (about 6 min 20 s) and exited 0 with an empty stderr. The final line was `2858 uploaded, 0 already present`. Of the 2859 output lines, 2856 were `uploaded raw/firms_` lines, and the dump keys were `curated/pgdump/2026-12-09.dump` and `curated/pgdump/2026-12-09.counts`. No output line held a URL, secret or key-like string.
- **Second real run.** `systemctl --user start fire-exposure-offsite.service` ran from 04:48:07Z to 04:48:11Z, returned 0, and showed `Result=success` and `ExecMainStatus=0`. The journal line was `0 uploaded, 2858 already present`. It uploaded nothing, so the unit works through `op run`, the credentials and `docker compose exec`.
- **Bucket list that day.** The lux listing with the profile `fire-exposure-tf` failed on 2026-12-09 with an expired session message, and no login was attempted. The count and dump size were read on 2026-12-17 (next section).

### Bucket check and the weekly run

- **Session.** On 2026-12-17 at 04:31Z, `aws sts get-caller-identity --profile fire-exposure-tf` exited 0, so the session was valid. Only `list-objects-v2`, `head-object` and presign calls followed, on the bucket `jazzdos-fire-exposure-backup` in ap-southeast-2.
- **Counts.** Under `raw/firms_` there are 2976 objects (63970666 bytes) and under `curated/pgdump/` there are 4 objects (65118322 bytes). The bucket holds 2980 objects, 129088988 bytes. That is 122 more than the 2858 of the first run: 120 new raw files and the 2026-12-13 dump and sidecar.
- **Dump.** `curated/pgdump/2026-12-09.dump` is 31930526 bytes in the bucket, equal to the size recorded at upload, and its sidecar is 233 bytes, also equal. The other two keys are `curated/pgdump/2026-12-13.dump` (33187330 bytes) and `curated/pgdump/2026-12-13.counts` (233 bytes).
- **Weekly run.** The timer fired once, on schedule. The journal for `fire-exposure-offsite.service` shows Starting at 05:11:21Z on 2026-12-13, `122 uploaded, 2856 already present`, and Finished at 05:11:58Z (about 37 s). The unit state is `Result=success`, `ExecMainStatus=0` and `ActiveState=inactive`. The sync considers only the newest dump, so the 2026-12-09 pair was not a candidate that week: 122 + 2856 = 2978 candidates, which is 2976 raw files plus the 2026-12-13 dump and sidecar.
- **Next tick.** The timer's last trigger was Sun 2026-12-13 16:11:21 AEDT and its next tick is Sun 2026-12-20 16:11:00 AEDT, which is 05:11:00Z that day.
- **This story did not start the unit.** The 2026-12-13 run was the timer's own. The only manual start of the unit was the second sync on 2026-12-09. The checks of 2026-12-17 were read-only on luminosity.

### Restore comparison

- **Read path.** Jarrod chose option A on 2026-12-09 and reconfirmed it on 2026-12-16: the existing operator AWS profile `fire-exposure-tf` on lux, one-off, after a head-object check. The uploader key cannot read, so it was not used. No key was created and no policy changed.
- **Head-object.** `curated/pgdump/2026-12-09.dump` was 31930526 bytes and `curated/pgdump/2026-12-09.counts` was 233 bytes. Both calls exited 0.
- **Before.** At 04:32:27Z the clock was inside the window, no fire-exposure timer was within 30 minutes (backup next at 16:30Z that day), and the backup, restore-test and offsite services were inactive. A scratch directory `<scratch>` was made under `/var/tmp` with mode 0700, outside the release directories and outside `/mnt/data/fire-exposure`, with 225G free. The Dagster query at 04:32:54Z showed 0 runs in progress. The scratch database `exposure_restore_test` did not exist. `restore-test.sh` in `~/.local/lib/fire-exposure/backup` was identical to the copy in the `current` release, which is the release of the shipped sha.
- **Download.** A presigned GET URL (900 s) was made on lux and passed to curl on luminosity over ssh stdin, so the URL was never shown, logged or saved, and the download ran on luminosity, not on lux. The dump (31930526 bytes) and its sidecar (233 bytes) downloaded with curl exit 0 each, and the sizes equaled the head-object sizes.
- **Integrity.** The sha256 of the downloaded dump is `ad5c39d36b2fa6884dba738b7fe2700b71139a36ea6a8eca65fcd7a01f37ca27`, equal to the value recorded at the first copy. A fresh hash of the local dump (still on the host, 31930526 bytes) matched too, and `cmp` of local and downloaded dump and of local and downloaded sidecar found them identical.
- **Restore.** `~/.local/lib/fire-exposure/backup/restore-test.sh <scratch>/2026-12-09.dump` ran from 04:32:58Z to 04:33:10Z (about 12 s) and exited 0. Its first line was `restore-test: dump 2026-12-09.dump, expected counts basis sidecar`. It tolerated 4 pg_restore errors that mention `ref` (one missing relation `ref.building_version` and three foreign keys on the missing schema `ref`). It compared 10 tables with 0 DIFF lines, and every row printed OK. The final line was `restore-test: PASS dump 2026-12-09.dump, basis sidecar, 10 tables`.
- **Tables compared.** Expected and restored counts were equal in each: `core.hotspot` 413213, `core.hotspot_slice` 1158, `mart.exposure_computed` 390, `mart.exposure_daily` 40774, `mart.exposure_history` 87560, `mart.exposure_history_version` 758, `meta.fetch_log` 1419, `meta.run` 1788, `meta.schema_migrations` 12 and `meta.verify` 0.
- **Cleanup.** The scratch directory was removed and confirmed gone. The scratch database was dropped by the script's exit trap (0 rows in `pg_database` afterwards), and the download was removed with it. A second listing showed 2976 raw and 4 dump objects, equal to the first, so nothing changed in the bucket.

### Deviations and observations

- **Session expiry.** The AWS session on lux had expired when the first sync finished on 2026-12-09, so the bucket count and the remote dump size could not be read then. The story parked until the session was renewed. The 2858 already present on the second run was the evidence meanwhile, and the 2026-12-17 listing closed the gap.
- **Second sync through the unit.** The second run was started through `fire-exposure-offsite.service` rather than the bare command, so it also tested the unit.
- **Local dump.** The local dump of 2026-12-09 could have been rotated by the nightly prune by the time of the restore. It was still there, so the local comparisons were possible. The restored dump is the first copy, because its size and sha256 were recorded at upload.
- **Later weekly run.** The 2026-12-13 run added objects, so the bucket held more than the first run's count. The next weekly run on 2026-12-20 can add more, so a later count can be higher.
- **Otherwise.** There were no deviations, and no manual partition run, no manual site run and no hand upload or invalidation.

### Acceptance criteria

1. The field names `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` are confirmed in the 1Password item `fire-exposure`, vault `luminosity`, names only: Met. Both labels were listed on 2026-12-09 at 04:37:34Z, and no value was printed or saved.
2. One ship after a clean `--dry-run`, inside 04:30Z to 15:00Z, with no run in progress and the stack healthy, and the preflight and post-ship readings recorded: Met. The dry run exited 0, the ship exited 0 at 04:38:08Z with no rollback, and the stack was healthy at the shipped sha by 04:38:42Z.
3. `deploy/backup/install.sh` run from the new release, with the timer listing: Met. It exited 0 and `fire-exposure-offsite.timer` was listed with its next tick at 05:11 UTC on Sunday 2026-12-13.
4. The dry run, the first run counts, a second run that uploads nothing, and the bucket count: Met. The dry run said 2858 would be uploaded and 0 present, the first run uploaded 2858, the second uploaded 0 with 2858 present, and the bucket held 2980 objects on 2026-12-17, which is the 2858 plus the 122 of the weekly run.
5. The restore comparison: Met. The dump fetched from the bucket matched its recorded sha256 and the local copy, and `restore-test.sh` printed PASS for 10 tables with 0 DIFF lines.
6. This section, walkthrough 82, the records test and the gates: Met. The files are `docs/walkthroughs/82-offsite-shipped.md` and `tests/test_offsite_shipped_records.py`. The full pytest run gave 1849 passed, 1 skipped and 3 deselected, ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` and `scripts/scan-identity --history` printed nothing.

## 2026-12-17 Runbook checks exercised

Story st-d91e is story D3 of epic M8. It ran each safe runbook check once on luminosity: the no-run check, the timer listing, `deploy/ship.sh --dry-run` of main and the installed `restore-test.sh` on the newest local dump. Every check was read-only or scratch-only and nothing was shipped. The checks ran inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. Times are UTC by the luminosity clock unless a line says AEDT, the host zone (Australia/Sydney, UTC+11). No tracked code changed in this story.

### Preconditions

- **Clock.** The luminosity clock read 05:45:16Z before the checks and 05:46:01Z after them, so the whole run sat inside 04:30Z to 15:00Z.
- **No run in progress.** A read-only Dagster query at 05:45:22Z counted 0 runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING.
- **Timers.** No fire-exposure timer was due within 30 minutes. The nearest was `fire-exposure-logrotate.timer` at 13:00Z.
- **Services.** The backup, restore-test and offsite services were each inactive.

### ship.sh dry run

- **Sha.** Main was `a2ed9b2cb0e29fe079df0aa00b217adf5c4dc41b`, 40 characters.
- **Run.** `deploy/ship.sh --dry-run a2ed9b2cb0e29fe079df0aa00b217adf5c4dc41b` ended with exit code 0 and printed 9 planned lines.
- **Nothing shipped.** The dry run prints the commands and runs none of them. The deployed release stayed `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`, read after the checks, so main has moved on from the deployed release by commits that were not shipped.
- **Scan.** A scan of the output for secret values found only the variable name `OP_SERVICE_ACCOUNT_TOKEN`, no value.

### Timers

`systemctl --user list-timers --all` on luminosity listed these four fire-exposure timers. The next ticks are as printed (AEDT) and in UTC.

| Timer | Next tick (AEDT, as printed) | UTC |
|---|---|---|
| `fire-exposure-logrotate.timer` | Fri 2026-12-18 00:00:00 | 2026-12-17 13:00Z |
| `fire-exposure-backup.timer` | Fri 2026-12-18 02:30:00 | 2026-12-17 15:30Z |
| `fire-exposure-offsite.timer` | Sun 2026-12-20 16:11:00 | 2026-12-20 05:11Z |
| `fire-exposure-restore-test.timer` | Fri 2027-01-01 00:00:00 | 2026-12-31 13:00Z |

The offsite tick matches the one recorded after the st-191c install. The reading was taken at 05:45Z, which is 16:45 AEDT.

### Restore test

- **Run.** The installed `restore-test.sh` ran with no argument, so it used the newest local dump, `2026-12-17.dump`. It started at 05:45:35Z, ended at 05:45:58Z (about 23 s) and exited 0.
- **Basis.** The first line was `restore-test: dump 2026-12-17.dump, expected counts basis sidecar`.
- **Tolerated errors.** It tolerated 4 pg_restore errors, all of which mention `ref` (one missing relation `ref.building_version` and three foreign keys on the missing schema `ref`).
- **Compared.** It compared 10 tables with 0 DIFF lines, and every row printed OK. Expected and restored counts were equal in each: `core.hotspot` 437968, `core.hotspot_slice` 1182, `mart.exposure_computed` 398, `mart.exposure_daily` 41428, `mart.exposure_history` 88214, `mart.exposure_history_version` 766, `meta.fetch_log` 1539, `meta.run` 1908, `meta.schema_migrations` 12 and `meta.verify` 0.
- **Final line.** `restore-test: PASS dump 2026-12-17.dump, basis sidecar, 10 tables`.
- **Scratch database.** After the run the count of `exposure_restore_test` was 0 rows in pg_database.

### Off-site restore

No new download ran. The evidence for the off-site restore is the section [Off-site sync shipped, first copy confirmed and restored](#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored) of story st-191c, which restored `curated/pgdump/2026-12-09.dump` from the bucket. `docs/runbooks/restore-offsite.md` already links that section under Last exercised and is unchanged.

### Deviations and observations

- **One-shot checks.** Each check ran once and none was repeated. Reviewers read these readings and do not repeat a check.
- **Not done.** There was no ship, no manual partition run, no manual site run, no CloudFront invalidation and no change to the backup bucket.
- **Deployed release.** The deployed release is the one shipped on 2026-12-09, so the dry-run sha is not the running release. A later ship of main would carry the commits since then.
- **Otherwise.** There were no deviations. Every check passed.

### Acceptance criteria

1. This section is the one new section after the previous last section, and it records the clock times, the no-run check, the dry-run sha, exit code 0 and 9 planned lines, the four timer names with next ticks, and the restore-test PASS line with 10 tables and 0 DIFF lines: Met.
2. The Last exercised sections of `docs/runbooks/ship.md` and `docs/runbooks/restore-local.md` carry 2026-12-17 and link this section, and `docs/runbooks/restore-offsite.md` links the st-191c section: Met.
3. `tests/test_runbooks_exercised_records.py` pins the heading once and in order, the facts above and the three Last exercised links: Met.
4. `docs/walkthroughs/68-runbooks-exercised.md` has the four walkthrough H2 headings: Met.
5. `scripts/scan-identity` and `scripts/scan-identity --history` print nothing, and the records test, the runbooks test and the lint gate pass: Met. The full suite ran once in the build runner's final verification and gave 1883 passed, 1 skipped and 3 deselected; ruff check, ruff format --check and mypy were clean.

## 2026-12-17 Main shipped with migrations 7201 and 7301

Story st-2b0c ships main to luminosity. Jarrod approved the ship on 2026-12-17. The deployed release was `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece` (shipped on 2026-12-09), and main has moved on since then. The commits merged since 28d39d3 that matter on luminosity are st-3975 (the `postal_areas.geojson` publish), st-6881 (migration 7201, append-only triggers on `meta.fetch_log` and `meta.verify`), st-d8eb (migration 7301, the first-reported and latest views), st-88bf and st-e9eb (the restore check and the live restore with stable building version ids) and st-9797 (a docstring). st-7a3d changed only a local test script, `scripts/db-up`, which is not part of the release. The ship ran once, inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. There was no manual partition run, no manual site run, no hand upload to the site bucket, no CloudFront invalidation and no change to the backup bucket. Times are UTC by the luminosity clock unless a line says AEDT, the host zone (Australia/Sydney, UTC+11). No tracked code changed in this story.

### Preflight

- **Sha.** The shipped sha is `e128a01f261564246f744187a01ea89b57fe6da0`, main at ship time. `git merge-base --is-ancestor` of that sha and main exited 0.
- **Clock.** The luminosity clock read 08:21:36Z, inside 04:30Z to 15:00Z. The nearest fire-exposure timers were logrotate at 13:00Z (4 h 38 min away) and backup at 15:30Z (7 h away). The offsite timer was next on Sunday 2026-12-20 at 05:11Z and the restore-test timer on 2027-01-01. The next `daily_refresh` tick was at 02:17Z on 2026-12-18, about 18 h away. Every margin was above 90 minutes.
- **Before (08:21:54Z).** `current` pointed at `releases/28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`. The webserver, daemon and code containers ran `fire-exposure:28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece` and were up for 8 days, with code healthy. PostGIS (`postgis/postgis:17-3.5`) was up for 8 days and healthy. `fire-exposure.service` was active with NRestarts 0. `/mnt/data` held 7.3T, with 1.8T free (76% used).
- **Migrations before.** `meta.schema_migrations` had 12 rows: 0001 base, 0801 landing, 1001 hotspot, 1101 run, 1301 abs_reference, 1401 building_version, 1501 building, 1601 exposure_mart, 1701 abs_dwellings, 1801 exposure_history, 3001 verify and 3801 hotspot_brightness. There was no 7201 and no 7301.
- **Dagster.** A read-only GraphQL query from luminosity showed runs by status SUCCESS 526, FAILURE 9 and CANCELED 350, and 0 in QUEUED, NOT_STARTED, MANAGED, STARTING, STARTED or CANCELING. The location `fire_exposure` was LOADED. The schedules `daily_refresh` and `osm_monthly` were RUNNING, and `sp_catchup` and `verify_dea_weekly` were STOPPED. The sensors `run_failure_alert` and `site_after_daily` were RUNNING.
- **Dry run.** `deploy/ship.sh --dry-run e128a01f261564246f744187a01ea89b57fe6da0` ran at 08:21:58Z, ended with exit code 0, printed 9 planned lines and took under 1 s. The checks were repeated at 08:22:01Z, immediately before the ship: 0 runs in progress, the location LOADED and the same run counts.

### Compatibility of the previous release

The planner checked whether the release 28d39d3 still runs against the schema after the two migrations, so that a rollback stays safe.

- **Append-only tables.** The code of 28d39d3 only inserts into `meta.fetch_log` and `meta.verify`. It never updates, deletes or truncates them, so the triggers of migration 7201 do not stop it.
- **Views.** It reads `mart.exposure_current`, `mart.exposure_history` and `mart.exposure_history_version`. It does not use `mart.exposure_first_reported` or `mart.exposure_latest`, which migration 7301 adds, and the views that it does use keep the same columns.
- **Rollback.** A rollback to 28d39d3 would therefore run correctly against the schema after 7201 and 7301. Neither migration is reversed by a rollback, because migrations are forward-only.
- **Runbook stop rule.** `docs/runbooks/rollback.md` says to stop if the database holds a migration that the target release lacks. That rule will trigger for 28d39d3, because 7201 and 7301 are applied and 28d39d3 has no such files. This compatibility check is the evidence to proceed past the rule when a rollback is needed. The migrate function of 28d39d3 only applies versions it finds in its own directory and checks the checksum of those, so it ignores applied versions that it lacks.

### Ship

- **Run.** `deploy/ship.sh e128a01f261564246f744187a01ea89b57fe6da0` was run once. It started at 08:22:05Z and ended at 08:22:20Z (about 15 s, because the image build was largely cached). The exit code was 0.
- **Migrations.** The output of 84 lines printed `applied 7201 meta_append_only` and `applied 7301 first_reported_latest_views`, and ended with `CHECKPOINT`. The migration files are `7201_meta_append_only` and `7301_first_reported_latest_views`.
- **Scan.** A scan of the output for secret, key, password, DSN, webhook and home path values found none. The only pattern hits were image digests and a registry "pull token" label in docker build progress lines.
- **Rollback.** There was no rollback: none was needed and none was run. The ship was not repeated.

### Health after the ship

- **First poll.** The first healthy poll was at 08:23:10Z, about 1 min after the ship ended. Polls at 08:23:30Z, 08:23:50Z and 08:24:10Z were identical in health. `current` pointed at `releases/e128a01f261564246f744187a01ea89b57fe6da0`.
- **Containers.** At 08:23:10Z the webserver (up 30 s), daemon (up 29 s) and code (up 36 s, healthy) ran image `fire-exposure:e128a01f261564246f744187a01ea89b57fe6da0`. PostGIS was up 47 s and healthy.
- **Sha in the container.** `FIRE_EXPOSURE_GIT_SHA` in the code container equaled `e128a01f261564246f744187a01ea89b57fe6da0`, the shipped sha.
- **Service.** `fire-exposure.service` was active with NRestarts 0.
- **Migration record.** At 08:24:36Z `meta.schema_migrations` had 14 rows, the 12 above plus `7201 meta_append_only` and `7301 first_reported_latest_views`. The names match `src/fire_exposure/sql/migrations` at the shipped sha.
- **Recovery.** The PostGIS log grep for `automatic recovery`, `not properly shut down`, `redo starts`, `invalid record` and `database system was interrupted` printed no output.
- **Objects from the migrations.** The triggers `fetch_log_no_change` on `meta.fetch_log` and `verify_no_change` on `meta.verify` each exist once. The views `mart.exposure_first_reported` and `mart.exposure_latest` exist, and each definition matches `filter_profile = 'default'`.
- **Dagster.** At 08:24:36Z the location `fire_exposure` was LOADED and 0 runs were in progress. The run counts were SUCCESS 526, FAILURE 9 and CANCELED 350, as before. The schedules and sensors were unchanged: `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED, `run_failure_alert` and `site_after_daily` RUNNING.

### Deviations and observations

- **Backup scripts installed once.** The ship changed the backup scripts (`restore-test.sh` and `inventory.sql`), so `deploy/backup/install.sh` was run once from the new release, as step 3 of the ship runbook says. The guard at 08:24:40Z was met: the stack was healthy, the backup, restore-test and offsite services were each inactive, the nearest timer was logrotate at 13:00Z (4 h 35 min away) and the time was before 15:00Z. `bash ~/projects/fire-exposure/current/deploy/backup/install.sh` exited 0 and its last line was `install: scripts in <lib dir>, units in <user systemd dir>, timers enabled`.
- **Installed scripts equal the release.** `cmp` of the installed `restore-test.sh` and `inventory.sql` against the copies under `current/deploy/backup/` found both equal. The timers were unchanged: logrotate next 2026-12-18 00:00 AEDT (13:00Z), backup next 2026-12-18 02:30 AEDT (15:30Z), offsite next Sun 2026-12-20 16:11 AEDT (05:11Z) and restore-test next 2027-01-01 00:00 AEDT. `restore-test.sh` was not run in this story.
- **Public site check.** The check of the published `postal_areas.geojson` (st-3975) waits for the first daily run after the ship, because no site run was started by hand. It is a separate story, not part of this one.
- **Otherwise.** Main was at the expected sha and there were no deviations. There was no manual partition run, no manual site run, no hand upload, no CloudFront invalidation and no change to the backup bucket.

### Acceptance criteria

1. One ship after a clean `--dry-run`, inside 04:30Z to 15:00Z, with no run in progress and the readings recorded: Met. The dry run exited 0 at 08:21:58Z, the ship ran once from 08:22:05Z to 08:22:20Z and exited 0, and the clock read 08:21:36Z before it.
2. The migrations 7201 and 7301 appear in the ship output and in the migration record: Met. The output printed `applied 7201 meta_append_only` and `applied 7301 first_reported_latest_views`, and `meta.schema_migrations` went from 12 rows to 14.
3. `current`, the container sha, the four containers, the code location and the schedules and sensors are as expected: Met. `current` points at `releases/e128a01f261564246f744187a01ea89b57fe6da0`, `FIRE_EXPOSURE_GIT_SHA` equals it, the four containers are up with code and PostGIS healthy, the location is LOADED with 0 runs in progress, and the schedules and sensors are as before.
4. This section, walkthrough 84 and the records test: Met. The files are `docs/walkthroughs/84-main-shipped-2026-12-17.md` and `tests/test_main_shipped_records.py`.
5. The gates and the identity scans: Met. The records test, the runbooks tests and the architecture test pass, ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` and `scripts/scan-identity --history` printed nothing. The full pytest run gave 1933 passed, 1 skipped and 3 deselected.

## 2026-12-18 First daily run after the 2026-12-17 ship

Story st-4819 confirms the first daily run after the ship of `e128a01f261564246f744187a01ea89b57fe6da0` (2026-12-17, 08:22:05Z to 08:22:20Z, migrations 7201 and 7301). It closes the open acceptance criterion 4 of st-3975, the check of the published `data/postal_areas.geojson`, which waited for this run because the site is published only by the `site_after_daily` sensor. It also checks, under a real daily run, that the append-only triggers of migration 7201 (`fetch_log_no_change`, `fetch_log_no_truncate`, `verify_no_change` and `verify_no_truncate`, which raise `meta.<table> is append only`) do not stop the pipeline's inserts into `meta.fetch_log`. Every reading was read-only and made once, with no retry. The readings were made at 04:33:53Z by the luminosity clock, inside 04:30Z to 15:00Z, with no Dagster run in progress. There was no manual partition run, no manual site run, no CloudFront invalidation and no change to either bucket. Times are UTC by the luminosity clock. No tracked code changed in this story.

### Clock and preflight

- **Clock.** `date -u` on luminosity read `Fri 18 Dec 04:33:53 UTC 2026`, inside 04:30Z to 15:00Z.
- **Runs in progress.** A Dagster GraphQL runs query at 04:34Z, filtered to the statuses STARTED, QUEUED, STARTING, NOT_STARTED, MANAGED and CANCELING, returned 0 runs.
- **Method.** The Dagster readings used GraphQL on the webserver's own loopback address, from inside the webserver container. The Postgres readings ran `psql` in the PostGIS container with `PGOPTIONS=-cdefault_transaction_read_only=on`. The public site was fetched once with `curl`. No run was started, no AWS command was run and no secret was printed or saved.

### Daily run

The first `daily_refresh` tick after the ship was on 2026-12-18 at about 02:17Z. It created five `daily_assets` runs, one for each partition from 2026-12-13 to 2026-12-17, each tagged with the schedule name `daily_refresh`. All five were SUCCESS.

| Partition | Run id | Status | Start | End | Checks | Passed |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-13 | `eb0c22e3-974b-43fd-a234-13814921d0ba` | SUCCESS | 02:17:07Z | 02:18:48Z | 8 | 8 |
| 2026-12-14 | `a60f3986-2a80-47ef-9984-0b6cbc6644d2` | SUCCESS | 02:17:10Z | 02:18:50Z | 8 | 8 |
| 2026-12-15 | `693fdf59-8db3-4ab7-9696-1813a901fee4` | SUCCESS | 02:18:53Z | 02:20:14Z | 8 | 8 |
| 2026-12-16 | `f555381c-894e-4986-86dd-bf130664df0b` | SUCCESS | 02:18:56Z | 02:20:19Z | 8 | 8 |
| 2026-12-17 | `29467ea2-01e8-4f36-8831-fc35bda3ffdf` | SUCCESS | 02:20:21Z | 02:21:12Z | 8 | 7 |

- **Asset checks.** Each run logged 8 `AssetCheckEvaluationEvent` events, 40 in all. 39 had success true. The one with success false is the advisory check `low_buildings_per_dwelling` of the 2026-12-17 run, severity WARN, with 2 violating rows. It is advisory by design (docs/architecture.md lists it as advisory), so it does not fail the run, and no blocking check failed.
- **Errors.** Each of the five runs had 0 events at level ERROR, and 0 event messages containing the text `append only`.

### Site publish run

- **Run.** The `site_job` run `1368c180-251e-40d0-90de-40c9ab1816d0` was requested by the `site_after_daily` sensor (the run's sensor tag), after the last daily run ended. Its status was SUCCESS, it started at 02:22:31Z and ended at 02:22:41Z, and it published `data/postal_areas.geojson`.
- **Events and checks.** The run logged 18 events: 0 at level ERROR, 0 containing `append only`, and 0 asset check evaluations. The job has no asset checks.
- **Earlier runs.** The same pattern is visible on the two days before: a `site_job` run requested by `site_after_daily` at about 02:25Z on 2026-12-17 and at about 02:23Z on 2026-12-16, both SUCCESS.

### Fetch log and triggers

- **New rows.** 15 rows were added to `meta.fetch_log` after 2026-12-17 08:22:20Z, the end of the ship. The first `fetched_at` was 2026-12-18 02:17:24Z and the last was 02:20:28Z.
- **Datasets.** Each of `firms_modis_nrt`, `firms_viirs_noaa20_nrt` and `firms_viirs_noaa21_nrt` has 5 of the new rows, one for each partition.
- **Run id column.** `meta.fetch_log.run_id` holds the id of the pipeline run in `meta.run`, not the Dagster run id (the comment in migration 1101 says so), so 0 of the 15 rows carry one of the five Dagster run ids above. A join to `meta.run` shows that the 15 rows belong to five `daily` runs, one for each partition from 2026-12-13 to 2026-12-17, each with status `succeeded` and 3 rows (one for each dataset).
- **Only inserts.** `max(id)` and `count(*)` of `meta.fetch_log` were both 1569, so the ids run without a gap and no row has been removed. The rows were inserted only: none was updated, deleted or truncated.
- **Triggers.** `pg_trigger` for `meta.fetch_log` and `meta.verify` lists `fetch_log_no_change`, `fetch_log_no_truncate`, `verify_no_change` and `verify_no_truncate`, and nothing else that is not internal.
- **Append-only errors.** 0 events at level ERROR and 0 messages containing `append only` in the logs of the five daily runs and the site run.

### Public site

- **Fetch.** One `curl` of `data/postal_areas.geojson` on the public CloudFront domain recorded in the README returned HTTP 200 with the content type `application/geo+json`. The domain is account-specific and is not written here.
- **Content.** The file is a FeatureCollection of 385 features. The geometry types are Polygon and MultiPolygon. The union of property keys over all features is `poa_code_2021` only, and every feature has exactly that one property. The 385 `poa_code_2021` values are all distinct, from 0872 to 6770.
- **Match.** `ref.postal_area` has 385 rows (`poa_code_2021` from 0872 to 6770). The 385 features equal the 385 rows, and the sorted sets of codes are identical: match.

### Deviations and observations

- **Fetch log run id.** The planned query that matched `meta.fetch_log.run_id` to the Dagster run ids found 0 rows, because the column holds the `meta.run` id. The match was made through `meta.run` instead, as above. This is a property of the schema and not a fault in the run.
- **Advisory check.** `low_buildings_per_dwelling` reported 2 violating rows on the 2026-12-17 partition. It is a WARN-severity advisory check, the run is SUCCESS and the blocking checks passed. No action was taken.
- **Otherwise.** The runs, the triggers and the public file are as expected. There was no manual partition run, no manual site run, no CloudFront invalidation and no bucket change.

### Acceptance criteria

1. The first `daily_refresh` run after the ship and the site publish run after it are SUCCESS with asset checks recorded, and the run wrote `meta.fetch_log` rows with no append-only trigger error: Met. All five daily runs and the `site_job` run are SUCCESS, the 40 asset checks are recorded (39 passed, 1 advisory WARN), 15 new `meta.fetch_log` rows were inserted, and there are 0 ERROR events and 0 `append only` messages.
2. `data/postal_areas.geojson` is served with HTTP 200 with one feature per `ref.postal_area` row and the property `poa_code_2021` only: Met. HTTP 200, 385 features for 385 rows, the same code sets, and `poa_code_2021` is the only property.
3. This section, walkthrough 85 and the records test exist: Met. The files are `docs/walkthroughs/85-first-run-after-ship.md` and `tests/test_first_run_after_ship_records.py`.
4. `uv run pytest -q`, the lint gate and both scan-identity commands pass: Met. The full pytest run gave 1999 passed, 1 skipped and 3 deselected. ruff check, ruff format --check and mypy are clean, and `scripts/scan-identity` and `scripts/scan-identity --history` printed nothing.
