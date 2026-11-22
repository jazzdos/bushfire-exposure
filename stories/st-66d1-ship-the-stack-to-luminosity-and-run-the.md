---
id: st-66d1
title: Ship the stack to luminosity and run the first deploy
type: chore
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-3b60, st-20e4]
touches: [docs/handoffs/2026-11-standards-inventory-deploy.patch, docs/ops-log.md, docs/walkthroughs/24b-first-deploy.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
parked_complexity: hard
---
## Description

Needs human steps H2 (vault items) and H7 (`/mnt/data/fire-exposure`). If `ssh luminosity test -w /mnt/data/fire-exposure/pg` fails, or `op run --env-file .env.tpl -- true` fails on luminosity, park the story with the failing check as the question; never create the data root with a root container.

- Before shipping, save `docker ps --format '{{.Names}} {{.State}} {{.RunningFor}}'` and each container's `StartedAt` to `~/projects/fire-exposure/deploy-checks/<UTC date>-before.txt` on luminosity (outside the repo).
- Run `deploy/ship.sh <main sha>`, install and enable the unit with `systemctl --user enable --now fire-exposure`.
- Save the same listing as `-after.txt`. The ops-log records only the number of other containers and whether any `StartedAt` changed. `docs/ops-log.md` becomes public at H6, so it never lists other stacks' container names.
- Records: the `docs/ops-log.md` entry, and a standards patch (E0 rule) adding the fire-exposure service, unit, containers and data paths to `inventory/luminosity.md` and the row in `inventory/projects.md`, with a CHANGELOG line.

## Acceptance Criteria

- [ ] On luminosity, `systemctl --user is-active fire-exposure` prints `active` and `systemd-analyze --user verify` on the installed unit reports no errors.
- [ ] `docker compose ls` on luminosity shows a project `fire-exposure` with 4 running containers, and env-health's project has the same container count as in the before file.
- [ ] From lux, the Dagster webserver answers HTTP 200 at the luminosity host alias, and on luminosity `ss -ltn` shows the port bound to exactly one address, which is neither `0.0.0.0` nor `[::]`.
- [ ] `meta.schema_migrations` in the deployed `exposure` database (`docker -H ssh://luminosity exec -T fire-exposure-postgis-1 psql -U postgres exposure`) lists every migration in the repo.
- [ ] No other container's `StartedAt` differs between the before and after files, and the ops-log entry states the count and the result without container names.
- [ ] `git apply --check` of `docs/handoffs/2026-11-standards-inventory-deploy.patch` against a fresh clone of `~/Documents/standards` exits 0, and it changes only `CHANGELOG.md`, `inventory/luminosity.md` and `inventory/projects.md`.
- [ ] `docs/walkthroughs/24b-first-deploy.md` exists with the four walkthrough headings.

## Implementation Plan

## st-66d1 plan: first deploy to luminosity

This is an operations story. The tracked outputs are three docs files: `docs/ops-log.md` (append an entry), `docs/handoffs/2026-11-standards-inventory-deploy.patch` (new) and `docs/walkthroughs/24b-first-deploy.md` (new). No code or config changes. If the deploy shows a defect in code or config, the run stops and the defect is reported as a discovered story.

### Verified state at planning (2026-11-22)

- The worktree `~/Documents/bushfire-exposure/.worktrees/st-66d1` is clean on `story/st-66d1`, and HEAD and `main` are both at `ecbd43dc485a1cbeca90b0ee86c364e6bd48041b`. `deploy/ship.sh --dry-run <sha>` prints the seven steps. ship.sh does not enable the unit.
- At that sha there are 12 migrations, `0001_base.sql` to `3801_hotspot_brightness.sql`. `meta.schema_migrations` has columns `(version int, name, sha256, applied_at)`, and a file name is `lpad(version,4,'0')||'_'||name||'.sql'`.
- luminosity, checked read-only:
  - `/mnt/data/fire-exposure` and `pg/` are 1000:1000, mode 755. Linger is yes. systemd is 255.
  - `~/projects/fire-exposure` does not exist yet, no fire-exposure unit is installed, and port 3000 has no listener.
  - 25 containers, all running, in 3 compose projects. env-health's project is listed as `deploy` (config `~/dataplatform/deploy/docker-compose.yml`, running(2)).
  - Images `fire-exposure:dev` and `fire-exposure-code:check` already exist and must be left alone.
  - Published docker ports appear in `ss` (docker-proxy is on), and the tailnet reaches other published ports from lux.
- lux resolves the `luminosity` host alias.
- `~/Documents/standards` local main (eab57c1) already has both earlier fire-exposure patches (codename and remote). The `fire-exposure` row in `inventory/projects.md` exists with remote `github:jazzdos/bushfire-exposure`, so this patch updates that row and adds none.
- In `inventory/luminosity.md`, lines 141 (the accu-tracker Data bullet) and 160 (the last Known issues bullet) contain the luminosity login name. The patch must not take context from within 3 lines of them, so the Data and Known issues sections are not edited.

### Decisions

1. **Two serial batches.** Batch 1 has one agent run the whole remote sequence once: prechecks, before snapshot, ship.sh, enable, restart test, AC checks, after snapshot, summary. Batch 2 writes the docs from that agent's summary file. The patch (t2) and the ops-log plus walkthrough (t3) touch different files and run in parallel.
2. **AC4 command.** `docker exec` has no `-T` flag; that flag belongs to `docker compose exec`. The check runs `docker -H ssh://luminosity exec fire-exposure-postgis-1 psql ...` without `-T`. Plain `docker exec` without `-t` already runs without a TTY. The walkthrough records this.
3. **env-health's project** is the compose project whose config file is `dataplatform/deploy/docker-compose.yml`. Its listed name is `deploy`. Only its count goes into the docs.
4. **Restart test.** The 24a walkthrough promised that S24b would run `systemctl --user restart fire-exposure` and confirm that no alert instance ran. This also checks that op forwards SIGTERM. A failed restart test is recorded and reported as a discovered issue. It is not an AC blocker as long as the stack is healthy afterwards.
5. **Standards patch layout.**
   - The fire-exposure facts go in a new `### fire-exposure stack` subsection under Services: containers, units, releases, data root, credentials by path, alerts and backups.
   - Exposure gets one bullet, and Repos gets one note paragraph. Neither is near lines 141 or 160.
   - `inventory/luminosity.md` line 1 stays `updated: 2026-11-05`, because the rest of that file was not rechecked (inventory/README defines the line as the last check).
   - `inventory/projects.md` line 1 becomes `updated: <deploy date>`, following the codename patch precedent.
   - Added lines name only fire-exposure containers.
6. **Privacy.** No tracked file or agent output contains:
   - the bind address or any IP
   - the MAP_KEY, the Postgres password or the webhook URL
   - the luminosity login name
   - an absolute home path
   - an instantiated alert unit name

   Evidence stays outside the repo, in `~/projects/fire-exposure/deploy-checks/` on luminosity and in `$TMPDIR/st-66d1-evidence` on lux.
7. **H7 root container.** Jarrod approved this explicitly. The docs state it, and nobody re-litigates it. Kuma is not touched; its removal is st-d6af. Schedules and sensors stay stopped until st-83f8.

### Steps

1. (t1) Prechecks (read-only):
   - `test -w /mnt/data/fire-exposure/pg`
   - `op run --env-file <.env.tpl at sha> -- true` on luminosity, rc 0
   - the data root owner equals the login uid:gid
   - linger is on
   - port 3000 has no listener
   - no fire-exposure containers exist and no `current` symlink exists

   A failure parks the story with the failing check as the question.
2. (t1) Before snapshot `~/projects/fire-exposure/deploy-checks/<DATE>-before.txt`:
   - `docker ps --format '{{.Names}} {{.State}} {{.RunningFor}}'`
   - one `startedat <name> <StartedAt>` line for every container from `docker ps -aq`
   - a `compose <name> <status>` line for each `docker compose ls --all` row
   - the port-3000 listener count

   DATE is `date -u +%F`, fixed once. An existing before file is never overwritten.
3. (t1) `deploy/ship.sh ecbd43dc485a1cbeca90b0ee86c364e6bd48041b` in the background, logged to the lux tmp dir.
4. (t1) `systemctl --user enable --now fire-exposure`, then wait until 4 containers are running and code and postgis are healthy.
5. (t1) Restart test: the unit restarts within 120 s with Result=success, and no `'fire-exposure-alert@*'` instance runs or logs.
6. (t1) AC checks, appended to `<DATE>-checks.txt` as command, redacted output and rc:
   - AC1: is-active, is-enabled, `systemd-analyze --user verify ~/.config/systemd/user/fire-exposure.service`
   - AC2: compose ls `fire-exposure running(4)`, the env-health status equals the before file, the current symlink and the image tag
   - AC3: curl 200 from lux on `/` and `/server_info`. `ss -ltnH 'sport = :3000'` gives 1 listener that is not a wildcard; it equals the vault bind address and the `tailscale ip -4` address (compared without printing).
   - AC4: the migration file list from the DB equals `git ls-tree` at the sha; the `dagster` and `exposure` databases exist
   - Supplementary: GraphQL shows the location loaded, required daemons healthy and all schedules and sensors STOPPED; numeric stat of the data dirs
7. (t1) After snapshot, then the comparison:
   - other container counts before and after
   - number whose StartedAt changed
   - missing or new containers
   - the env-health status
8. (t1) `<DATE>-summary.txt` with fixed `key=value` lines and `result=PASS|FAIL`.
9. (t2) Standards patch:
   - fresh clone of `~/Documents/standards` into a tmp dir; edit `inventory/luminosity.md`, `inventory/projects.md` and `CHANGELOG.md`; commit there; `git format-patch -1 --stdout > docs/handoffs/2026-11-standards-inventory-deploy.patch`
   - check: `git apply --check` and `--numstat` against a second fresh clone (exactly 3 files); markdownlint on the 3 files; login-name grep 0; instantiated-alert-name grep 0; `scripts/scan-identity`
   - `~/Documents/standards` HEAD and status are unchanged
10. (t3) Append the `docs/ops-log.md` entry and write `docs/walkthroughs/24b-first-deploy.md`, using numbers and results from the summary only. Then run the gates (Colima, `scripts/db-up`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`) and the identity scan. The only allowed scan hit is the known `stories/st-445e-...:54` one.

### What each check proves

| Check | Proves |
| --- | --- |
| is-active `active`, is-enabled `enabled`, verify rc 0 and no output | AC1 |
| `fire-exposure running(4)`, and env-health status the same in the before file and after | AC2 |
| curl 200 from lux, 1 listener, no wildcard, equals the vault address | AC3, and that the bind guard works on the real host |
| DB migration file list identical to the repo's 12 | AC4, and that ship.sh's migrate step ran on first boot |
| `other_startedat_changed=0`, `other_missing_after=0`, before count = after count | AC5: no other stack was touched |
| Restart test with Result=success and 0 alert instances | The 24a stop semantics: `SuccessExitStatus`, op signal forwarding and no false alert |
| `git apply --check` rc 0 and numstat showing only the 3 files | AC6 |
| `grep '^## '` on the walkthrough printing the four headings in order | AC7 |
| scan-identity with no new hits | Tracked files stay free of identity and addresses |
| Unchanged `pytest` and lint gates | Docs-only change, nothing regressed |

### Guardrails for every task

- Never stop, restart, recreate or exec into any container outside the compose project `fire-exposure`.
- Never run `docker compose down`, `up` or `restart` for another project, and never prune or rmi.
- Never touch susanna, never use sudo, never change firewall or tailscale settings.
- Never create, chown or delete anything under `/mnt/data/fire-exposure`, and never use a root container.
- Never run `docker compose config`, bare `docker inspect`, `env`, `printenv`, `op read` to stdout or `op run --no-masking`, or print `docker ps` and `compose ps` with the default format.
- Never edit tracked code or config, and never commit.
- Never commit to or modify `~/Documents/standards`.
- On any bug or failure, run kit:debugging before attempting a fix.

## Implementation Notes

- 2026-11-21T11:48:19.614Z: From st-445e (S23): the code image runs as a non-root user, uid 10001 (gid 10001), and the webserver and daemon share that image. Bind mounts owned by the host user (/mnt/data/fire-exposure, ${HOME}/logs/fire-exposure, from H7) are then not writable from the container (EACCES), and DAGSTER_HOME must be writable too. Pick one: chown the data and log directories to 10001 on luminosity, set compose 'user:' to the host uid and gid, or make the uid a build arg. Assert the choice in the deploy config test or the first-deploy checks.
- 2026-11-22T00:01:22.768Z: 2026-11-22: H7 and H2 done in session at Jarrod's direction. H7: /mnt/data/fire-exposure and /mnt/data/fire-exposure/pg created 1000:1000 mode 0755 through a root alpine container (docker run --rm --network none), the accu-tracker precedent, because sudo on luminosity needs a password; Jarrod explicitly approved this over the description's no-root-container line. ~/logs/fire-exposure is left to ship.sh. H2: item fire-exposure created in the luminosity vault from lux via the lux-agents service account: FIRMS_MAP_KEY copied from the dataplatform FIRMS item, POSTGRES_PASSWORD generated (token_urlsafe 32), DISCORD_WEBHOOK_URL supplied by Jarrod, FIRE_EXPOSURE_BIND_ADDR = luminosity tailnet IPv4 (lux resolves the luminosity alias to it), KUMA_PUSH_URL empty. Both precheck commands pass on luminosity (test -w pg; op run --env-file .env.tpl rc 0, all five vars set). Kuma dropped by Jarrod: no monitor; removal filed as st-d6af, and st-83f8 now depends on it. Port 3000 had no listener before deploy.
- 2026-11-22T00:57:33.670Z: Deviation (batch 2 review): the webserver binds luminosity's tailnet IPv4, not the LAN address. Jarrod set the tailnet value in the fire-exposure vault item at H2 (2026-11-22). This reverses design doc lines 50 and 54 and st-20e4, which chose the LAN address because a tailnet bind fails when tailscaled is not up at boot; Restart=on-failure every 30 s covers that. luminosity.local cannot reach the UI when Tailscale is down. Follow-up st-592f updates the design doc and the 24a walkthrough.

## Questions

- 2026-11-21T15:31:46.141Z: Human steps H2 and H7 are not done on luminosity (checked 2026-11-22). H7: 'test -w /mnt/data/fire-exposure/pg' fails because /mnt/data/fire-exposure does not exist, and ~/logs/fire-exposure is also missing. H2: the 1Password service account works (op vault list succeeds) but op read of all five .env.tpl references fails with: "fire-exposure" isn't an item in the "luminosity" vault. Please create the fire-exposure item in the luminosity vault with fields FIRMS_MAP_KEY, POSTGRES_PASSWORD, DISCORD_WEBHOOK_URL, KUMA_PUSH_URL and FIRE_EXPOSURE_BIND_ADDR, and create /mnt/data/fire-exposure/pg and ~/logs/fire-exposure owned by your luminosity login user (the stack runs as that uid and gid, per st-20e4). Then unpark st-66d1 and the deploy can run.
