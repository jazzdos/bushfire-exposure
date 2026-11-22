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

Story st-83f8 shipped the release, loaded the ABS reference data and the OSM buildings on luminosity, and ran the 5-date Dagster backfill. All five backfill runs failed at the first step, so `mart.exposure_daily` is empty and the schedule was not switched on. Each criterion that was not met is stated below with its reason.

- **Release.** `deploy/ship.sh d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050` (main at the time) ran from 06:20:30Z to 06:20:57Z and exited 0. `--dry-run` printed the 7 steps and exited 0. Migrations pending: none ("no migrations to apply", 12 rows in `meta.schema_migrations`, equal to the 12 migration files). All 4 fire-exposure containers were up afterwards (postgis and code healthy), `current` pointed at the shipped sha, `FIRE_EXPOSURE_GIT_SHA` in the code container matched, and `systemctl --user is-active fire-exposure` printed `active`. The host ran 29 containers before and 29 after, so other stacks were untouched.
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
- **Dagster backfill (failed).** The 5 dates were 2026-11-17 to 2026-11-21. Before the backfill `daily_refresh`, `osm_monthly`, `sp_catchup` and `verify_dea_weekly` were STOPPED and `run_failure_alert` was STOPPED. Backfill id `vxlphykv` (`daily_assets`, started 07:20:21Z, bulk action COMPLETED, meaning all 5 runs were launched). All 5 runs ended FAILURE at the step `firms_raw`; `hotspots` and `exposure_daily` never started.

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
  - `daily_refresh` (cron `17 2 * * *`) and `run_failure_alert` were not switched on and remain STOPPED. There is no next tick. No alert was raised.
- **Resources.**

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
  SELECT count(*) FROM mart.exposure_daily;                     -- 0
  ```

- **Acceptance criteria not met.** The mart rows for 5 dates, the `fire-exposure check` exits and the running `daily_refresh` schedule are not done. The cause is the FIRMS truncation check described above, which fails all 5 runs at `firms_raw`; the data and the dates were not changed and the check was not weakened. Follow-up: st-8907 fixes the FIRMS check; this story then reruns the backfill, the checks and the schedule start. The criteria for the ABS counts, the postal area and building counts with the NULL share, the SOURCES.md rows and the walkthrough are met.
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
