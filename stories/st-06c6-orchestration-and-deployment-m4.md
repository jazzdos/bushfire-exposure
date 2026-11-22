---
id: st-06c6
title: Orchestration and deployment (M4)
type: epic
priority: P1
depends_on: [st-0be7, st-20e4, st-2870, st-445e, st-591e, st-66d1, st-83f8, st-b2da]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-22
parked_complexity: routine
---
## Description

Milestone M4: Dagster OSS as a thin layer over the CLI functions, and the stack on luminosity. Design sections 4 (Runtime on luminosity) and 7 (alerting, backups, records). The CLI keeps working without Dagster.

Deployment rules:

- luminosity is shared (about 25 containers: media, env-health, accu-tracker). Never restart the Docker daemon or touch another stack. The login user's `docker` group membership is root-equivalent; use it only for this stack.
- Code reaches luminosity as a `git archive` of a main commit over ssh (`deploy/ship.sh`) into `~/projects/fire-exposure/releases/<sha>`, and images build on luminosity (`docker -H ssh://luminosity build`). No GitHub remote is needed.
- The Compose project is always `fire-exposure` (top-level `name:` plus `-p fire-exposure` on every call). Never use `--remove-orphans`, `docker compose down` without `-p fire-exposure`, or any `docker system` or `docker volume prune` command.
- PostGIS publishes no port. Reach it with `docker -H ssh://luminosity exec -T fire-exposure-postgis-1 psql -U postgres exposure` (or `pg_dump`); luminosity has no host `psql` or `pg_dump`.
- `docs/ops-log.md` becomes public at H6: entries give counts and results, never other stacks' container names, addresses or paths.
- Secrets only through `.env.tpl` with `op://` references and `op run`. The headless service account token reaches units through `LoadCredential=` from `~/.config/credstore/op-service-account-token` (see `inventory/luminosity.md` in the standards repo).
- Every new service, timer, container or data path gets a `docs/ops-log.md` entry and an update to `inventory/luminosity.md` and `inventory/projects.md` (STANDARDS section 11), delivered as a standards patch in `docs/handoffs/` (epic E0).
- Human steps: H2 (1Password items) and H7 (data root) before S24b; H3 (Kuma monitor) for S22's heartbeat to alert.

Board conventions are in epic E0 and AGENTS.md.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:25.473Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-0be7,st-20e4,st-2870,st-445e,st-591e,st-66d1,st-83f8,st-b2da), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.
- 2026-11-22T12:01:07.206Z: Closed per option (c) approved 2026-11-20: all eight child stories (st-0be7, st-20e4, st-2870, st-445e, st-591e, st-66d1, st-83f8, st-b2da) are done; st-83f8 merged 2026-11-22 with daily_refresh and run_failure_alert running on luminosity. Discovered follow-ups st-5424, st-deb5 and st-e5b7 carry no epic field and stay open on the board.

## Questions

- 2026-11-20T05:24:49.370Z: Epic st-06c6 (Orchestration and deployment (M4)) has no work of its own and no acceptance criteria; it is complete only when its 8 child stories are done (todo: st-0be7, st-20e4, st-2870, st-445e, st-591e, st-66d1, st-83f8, st-b2da). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
