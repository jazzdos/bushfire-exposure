---
id: st-20e4
title: "Write the compose stack, Dagster config, unit and ship script"
type: chore
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-591e, st-445e]
touches: [.env.tpl, deploy/compose.yaml, deploy/dagster.yaml, deploy/postgis/init.sql, deploy/ship.sh, deploy/systemd/fire-exposure-alert@.service, deploy/systemd/fire-exposure.service, deploy/workspace.yaml, docs/walkthroughs/24a-deploy-config.md, tests/test_deploy_config.py]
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

# st-20e4 (S24a) plan: compose stack, Dagster config, systemd units and ship script

All work happens in the story worktree `.worktrees/st-20e4`, on branch `story/st-20e4`. Build agents leave their changes uncommitted.

During planning, every file below was drafted and validated:
- The draft test suite passes against the drafts (60 tests).
- AC1 exits 0 when run through `colima ssh -- docker compose`.
- `systemd-analyze --user verify` passes on systemd 255 in the Colima VM.
- shellcheck and ruff are clean.
- The identity-scan regexes find nothing.

Byte-exact reference copies are in the planner scratch directory `~/Library/Caches/st20e4-plan.DrfQ/`:
- `batch1/` holds the first-half files.
- `full/` holds every file.

The scratch directory is ephemeral. The batch prompts also carry the full content.

## Decisions

1. **uid fix.** `code`, `dagster-webserver` and `dagster-daemon` run as `user: "${FIRE_EXPOSURE_UID}:${FIRE_EXPOSURE_GID}"`. Both values come from the luminosity login user:
   - The systemd unit sets them in its `sh -c` from `id -u` and `id -g`.
   - ship.sh sets them the same way on the remote side.

   Rejected alternatives:
   - Chowning host dirs to 10001 would leave them owned by a uid with no host account, which breaks host logrotate (S26) and manual access.
   - Rebuilding the image with the host uid would tie the image to one host, and the Dockerfile belongs to S23.

   postgis keeps its image default user. The test asserts the `user:` string on all three Dagster services, and that `user` is absent on postgis.
2. **DAGSTER_HOME.** `/opt/dagster/dagster_home` is a tmpfs with mode 01777 and size 64 MiB, with `./dagster.yaml` bind-mounted read-only inside it. HOME is set to the same path. The path deliberately avoids a directory named home followed by a slash, because scan-identity flags that substring. Compute logs and artifact storage persist under `/mnt/data/fire-exposure/dagster`. The webserver and daemon mount that path at the same location; code mounts the whole data root.
3. **Password.** postgis gets `POSTGRES_PASSWORD`, and the Dagster services get `PGPASSWORD: ${POSTGRES_PASSWORD}`. dagster.yaml uses `password: {env: PGPASSWORD}`. The code DSN is `postgresql://postgres@postgis:5432/exposure`, with no password; libpq reads PGPASSWORD.
4. **Required-variable guard.** An `x-required` block guards FIRE_EXPOSURE_RELEASE, FIRE_EXPOSURE_UID, FIRE_EXPOSURE_GID and FIRE_EXPOSURE_BIND_ADDR with `${VAR:?msg}`. Without it, an empty bind address would publish port 3000 on all interfaces. Secrets are never guarded, because `config` would print them.
5. **Dagster instance.** The default run launcher is used, and the word DockerRunLauncher appears nowhere in the file. Storage is Postgres via `storage.postgres.postgres_db`, against db `dagster` on host `postgis`. QueuedRunCoordinator runs with max_concurrent_runs 2 and a `dagster/partition` tag limit of 1 with `applyLimitPerUniqueValue: true`. Telemetry and nux are off.
6. **workspace.yaml.** It points at `grpc_server` host `code`, port 4000, location `fire_exposure`.
7. **.env.tpl.** Five keys, each `op://luminosity/fire-exposure/<KEY>`. H2 creates one item, `fire-exposure`, with fields named like the variables.
8. **Systemd units.** Both carry the provenance comment `# Adapted from accu-tracker/system/accu-tracker.service at 83ebcc8`.
   - `fire-exposure.service`:
     - `Type=exec`, `WorkingDirectory=%h/projects/fire-exposure/current`, and PATH including `%h/.local/bin` (where op lives).
     - `LoadCredential=op-service-account-token:%h/.config/credstore/op-service-account-token`.
     - ExecStart is an `sh -ec` that exports the token, the release (basename of `pwd -P`), and the uid and gid, then `exec op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml up`.
     - `Restart=on-failure`, `RestartSec=30`, `TimeoutStopSec=120`, `OnFailure=fire-exposure-alert@%n.service`, and `WantedBy=default.target`.
   - `fire-exposure-alert@.service`:
     - Oneshot, with the same credential, PATH and working directory.
     - It reads DISCORD_WEBHOOK_URL with `op run --no-masking ... printenv`, then feeds it to `curl -K -` on stdin, so the URL never appears in argv.
     - It posts with `--form-string`.
9. **ship.sh** (bash, executable): `[--dry-run] <40 lowercase hex sha>`. Bad arguments exit 2. In real mode it first checks that the commit exists and is on main. The host is reached only by the alias `luminosity`, and remote paths use single-quoted `$HOME`. The order is:
   1. Check the data root and mkdir the dagster, logs and release dirs.
   2. `git archive | ssh tar -x`.
   3. Remote `docker build -t fire-exposure:<sha>` with build args FIRE_EXPOSURE_GIT_SHA and FIRE_EXPOSURE_UV_LOCK_SHA256, the latter taken from sha256sum of uv.lock.
   4. `op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml run --rm -T code fire-exposure migrate`, with the release, uid and gid exported.
   5. Atomic symlink switch: `ln -sfn` then `mv -T`.
   6. Install both units and `daemon-reload`.
   7. `systemctl --user restart fire-exposure.service`.

   `--dry-run` prints the seven commands and runs none. Every compose literal is followed by ` -p fire-exposure `. The script never uses `--remove-orphans`.

## Steps

Batch 1 (task t1): the compose stack and instance config.
1. `tests/test_deploy_config.py`, part 1: compose, dagster, .env.tpl and compose-config tests. It is written first and fails because the files are missing.
2. `deploy/compose.yaml`
3. `deploy/dagster.yaml`
4. `deploy/workspace.yaml`
5. `deploy/postgis/init.sql`: `CREATE DATABASE exposure;` and `CREATE DATABASE dagster;`, run once from `/docker-entrypoint-initdb.d/20-fire-exposure.sql`.
6. `.env.tpl`
7. Run the deploy tests (41 pass), AC1 by hand, ruff, format and mypy, and scan-identity.

Batch 2 (task t2): the units, ship.sh, the walkthrough and the final gates. It runs after batch 1 because both batches write the one test file.
8. Extend `tests/test_deploy_config.py` with the call-site, unit, ship.sh and walkthrough tests, and add `import stat` and four path constants. Run them; they fail first.
9. `deploy/systemd/fire-exposure.service`
10. `deploy/systemd/fire-exposure-alert@.service`
11. `deploy/ship.sh`, then `chmod +x`.
12. `docs/walkthroughs/24a-deploy-config.md`: title `# 24a Deploy config`, the four H2s, no em dashes. It explains the uid fix and the rejected alternatives, the tmpfs DAGSTER_HOME, PGPASSWORD, the guard, the absence of docker.sock, op and LoadCredential, ship order, the H2 item layout and linger.
13. Run the full gates:
    - `scripts/db-up`, which is idempotent; the test DB is already running.
    - `uv run pytest -q`.
    - `uv run ruff check && uv run ruff format --check && uv run mypy`.
    - AC1 via `colima ssh -- docker compose -f deploy/compose.yaml --env-file ~/<dummy> config -q`, which must exit 0.
    - `deploy/ship.sh --dry-run 0123456789abcdef0123456789abcdef01234567`.
    - `colima ssh -- systemd-analyze --user verify` on both units.
    - `scripts/scan-identity`. The only accepted output is the known stories/st-445e hit at line 54.

## Tests (tests/test_deploy_config.py) and what each proves

Compose:
- `name == fire-exposure` (AC).
- Exactly four services.
- Every image is either digest-pinned or exactly `fire-exposure:${FIRE_EXPOSURE_RELEASE}`, and postgis equals the db-up IMAGE (AC).
- Each Dagster service uses the release image.
- `mem_limit` and `cpus` match the spec per service (AC).
- No volume or text mentions docker.sock (AC).
- Only dagster-webserver has ports, exactly `${FIRE_EXPOSURE_BIND_ADDR}:3000:3000`, with that host part (AC).
- Each non-secret variable has a `:?` guard, and no secret is guarded.
- postgis has the three tuning flags, the pg data volume and the init script mount, with no ports and no user.
- init.sql creates both databases.

uid and DAGSTER_HOME fix (the implementation note):
- Each Dagster service has `user: "${FIRE_EXPOSURE_UID}:${FIRE_EXPOSURE_GID}"`.
- Each has the tmpfs at DAGSTER_HOME with mode 0o1777, HOME set, and dagster.yaml mounted read-only inside it.

Environment and mounts:
- PGPASSWORD on each Dagster service, and only POSTGRES_PASSWORD on postgis.
- code mounts the data root and `${HOME}/logs/fire-exposure:/logs`, with FIRE_EXPOSURE_LOG_ROOT=/logs, the data root, the passwordless DSN and the three secrets passed through.
- The webserver and daemon load `/opt/dagster/workspace.yaml`, mount the persistent dagster dir and wait for a healthy code service.

Dagster:
- The raw text has no DockerRunLauncher, and the class is DefaultRunLauncher (AC).
- Queue: max_concurrent_runs 2 and the exact tag_concurrency_limits list (AC).
- The storage password is `{env: PGPASSWORD}`.
- `InstanceRef.from_dir` loads the file with Dagster 1.13.31: DefaultRunLauncher, QueuedRunCoordinator with max 2, the dagster_postgres storage module, and telemetry off. It instantiates nothing that connects or makes directories.
- `ensure_workspace_config` accepts workspace.yaml.

.env.tpl:
- Every non-comment value starts with `op://` (AC).
- Exactly the five keys, each mapping to `op://luminosity/fire-exposure/<KEY>`.

Compose config (AC1):
- The test runs `docker compose`, or falls back to `colima ssh -- docker compose`, with `-f deploy/compose.yaml --env-file <dummy> config -q` and a scrubbed environment. A runner of neither kind gives a skip with a reason.
- It exits 0 with dummy values (127.0.0.1 and fake secrets).
- It exits nonzero and names FIRE_EXPOSURE_BIND_ADDR when the bind address is empty.

Call sites:
- Every literal `docker compose` in any file under deploy/ is immediately followed by ` -p fire-exposure `, with at least two calls and no `docker-compose` (AC).
- No `--remove-orphans` anywhere in deploy/ (AC).

Units (parsed with joined backslash continuations):
- `Restart=on-failure` and `RestartSec=30` (AC).
- `LoadCredential=` names the op token credstore file (AC).
- `OnFailure=fire-exposure-alert@%n.service` (AC).
- ExecStart contains `op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml up` and sets the release, uid and gid. The working directory is `current`, and PATH has `%h/.local/bin`.
- The alert unit is oneshot, has no OnFailure (no alert loop), has the same credential, and uses `printenv DISCORD_WEBHOOK_URL` and curl.

ship.sh. The tests run it only with `--dry-run`. PATH holds stub ssh, git, docker, op, systemctl, scp and rsync, each of which logs its call and exits 1.
- The script is executable.
- Dry-run exits 0, prints commands and calls no stub.
- Order: git archive < docker build < migrate (`run --rm ... code fire-exposure migrate`) < symlink switch < restart (AC: migrate before restart).
- It has the release dir, the `-t fire-exposure:<sha>` tag and both build args.
- `ssh` targets only `luminosity`.
- Every printed compose line has `-p fire-exposure`, the release, the uid and the gid.
- Missing, short, uppercase, duplicate or unknown-option arguments exit 2 and call nothing.

Walkthrough:
- It starts with `# 24a Deploy config`, has no em dash, and has the four H2s in order (AC).

## Constraints carried into every prompt

- Touch only the story's files.
- Never edit deploy/Dockerfile, pyproject.toml, uv.lock, stories/ or .agents/.
- Never ssh to luminosity, and never run ship.sh without `--dry-run`.
- The only docker command is `compose config -q` against a dummy env file; never start a container. The exception is the idempotent `scripts/db-up` for the test gate.
- No absolute home paths, LAN or tailnet IPs, emails or ssh usernames in tracked files. Never write an instantiated alert unit name, because the scan's email regex matches it.
- The FIRMS MAP_KEY appears nowhere.
- No codex. Leave changes uncommitted.

## Left for S24b (runtime, not testable here)

- The nested file bind mount inside the tmpfs on the real host.
- Whether `compose run` leaves a running postgis untouched.
- op signal forwarding to compose on stop.
- Linger for the login user.
- That `dagster api grpc-health-check` reports healthy.
- First-boot init.sql.
- H2 1Password fields and H7 data-dir ownership.
## Orchestrator amendments

- fire-exposure.service drops the `After=network-online.target` and `Wants=network-online.target` lines. A user unit cannot order itself after the system target, as the story says; `Restart=on-failure` covers a boot where the LAN address is not up yet. The walkthrough's boot answer says so.
- The walkthrough's answer on step H2 calls the bind address luminosity's LAN address, which is what the story binds in v1, not the tailnet address.
- The planner returned batches t1 and t2 as two serial batches, and they run that way.

## Implementation Notes

- 2026-11-21T11:48:19.544Z: From st-445e (S23): the code image runs as a non-root user, uid 10001 (gid 10001), and the webserver and daemon share that image. Bind mounts owned by the host user (/mnt/data/fire-exposure, ${HOME}/logs/fire-exposure, from H7) are then not writable from the container (EACCES), and DAGSTER_HOME must be writable too. Pick one: chown the data and log directories to 10001 on luminosity, set compose 'user:' to the host uid and gid, or make the uid a build arg. Assert the choice in the deploy config test or the first-deploy checks.
- 2026-11-21T14:13:48.406Z: Build-flow ran two serial batches, and both reviewed clean. Final verification: 773 passed and 3 deselected; ruff, ruff format and mypy are clean. The deploy tests give 60 passed with no skips. AC1 (compose config -q against a dummy env file, through colima ssh) exits 0, and it exits nonzero with an empty FIRE_EXPOSURE_BIND_ADDR. shellcheck is clean, and systemd-analyze --user verify is clean on both units in the Colima VM. The ship.sh dry run prints seven steps in order, with migrate before the symlink switch. The main unit has no network-online.target ordering; Restart=on-failure covers a late LAN address. Left for S24b: the first deploy, linger, the code gRPC health check at runtime, first-boot init.sql, and the H2 and H7 setup.

## Questions
