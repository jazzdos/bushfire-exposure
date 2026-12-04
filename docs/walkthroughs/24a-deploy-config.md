# 24a Deploy config

## What changed

This story adds the files that run the pipeline on luminosity. Nothing here has run on luminosity yet; S24b does the first deploy and checks the stack at runtime.

- `deploy/compose.yaml` defines the compose project `fire-exposure` with four services:
  - `postgis` uses the same pinned image as `scripts/db-up`, with tuned memory settings and no published port.
  - `code` is the Dagster code server from the S23 image. Dagster runs execute here.
  - `dagster-webserver` is the UI. It is the only service that publishes a port, and only on `${FIRE_EXPOSURE_BIND_ADDR}`.
  - `dagster-daemon` runs schedules and the run queue.
- `deploy/dagster.yaml` is the Dagster instance config. Storage is in Postgres, runs use the default launcher, and a run queue allows two runs at once and one per partition.
- `deploy/workspace.yaml` points the webserver and the daemon at the code server's gRPC port, 4000.
- `deploy/postgis/init.sql` creates the `exposure` and `dagster` databases the first time PostGIS starts on an empty data directory.
- `.env.tpl` lists the five values that come from 1Password, each as an `op://` reference.
- `deploy/systemd/fire-exposure.service` is a systemd user unit. It runs `op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml up` in `~/projects/fire-exposure/current`.
- `deploy/systemd/fire-exposure-alert@.service` is the alert template. It posts to Discord when the main unit fails.
- `deploy/ship.sh <sha>` deploys one commit from main. It copies the commit to a release directory on luminosity, builds `fire-exposure:<sha>` there, runs the migrations, and only then switches the `current` symlink and restarts the unit. `--dry-run` prints the commands and runs none of them.
- `tests/test_deploy_config.py` checks all of the above without starting a container or contacting luminosity.

## Why

**The uid fix.** The image runs as uid 10001, but the bind mounts on luminosity (`/mnt/data/fire-exposure` from step H7, and `~/logs/fire-exposure`) belong to the login user. A process running as uid 10001 gets EACCES on them. The fix is `user: "${FIRE_EXPOSURE_UID}:${FIRE_EXPOSURE_GID}"` on the three Dagster services. The unit and `ship.sh` set those variables from `id -u` and `id -g` on luminosity. Files the pipeline writes then belong to the login user, so host logrotate (S26), backups and manual inspection work without sudo. Two alternatives were rejected:
- Chowning the host directories to 10001 would leave them owned by a uid with no host account, so the login user would need sudo to read logs.
- Rebuilding the image with the host uid would tie the image to one machine, and `deploy/Dockerfile` belongs to S23.

PostGIS keeps its image default: its entrypoint chowns its own data directory to the postgres user.

**DAGSTER_HOME.** Dagster writes to DAGSTER_HOME even with telemetry off: the webserver and the daemon create a `logs` directory and a telemetry queue there. That path, `/opt/dagster/dagster_home`, is a tmpfs with mode 1777, so whatever uid the container runs as can write to it. `dagster.yaml` is bind-mounted read-only inside it. HOME points at the same tmpfs, because the `user:` override has no home directory in the image. Nothing in DAGSTER_HOME needs to survive a restart. Compute logs and local artifacts go to `/mnt/data/fire-exposure/dagster` on the host, where they persist.

**The database password.** Compose passes `POSTGRES_PASSWORD` to the Dagster containers as `PGPASSWORD`. Two things read it:
- `dagster.yaml` reads it with `password: {env: PGPASSWORD}`.
- The code server's DSN, `postgresql://postgres@postgis:5432/exposure`, has no password, so libpq reads `PGPASSWORD` from the environment.

The password never appears in a URL, so any character is safe.

**Required variables.** Compose interpolates the whole file. The `x-required` block uses `${VAR:?message}` for the release, uid, gid and bind address, so every compose call fails if one of them is missing or empty. Without the guard, an empty bind address would publish port 3000 on every interface. Secrets are not guarded, because `docker compose config` prints guarded values.

**No Docker socket.** The default run launcher starts each run in the code server container. The Docker run launcher would need `/var/run/docker.sock` mounted into a container, which is root on the host. The run queue allows two runs at once and, through the `dagster/partition` tag limit with `applyLimitPerUniqueValue`, never two runs of the same partition.

**Secrets.** `op run` resolves the `op://` references when the stack starts, so no secret is ever on disk in the release directory. The 1Password service account token reaches the unit through `LoadCredential=`, from `~/.config/credstore/op-service-account-token`. This is the pattern accu-tracker uses. The unit sets PATH to include `~/.local/bin`, where `op` is installed. The alert unit fetches the Discord webhook the same way and gives it to curl on stdin (`-K -`), so the URL never appears in a process list.

**Ship order.** `ship.sh` migrates before it switches `current` and restarts. If the build or the migration fails, the symlink still points at the old release. The restarted daemon never runs new code against an old schema. Every compose call names `-p fire-exposure`, so the project name is stable whatever the directory is called. No call passes `--remove-orphans`, which could remove containers that a later compose file no longer lists.

## How to check

Run the tests:

```
uv run pytest -q tests/test_deploy_config.py
```

Expected: every test passes. The two compose config tests skip only when no docker compose can be reached.

Validate the compose file against a dummy env file. On lux, which has no compose plugin, prefix the command with `colima ssh --`. The env file must be under the home directory so the Colima VM can see it.

```
cat > ~/.fire-exposure-dummy.env <<'EOF'
FIRE_EXPOSURE_RELEASE=0123456789abcdef0123456789abcdef01234567
FIRE_EXPOSURE_UID=1000
FIRE_EXPOSURE_GID=1000
FIRE_EXPOSURE_BIND_ADDR=127.0.0.1
POSTGRES_PASSWORD=not-a-real-password
FIRMS_MAP_KEY=not-a-real-map-key
DISCORD_WEBHOOK_URL=https://discord.invalid/x
KUMA_PUSH_URL=https://kuma.invalid/x
EOF
colima ssh -- docker compose -f deploy/compose.yaml --env-file ~/.fire-exposure-dummy.env config -q; echo $?
```

Expected: `0`. Set `FIRE_EXPOSURE_BIND_ADDR=` (empty) in the file and run it again. Expected: a nonzero exit and a message naming `FIRE_EXPOSURE_BIND_ADDR`. Remove the file afterwards.

Print the deploy plan without running it:

```
deploy/ship.sh --dry-run 0123456789abcdef0123456789abcdef01234567
```

Expected: seven lines in this order: prepare directories, `git archive`, `docker build`, the migrate `run --rm`, the symlink switch, the unit install, and `systemctl --user restart fire-exposure.service`.

Check the unit files with the systemd 255 in the Colima VM, the same version as luminosity:

```
colima ssh -- systemd-analyze --user verify deploy/systemd/fire-exposure.service
```

Expected: no output.

Check that no tracked file leaks identity:

```
scripts/scan-identity
```

Expected: no output apart from the known hit in the st-445e story file.

## Likely questions

**What does step H2 need to create?** One item, `fire-exposure`, in the `luminosity` vault, with five fields named exactly like the variables: `FIRMS_MAP_KEY`, `POSTGRES_PASSWORD`, `DISCORD_WEBHOOK_URL`, `KUMA_PUSH_URL` and `FIRE_EXPOSURE_BIND_ADDR`. The bind address is in 1Password because it is luminosity's tailnet address (set at H2 on 2026-11-22; the first version of this story wrote LAN, and st-592f changed it to tailnet), which must not appear in a tracked file.

**What happens when a migration fails?** `ship.sh` stops. The symlink and the running stack stay on the old release. Migrations are forward-only, so rolling back code to an older sha does not undo a schema change.

**Does the alert fire on every crash, or only when restarts give up?** On every failure. systemd 255 uses `RestartMode=normal` by default, so the unit passes through the failed state, triggers `OnFailure=`, and then restarts after 30 seconds. A deliberate stop is not a failure. Stopping the unit sends SIGTERM, `compose up` stops the containers and exits 130 or 143, and `SuccessExitStatus=130 143` makes systemd count those as success. So `ship.sh` restarts, `systemctl --user stop` and a shutdown do not alert. S24b checks this by running `systemctl --user restart` on luminosity and confirming with `journalctl --user -u 'fire-exposure-alert@*'` that no alert instance started.

**Why does the unit run `compose up` in the foreground instead of `up -d`?** systemd then supervises compose itself. If compose exits, systemd sees it and restarts the unit. Stopping the unit sends SIGTERM to compose, which stops the containers. The containers also have `restart: unless-stopped` for crashes inside a running stack.

**Will the stack start at boot?** User units start at boot only when lingering is enabled for the login user. S24b checks this on luminosity. A user unit cannot order itself after the system `network-online.target`. The bind address is the tailnet address, so if tailscaled is late at boot the first `up` fails to bind and `Restart=on-failure` retries every 30 seconds until tailscaled is up. While Tailscale is down, `luminosity.local` cannot reach the UI.

**Why is DAGSTER_HOME not on the data disk?** It holds only the instance config, which is mounted read-only, and Dagster's scratch telemetry files. Persistent Dagster data is either in the `dagster` database or in `/mnt/data/fire-exposure/dagster`.

**How do I look at a failure alert's own log?** `journalctl --user -u 'fire-exposure-alert@*'` on luminosity.
