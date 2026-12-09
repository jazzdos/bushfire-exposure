---
id: st-6ad4
title: Write the eight operator runbooks and their structure test
type: chore
epic: st-7287
priority: P2
depends_on: [st-204e]
touches: [docs/runbooks/**, tests/test_runbooks.py, docs/architecture.md, AGENTS.md, docs/walkthroughs/67-runbooks.md]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---
# Write the eight operator runbooks and their structure test

## Description

Story D2 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` sections 2.2 and 3 (on main after D1).

Write one short runbook per procedure in `docs/runbooks/`, from the records only (no luminosity contact in this story). Every runbook has exactly these H2 headings in order: When to use, Before you start, Steps, Check it worked, Undo, Last exercised. Last exercised holds a `YYYY-MM-DD` date with links to the ops-log headings where the procedure was really performed, or the exact phrase `not yet exercised`.

| File | Procedure | Source records |
|---|---|---|
| `ship.md` | Ship a main commit with `deploy/ship.sh` (dry run first), then `deploy/backup/install.sh` for the timers (ship.sh installs only the main and alert units) | Walkthroughs 24b and 26; ship entries in `docs/ops-log.md` |
| `rollback.md` | Repoint `current` to an earlier release directory and restart. Release directories keep pre-rewrite names after the 2026-12-08 history rewrite (the ops-log section has the id map); never roll back past st-1950 | Walkthrough 24b, ops log |
| `restore-local.md` | Restore test of the newest local dump with the installed `restore-test.sh`; the disaster restore into the live database | Walkthrough 26, ops log 2026-11-22; disaster restore not yet exercised |
| `restore-offsite.md` | Download a dump from the backup bucket with the operator profile `fire-exposure-tf` on lux (option A, chosen 2026-12-09) via a short-lived presigned URL passed over ssh stdin, and restore into a scratch database | st-191c; starts as `not yet exercised` here, D3 updates it |
| `failed-partition.md` | Diagnose and repair a failed daily partition | Walkthroughs 62 and 63 |
| `move-data-dir.md` | Move the PostGIS data directory | Walkthroughs 55, 58 and 61 |
| `rotate-key.md` | Rotate an AWS access key or the FIRMS MAP_KEY | `not yet exercised` |
| `alerts.md` | Triage a Discord alert: which path fired (Dagster `run_failure_alert` sensor or the systemd `fire-exposure-alert@.service`), first checks | Walkthrough 22, ops log |

Each runbook states the luminosity rules that apply to it (windows, no Dagster run in progress, never interrupt a run). Secrets by name only.

`tests/test_runbooks.py` (no database) asserts for every file in `docs/runbooks/`: the six headings in order; the Last exercised rule above, with every ops-log link resolving to an existing heading in `docs/ops-log.md`; every cited `deploy/` or `scripts/` path and every `fire-exposure <command>` exists; no em dash, no IP other than 127.0.0.1, no 12-digit number, no home path, no email address; every `ssh luminosity` line quotes the remote command.

This story owns all runbook links: add a Runbooks list to `docs/architecture.md` (under Rules or as its last section, keeping the D1 heading test passing by updating it) and to `AGENTS.md`.

## Acceptance Criteria

- [ ] `docs/runbooks/` contains exactly `ship.md`, `rollback.md`, `restore-local.md`, `restore-offsite.md`, `failed-partition.md`, `move-data-dir.md`, `rotate-key.md` and `alerts.md`.
- [ ] `tests/test_runbooks.py` asserts the six H2 headings in order in every runbook and passes.
- [ ] `tests/test_runbooks.py` asserts each Last exercised section is either `not yet exercised` or a `YYYY-MM-DD` date with at least one link to an existing `docs/ops-log.md` heading, and passes; `restore-offsite.md` and `rotate-key.md` read `not yet exercised`.
- [ ] `tests/test_runbooks.py` asserts every `deploy/` or `scripts/` path and every `fire-exposure <command>` cited in a runbook exists, and passes.
- [ ] `rollback.md` names the pre-rewrite release directory naming and the st-1950 floor, each with an ops-log link.
- [ ] `docs/architecture.md` and `AGENTS.md` each link all eight runbooks, and a test asserts no runbook is unlinked.
- [ ] `docs/walkthroughs/67-runbooks.md` has the four walkthrough H2 headings.
- [ ] `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.
