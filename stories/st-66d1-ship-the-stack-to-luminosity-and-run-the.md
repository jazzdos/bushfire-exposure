---
id: st-66d1
title: Ship the stack to luminosity and run the first deploy
type: chore
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-3b60, st-20e4]
touches: [docs/ops-log.md, docs/handoffs/2026-11-standards-inventory-deploy.patch, docs/walkthroughs/24b-first-deploy.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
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

## Implementation Notes

- 2026-11-21T11:48:19.614Z: From st-445e (S23): the code image runs as a non-root user, uid 10001 (gid 10001), and the webserver and daemon share that image. Bind mounts owned by the host user (/mnt/data/fire-exposure, ${HOME}/logs/fire-exposure, from H7) are then not writable from the container (EACCES), and DAGSTER_HOME must be writable too. Pick one: chown the data and log directories to 10001 on luminosity, set compose 'user:' to the host uid and gid, or make the uid a build arg. Assert the choice in the deploy config test or the first-deploy checks.

## Questions

- 2026-11-21T15:31:46.141Z: Human steps H2 and H7 are not done on luminosity (checked 2026-11-22). H7: 'test -w /mnt/data/fire-exposure/pg' fails because /mnt/data/fire-exposure does not exist, and ~/logs/fire-exposure is also missing. H2: the 1Password service account works (op vault list succeeds) but op read of all five .env.tpl references fails with: "fire-exposure" isn't an item in the "luminosity" vault. Please create the fire-exposure item in the luminosity vault with fields FIRMS_MAP_KEY, POSTGRES_PASSWORD, DISCORD_WEBHOOK_URL, KUMA_PUSH_URL and FIRE_EXPOSURE_BIND_ADDR, and create /mnt/data/fire-exposure/pg and ~/logs/fire-exposure owned by your luminosity login user (the stack runs as that uid and gid, per st-20e4). Then unpark st-66d1 and the deploy can run.
