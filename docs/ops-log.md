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
