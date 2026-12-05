---
id: st-1950
title: Read the PostGIS data directory path from untracked host config
type: chore
priority: P2
complexity: hard
depends_on: []
discovered_from: st-2bfd
touches: [deploy/compose.yaml, deploy/ship.sh, deploy/systemd/fire-exposure.service, docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/58-postgis-data-path-config.md, tests/test_deploy_config.py]
exclusive: false
created: 2026-12-05
updated: 2026-12-05
---
## Description

Split from st-2bfd on 2026-12-05 at Jarrod's choice (option a). st-2bfd moves the PostGIS data directory on luminosity from the USB disk to the root SSD, and the path must come from untracked host config, not tracked files. Today deploy/compose.yaml hardcodes the PostGIS bind-mount source as /mnt/data/fire-exposure/pg. deploy/ship.sh ships only commits on main, so this tracked change must merge before st-2bfd can ship it and move the data.

Change: the bind-mount source becomes a required compose value, FIRE_EXPOSURE_PG_DATA, with no default, in the style of the existing x-required guards. A default equal to the old path would let PostGIS start on the stale rollback copy without any error if the host value went missing after the move, losing every write since the move; a required value fails loudly instead. The value lives in an untracked host env file on luminosity under the login user's config directory (for example ~/.config/fire-exposure/host.env, beside logrotate.conf). Every tracked caller that parses deploy/compose.yaml on luminosity loads that file: deploy/ship.sh (each remote compose call) and deploy/systemd/fire-exposure.service; check deploy/, scripts/ and the other systemd units for any other caller. ship.sh checks that the value is set and names an existing directory before it builds, migrates or stops anything, so a missing or wrong value fails before any downtime.

Out of scope: this story does not run anything on luminosity, does not write the host env file and does not ship. st-2bfd writes the host env file (first with the old path), ships main and then moves the data. Tracked files get no home paths (use %h in units and $HOME or ~ in scripts and docs), IPs, ssh usernames or the MAP_KEY. Do not change PostgreSQL settings.

## Acceptance Criteria

- [ ] deploy/compose.yaml takes the PostGIS bind-mount source from FIRE_EXPOSURE_PG_DATA as a required value with no default and a clear message; tests/test_deploy_config.py asserts this and that the old hardcoded path is gone from the compose file
- [ ] deploy/ship.sh loads the untracked host env file for every remote compose call and exits non-zero with a clear message before building or stopping anything when the file is missing or FIRE_EXPOSURE_PG_DATA is unset or not an existing directory; tests cover the missing and present cases
- [ ] deploy/systemd/fire-exposure.service loads the same host env file using a %h path so a missing file fails the start; a test asserts it
- [ ] every other tracked caller of deploy/compose.yaml found in the repo also gets the value or is shown in the plan not to need it
- [ ] docs/walkthroughs/58-postgis-data-path-config.md has the H2 sections What changed; Why; How to check; Likely questions; it says how to run compose by hand with the host env file and that st-2bfd sets the value and ships
- [ ] uv run pytest -q and the lint gate pass and scripts/scan-identity prints nothing

## Implementation Plan

# st-1950 plan: read the PostGIS data directory path from untracked host config

Worktree: `.worktrees/st-1950` on branch `story/st-1950` at main `21ac92a`. All paths are repo-relative. The worktree is clean and `tests/test_deploy_config.py` passes (72 tests) at baseline.

## Decisions

- **Host env file:** `~/.config/fire-exposure/host.env`. That directory already exists on luminosity: `deploy/backup/install.sh` creates it and writes `logrotate.conf` there. The file sits outside the release tree, so a release switch never loses it, and it is never tracked. Format: `KEY=value` lines with no quotes, spaces or `$`; `#` comment lines are allowed. Both POSIX `.` and systemd `EnvironmentFile=` read that format the same way. Today it holds one line, `FIRE_EXPOSURE_PG_DATA=<dir>`. The file holds no secrets. `op run` and `.env.tpl` stay as they are.
- **Compose:**
  - A new `x-required` entry `pg-data: ${FIRE_EXPOSURE_PG_DATA:?FIRE_EXPOSURE_PG_DATA must name the PostGIS data directory; set it in ~/.config/fire-exposure/host.env}`. It has no default and matches the style of the four existing guards.
  - The postgis data mount uses the long syntax: `type: bind`, `source: ${FIRE_EXPOSURE_PG_DATA}`, `target: /var/lib/postgresql/data`, `bind: {create_host_path: false}`.
  - I checked this with Colima on lux on 2026-12-05 (Compose v5.1.4). With the short syntax, a missing source directory is created silently, so PostGIS would initialise an empty cluster there. The long form with `create_host_path: false` refused: `invalid mount config for type "bind": bind source path does not exist`.
  - With the variable unset or empty, `config` fails with `required variable ... is missing a value: <message>`.
  - With the long form, `docker compose config` normalises to `bind: {create_host_path: false}`. The short form normalises to `bind: {}`. The config hash therefore changes, so the next `up` (on st-2bfd's ship) should recreate the PostGIS container. The data is in the bind mount, so nothing is lost.
- **Unit:**
  - `deploy/systemd/fire-exposure.service` gets `EnvironmentFile=%h/.config/fire-exposure/host.env` with no leading `-`, so systemd will not start the unit when the file is missing.
  - `ExecStart` is unchanged. The variable reaches `op run` and compose through the environment, the same way the other variables do.
  - Using `EnvironmentFile=` rather than sourcing inside `ExecStart` is the native mechanism, and it fails before `ExecStart` runs.
- **ship.sh:**
  - Adds `HOST_ENV='$HOME/.config/fire-exposure/host.env'`, which the remote shell expands, and `LOAD_HOST_ENV="unset FIRE_EXPOSURE_PG_DATA && set -a && . \"$HOST_ENV\" && set +a"`.
  - A new step 1 is the first remote command, before the data-root step, git archive, build, migrate, switch, unit install, CHECKPOINT and restart. It runs `test -f` on the file, sources it, then `test -n` and `test -d` on the value. Each failure prints a `ship.sh:` message and runs `exit 1`, so ssh returns 1 and `set -e` stops the ship before any downtime.
  - Both remote compose calls (migrate and CHECKPOINT) insert `$LOAD_HOST_ENV &&` before `OP_SERVICE_ACCOUNT_TOKEN=... op run`.
  - **Why source rather than pass compose `--env-file`:** the check needs the value in the shell for `test -d`, and compose then sees it through the environment exactly as it does under the unit.
  - **Why `unset` first:** the file is the only source, so a stray value in the shell environment cannot stand in for it. A test proves this.
  - The check only tests that the directory exists. The data directory is mode 700 and owned by the container's postgres user, so the login user cannot look inside it for `PG_VERSION`.
  - I prototyped the script in a scratch copy: shellcheck is clean, and all 16 new tests failed against the unchanged files and passed (88 in total) with the change.
- **Design doc:** one sentence in `docs/plans/2026-11-20-bushfire-exposure-design.md`, section "Runtime on luminosity", postgis bullet. "Volume at `/mnt/data/fire-exposure/pg`." would otherwise contradict the code.

## Other tracked callers of deploy/compose.yaml (AC4)

- `scripts/make_golden_fixture.py`: does not need the value. It runs on lux as `docker -H ssh://luminosity exec -i fire-exposure-postgis-1 psql ...`, a plain `docker exec` by container name, and never reads compose.yaml.
- `deploy/backup/lib.sh`, used by `backup.sh` and `restore-test.sh` and the backup and restore-test units: does not need it. It finds the container with `docker ps` on its compose labels, then runs `docker exec`, with no compose file.
- `deploy/systemd/fire-exposure-alert@.service` and `deploy/backup/discord-post.sh`: do not need it. They run only `op run ... printenv DISCORD_WEBHOOK_URL`.
- The logrotate service and timers: do not need it. They make no docker call.
- `deploy/backup/install.sh`: does not need it. It only installs files and units.
- `scripts/db-up`: does not need it. It starts its own local test container with `docker run`, with no compose file.
- `.github/workflows/test.yml`: does not need it. It makes no compose call.
- `tests/test_deploy_config.py` `_compose_config`: does need it. It parses compose.yaml with a dummy env file, so `DUMMY_ENV` gets `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure-dummy/pg`.
- Older walkthroughs (for example the 24a dummy-env check): historical records, not callers, and left unchanged. Walkthrough 58 gives the current commands and says to add the variable to a dummy file.

## Steps

### Batch 1, T1 (TDD): compose, unit, ship.sh and their tests

1. Write the failing tests in `tests/test_deploy_config.py` (exact code is in T1):
   - `PG_DATA` is in the required-variable parametrize list.
   - The postgis data volume equals the long-form bind dict with `create_host_path: False`.
   - Every `${FIRE_EXPOSURE_PG_DATA...}` in compose has either no suffix or a `:?` suffix, so there is no default, and the guard names `~/.config/fire-exposure/host.env`.
   - The old path `/mnt/data/fire-exposure/pg` is absent from compose.
   - Compose `config` refuses an unset or empty value, with stderr naming the variable and `host.env`. This runs via docker compose or colima and skips otherwise.
   - The unit's `EnvironmentFile` is exactly `%h/.config/fire-exposure/host.env`, with no `-`.
   - The first dry-run line is the remote check, and no later line repeats it.
   - Both dry-run compose lines contain the `unset ... set -a ... . "$HOME/.config/fire-exposure/host.env" ... set +a` load before `op run`.
   - Fake-remote runs, where the ssh stub runs the check locally with `HOME=tmp_path`:
     - missing file;
     - value unset or empty;
     - value set only in the caller's environment;
     - value names a missing path or a regular file.
     
     Each exits 1 with a clear `ship.sh:` message, and only `git cat-file`, `git merge-base` and the one ssh check ran.
   - The present case (value names a directory) passes the check, and the next ssh call is the data-root step.
2. Run them and see them fail (16 new failures).
3. Edit `deploy/compose.yaml`, `deploy/systemd/fire-exposure.service` and `deploy/ship.sh` as decided above.
4. Run `uv run pytest -q -rs tests/test_deploy_config.py`: all pass, and the compose config tests are not skipped. Then run `shellcheck deploy/ship.sh` and the lint gate.

### Batch 2, T2: walkthrough, design doc and full gates

5. Add the tests:
   - `WALKTHROUGH_58` with the required headings in order, no em dash, and the needles `~/.config/fire-exposure/host.env`, `FIRE_EXPOSURE_PG_DATA`, `set -a`, `op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml` and `st-2bfd`.
   - Add it to `test_docs_name_no_ip_address`.
   - A design doc test: the old "Volume at" sentence is gone, and the doc names `FIRE_EXPOSURE_PG_DATA` and the host env file.
6. Write `docs/walkthroughs/58-postgis-data-path-config.md`. It says how to run compose by hand with the host env file, and that st-2bfd writes the file (with the old path first), ships main and then moves the data. Run the Colima checks and record the real output.
7. Edit the design doc postgis bullet.
8. Run the gates: `uv run pytest -q` (Colima up, `scripts/db-up`), `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity`, which must print nothing (run `git add -N` on the new walkthrough first so it is scanned).

Nothing runs on luminosity, the host env file is not created, and nothing is committed by agents. No PostgreSQL setting changes.

## Implementation Notes

- 2026-12-05T04:38:00.363Z: Lease heartbeat 1: planner or build-flow still running in this session.
- 2026-12-05T05:18:00.568Z: Lease heartbeat 2: planner or build-flow still running in this session.
- 2026-12-05T05:23:33.847Z: Build-flow done: 1199 passed, 1 skipped; lint and shellcheck clean; scan-identity prints nothing; no host env file created anywhere. Committed on story/st-1950; running story done.
