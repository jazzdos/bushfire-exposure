---
id: st-06c6
title: Orchestration and deployment (M4)
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Questions
