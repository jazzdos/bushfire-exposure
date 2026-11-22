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
