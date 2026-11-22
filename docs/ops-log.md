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
