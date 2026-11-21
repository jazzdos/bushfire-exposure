---
id: st-20e4
title: "Write the compose stack, Dagster config, unit and ship script"
type: chore
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-591e, st-445e]
touches: [deploy/compose.yaml, deploy/dagster.yaml, deploy/workspace.yaml, deploy/postgis/**, deploy/systemd/fire-exposure.service, deploy/systemd/fire-exposure-alert@.service, deploy/ship.sh, .env.tpl, tests/test_deploy_config.py, docs/walkthroughs/24a-deploy-config.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 4 (Runtime on luminosity). Everything here is written and tested on lux; S24b ships it. Deployment rules are in epic E4.

- `deploy/compose.yaml`:
  - Top-level `name: fire-exposure`. Without it Compose names the project after the folder, and env-health's file also sits in a folder called `deploy` with no `name:`, so the two stacks would share a project and a network.
  - `postgis`: the image reference from `scripts/db-up` (S01); databases `exposure` and `dagster` from `deploy/postgis/init.sql`; volume `/mnt/data/fire-exposure/pg`; `command` sets `shared_buffers=512MB`, `work_mem=32MB` and `maintenance_work_mem=256MB`. No published port.
  - `dagster-webserver`, `dagster-daemon` and `code` use `image: fire-exposure:${FIRE_EXPOSURE_RELEASE}` (the 40-character commit SHA, set by ship.sh). A locally built image has no registry digest, so the tag is the pin. `code` mounts `/mnt/data/fire-exposure` and `${HOME}/logs/fire-exposure` at `/logs`, with `FIRE_EXPOSURE_LOG_ROOT=/logs` so host logrotate (S26) sees the files.
  - Every service sets `mem_limit` and `cpus`. Initial values: postgis 2g and 1.0, code 4g and 1.5, webserver and daemon 512m and 0.5 each, about 7 GiB in all against roughly 10 GiB available on luminosity. S25 records peak `docker stats` and adjusts.
  - Only `dagster-webserver` publishes a port: `${FIRE_EXPOSURE_BIND_ADDR}:3000:3000`, where the value is luminosity's LAN address from 1Password. A tailnet bind fails when tailscaled is not up at boot, so v1 binds the LAN address only; tailnet access is a later change.
  - No service mounts `/var/run/docker.sock`.
- `deploy/dagster.yaml`: Postgres run, event and schedule storage with credentials from env; the default run launcher (runs execute in the `code` container; never `DockerRunLauncher`, which needs the Docker socket); `QueuedRunCoordinator` with `max_concurrent_runs: 2` and `tag_concurrency_limits` of 1 on `dagster/partition` with `applyLimitPerUniqueValue: true`. Dagster sets that tag on every partitioned run, including UI launches and backfills, which a custom tag would miss. `deploy/workspace.yaml` points at the `code` gRPC server on port 4000.
- `.env.tpl`: `op://luminosity/...` references for FIRMS_MAP_KEY, POSTGRES_PASSWORD, DISCORD_WEBHOOK_URL, KUMA_PUSH_URL and FIRE_EXPOSURE_BIND_ADDR.
- `deploy/systemd/fire-exposure.service` (user unit): `LoadCredential=` for the service account token, `ExecStart=op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml up`, `Restart=on-failure` with `RestartSec=30`, `OnFailure=fire-exposure-alert@%n.service` posting to Discord (pattern: `~/Documents/accu-tracker/system/`). A user unit cannot order itself after the system `network-online.target`, so the restart covers a boot where the LAN address is not up yet.
- `deploy/ship.sh <sha>`: `git archive` of the commit to `~/projects/fire-exposure/releases/<sha>` on luminosity (host convention: repos under `~/projects/`); build `fire-exposure:<sha>` there with build args `FIRE_EXPOSURE_GIT_SHA=<sha>` and `FIRE_EXPOSURE_UV_LOCK_SHA256` (S23 turns them into env vars for S11's run record); run `docker compose -p fire-exposure run --rm code fire-exposure migrate`; only then move the `current` symlink and `systemctl --user restart fire-exposure`, so the daemon never launches runs against an old schema. `--dry-run` prints the commands without running them. Every `docker compose` call passes `-p fire-exposure`; `--remove-orphans` is never used.

## Acceptance Criteria

- [ ] `docker compose -f deploy/compose.yaml config -q` exits 0 with a dummy env file.
- [ ] `tests/test_deploy_config.py` asserts the compose file's top-level `name` is `fire-exposure`.
- [ ] It asserts every third-party `image:` contains `@sha256:` and every other `image:` is exactly `fire-exposure:${FIRE_EXPOSURE_RELEASE}`.
- [ ] It asserts every service sets `mem_limit` and `cpus`, no volume mentions `docker.sock`, only `dagster-webserver` has `ports`, and that port's host part is `${FIRE_EXPOSURE_BIND_ADDR}`.
- [ ] It asserts `deploy/dagster.yaml` has no `DockerRunLauncher`, sets `max_concurrent_runs: 2`, and limits `dagster/partition` to 1 with `applyLimitPerUniqueValue: true`.
- [ ] It asserts every value in `.env.tpl` starts with `op://`.
- [ ] It asserts every `docker compose` call in `deploy/` passes `-p fire-exposure` and none passes `--remove-orphans`.
- [ ] `deploy/ship.sh --dry-run 0123456789abcdef0123456789abcdef01234567` prints the migrate command before the restart command (test).
- [ ] It asserts the unit file sets `Restart=on-failure`, `LoadCredential=` and `OnFailure=`.
- [ ] `docs/walkthroughs/24a-deploy-config.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

- 2026-11-21T11:48:19.544Z: From st-445e (S23): the code image runs as a non-root user, uid 10001 (gid 10001), and the webserver and daemon share that image. Bind mounts owned by the host user (/mnt/data/fire-exposure, ${HOME}/logs/fire-exposure, from H7) are then not writable from the container (EACCES), and DAGSTER_HOME must be writable too. Pick one: chown the data and log directories to 10001 on luminosity, set compose 'user:' to the host uid and gid, or make the uid a build arg. Assert the choice in the deploy config test or the first-deploy checks.

## Questions
