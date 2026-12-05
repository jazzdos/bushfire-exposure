# 58 PostGIS data path from host config

## What changed

- `deploy/compose.yaml`: the PostGIS data directory is no longer the fixed path `/mnt/data/fire-exposure/pg`. `x-required` has a new guard, `FIRE_EXPOSURE_PG_DATA`, with no default and the message `FIRE_EXPOSURE_PG_DATA must name the PostGIS data directory; set it in ~/.config/fire-exposure/host.env`. The mount is now long syntax: `type: bind`, `source: ${FIRE_EXPOSURE_PG_DATA}`, `target: /var/lib/postgresql/data`, `bind: create_host_path: false`.
- `deploy/systemd/fire-exposure.service`: adds `EnvironmentFile=%h/.config/fire-exposure/host.env`. There is no leading `-`, so systemd does not start the unit when the file is missing. `ExecStart` is unchanged.
- `deploy/ship.sh`: a new step 1 runs on luminosity before the archive, build, migrate, switch, unit install, CHECKPOINT and restart. It checks that the file exists, sources it with `unset FIRE_EXPOSURE_PG_DATA && set -a && . "$HOME/.config/fire-exposure/host.env" && set +a`, then checks that the value is non-empty and names an existing directory. Each failure prints a `ship.sh:` line and exits 1. Both remote compose calls (migrate and CHECKPOINT) load the file the same way before `op run`. The header lists 9 steps. `op run` and `.env.tpl` are unchanged, and the host env file holds no secret.
- `tests/test_deploy_config.py`: tests for the guard and the long-syntax mount, for the unit line, and for ship.sh (a fake remote in `tmp_path` covers a missing file, an unset value, an empty value, a file that only sets another variable, a missing directory, a regular file and the present case). It also has the heading and content tests for this walkthrough and a test that the design doc names the host config. `_compose_config` passes a dummy `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure-dummy/pg`.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`, section 4, `postgis` bullet: the sentence "Volume at `/mnt/data/fire-exposure/pg`." is replaced by one that names `FIRE_EXPOSURE_PG_DATA`, the host env file and the old fixed path.
- `docs/walkthroughs/58-postgis-data-path-config.md`: this file.

The host env file is `~/.config/fire-exposure/host.env` on luminosity. Format: `KEY=value` lines, no quotes, spaces or `$` in values, and `#` comment lines allowed. One line is needed:

```
FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg
```

Nothing was run on luminosity and the file was not created there or on any other machine.

## Why

- st-2bfd (walkthrough 55) moves the PostGIS data directory on luminosity from the USB disk to the root SSD. It needs the path in untracked host config, and ship.sh ships only commits on main, so this tracked change merges first.
- **No default.** A default equal to the old path would let PostGIS start on the stale rollback copy, without any error, if the host file went missing after the move. Every write since the move would be lost from view. A required value fails loudly instead.
- **`create_host_path: false`.** The short syntax creates a missing directory, and PostGIS would then initialise an empty cluster there. On 2026-12-05 the planner checked with Colima on lux (Docker Compose v5.1.4) that a short-syntax bind to a missing directory is created silently, while the long form with `create_host_path: false` is refused with `invalid mount config for type "bind": bind source path does not exist`. The same refusal is reproduced under How to check.
- **One file, read two ways.** systemd reads it through `EnvironmentFile=` in the unit, and ship.sh sources it in the remote shell. The format is restricted to plain `KEY=value` lines so both readers treat it alike.
- **ship.sh sources the file instead of passing compose `--env-file`.** Its check needs the value in the shell for `test -d`, and compose then sees the value through the environment, as it does under the unit. `unset` runs first so only the file can supply the value.
- **Not the 1Password item.** The path is host layout, not a secret, and the ship check can read a plain file without `op`.
- **Other callers do not need the value:**
  - `scripts/make_golden_fixture.py` runs on lux and uses `docker -H ssh://luminosity exec -i fire-exposure-postgis-1 psql`: a plain docker exec by container name, with no compose file.
  - `deploy/backup/lib.sh`, used by `backup.sh`, `restore-test.sh` and their units, finds the container by compose labels with `docker ps` and then uses `docker exec`. No compose file.
  - `fire-exposure-alert@.service` and `deploy/backup/discord-post.sh` run `op run` with `printenv` only.
  - The logrotate units and `deploy/backup/install.sh` do not call docker.
  - `scripts/db-up` starts its own local test container with `docker run`.
  - `.github/workflows/test.yml` makes no compose call.

## How to check

```
uv run pytest -q tests/test_deploy_config.py
```

Expected: all tests pass. The compose config tests skip only when `docker compose` is missing.

```
grep -n 'fire-exposure/pg' deploy/compose.yaml
```

Expected: no output.

```
deploy/ship.sh --dry-run "$(git rev-parse main)" | head -n 1
```

Expected: the host env check on luminosity, printed before any other step.

Compose checks on lux (Colima running). First write a dummy env file without the new variable:

```
printf '%s\n' FIRE_EXPOSURE_RELEASE=0123456789abcdef0123456789abcdef01234567 FIRE_EXPOSURE_UID=1000 FIRE_EXPOSURE_GID=1000 FIRE_EXPOSURE_BIND_ADDR=127.0.0.1 > ~/.fire-exposure-dummy.env
colima ssh -- docker compose -f deploy/compose.yaml --env-file ~/.fire-exposure-dummy.env config -q; echo rc=$?
```

Observed, after the unset-secret warnings: `error while interpolating x-required.pg-data: required variable FIRE_EXPOSURE_PG_DATA is missing a value: FIRE_EXPOSURE_PG_DATA must name the PostGIS data directory; set it in ~/.config/fire-exposure/host.env`, then `rc=1`.

```
echo FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure-dummy/pg >> ~/.fire-exposure-dummy.env
colima ssh -- docker compose -f deploy/compose.yaml --env-file ~/.fire-exposure-dummy.env config -q; echo rc=$?
```

Observed: only the warnings that unset secrets default to blank, then `rc=0`.

```
colima ssh -- env FIRE_EXPOSURE_PG_DATA="$HOME/.fire-exposure-no-such-dir" docker compose -p fire-exposure-pgcheck -f deploy/compose.yaml --env-file ~/.fire-exposure-dummy.env run --rm --no-deps --pull never --entrypoint true postgis; echo rc=$?
ls -d ~/.fire-exposure-no-such-dir
colima ssh -- docker network rm fire-exposure-pgcheck_default
rm ~/.fire-exposure-dummy.env
```

Observed: `invalid mount config for type "bind": bind source path does not exist: ~/.fire-exposure-no-such-dir`, then `rc=1`. `ls` reported `No such file or directory`, so the directory was not created. The postgis image was present locally, so `--pull never` did not interfere. The check used the project name `fire-exposure-pgcheck`, and the running `fire-exposure-testdb` container was not touched.

```
scripts/scan-identity; echo rc=$?
```

Expected: no output, then `rc=0`.

Running compose by hand on luminosity. Do this only after st-2bfd has written the host env file. It was not run in this story.

```
cd ~/projects/fire-exposure/current
export PATH="$HOME/.local/bin:$PATH" FIRE_EXPOSURE_RELEASE="$(basename "$(pwd -P)")" FIRE_EXPOSURE_UID="$(id -u)" FIRE_EXPOSURE_GID="$(id -g)"
set -a; . ~/.config/fire-exposure/host.env; set +a
OP_SERVICE_ACCOUNT_TOKEN="$(cat ~/.config/credstore/op-service-account-token)" op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml ps
```

Expected: the four services of project `fire-exposure`.

## Likely questions

**What if the file goes missing on luminosity?** The unit does not start and the OnFailure alert posts. ship.sh stops at step 1 with a message, before any downtime. Compose run by hand fails with the guard message that names the file.

**What if the value names the wrong but existing directory?** Nothing here can tell. ship.sh checks existence only, because the data directory is mode 700 and owned by the container's postgres user, so the login user cannot look inside it. st-2bfd owns the value.

**Who writes the file, and when?** st-2bfd. It writes the old path first, ships main with `deploy/ship.sh`, then moves the data and changes the value. Until that ship, luminosity runs the old release and the old unit, which do not read the file, so a reboot changes nothing.

**Will the next `up` recreate the PostGIS container?** Expected yes. `docker compose config` normalises the old short form to `bind: {}` and the new form to `bind: {create_host_path: false}`, so the config hash changes. The data is in the bind mount, so nothing is lost, and the recreate happens in the restart ship.sh already does.

**Can `current` be rolled back past this story?** A release from before st-1950 brings back the hardcoded path. After st-2bfd moves the data, do not roll back past st-1950.

**Does the 24a dummy-env check still work?** Add a `FIRE_EXPOSURE_PG_DATA` line to the dummy file. Without it, `config` now fails with the guard message.
