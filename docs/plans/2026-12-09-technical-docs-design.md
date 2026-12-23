# Technical documentation design

Status: approved by Jarrod, 2026-12-09. Delivered as epic M8 on the story board.

## 1. Purpose and readers

The repo documents plans (`docs/plans/2026-11-20-bushfire-exposure-design.md`), decisions (`docs/decisions/`), changes (`docs/walkthroughs/`) and history (`docs/ops-log.md`), but nothing describes the system as it runs now. The design doc has drifted within three weeks: the code container limit is 6 GB, not 4 GB; six modules, two jobs and a sensor are missing; the SSD move and the same-id conflict rule are absent. Procedures such as rolling back a ship or restoring a dump are spread across walkthroughs and ops-log entries. The status map in `AGENTS.md` still reads "M0 in progress, M1 to M7 not started".

Readers, in order:

1. Phase 1, the operator: Jarrod and the agents that run luminosity. They need one current-state reference and step-by-step procedures.
2. Phase 2, the public reader of the repo after the visibility flip. They need the method, the data model and the reasons for the decisions taken after the design.

## 2. Documents

### 2.1 `docs/architecture.md` (phase 1)

The single technical description of what the repo runs, modelled on the `docs/architecture.md` rule in the standards `ops` profile. Sections:

| Section | Content |
|---|---|
| Overview | One paragraph and a mermaid diagram: FIRMS, ABS, OSM and DEA to the raw landing store, `core` and `ref`, `mart`, then the site in S3 behind CloudFront. |
| Hosts | What lux holds (development, Colima test database, the `fire-exposure-tf` operator profile, the Terraform bootstrap state, the restore read path) and what luminosity runs (the production stack). No IPs or usernames. |
| Services | The four compose services, image, memory limit, binds. |
| Dagster | Seven assets with partitioning and checks, six jobs, four schedules and two sensors with UTC cron. Which schedules and sensors are on lives in the Dagster database, so the doc records the observed state with its date and the read-only query that re-checks it. |
| Host timers | The six systemd units with their schedules. The backup timer uses luminosity local time; Dagster schedules use UTC. |
| Database | Four schemas, tables and views, `ref.building` LIST partitioning, append-only triggers, the migration list. |
| CLI and config | The CLI commands one line each, `areas.toml`, `profiles.toml`, `checks.toml`, and environment variable names grouped by source: 1Password through `.env.tpl`, compose literals, `host.env`, tests. |
| Paths | Data root layout, log root, `releases/` and `current`, installed backup scripts, the PostGIS data directory setting. |
| Backups | Nightly dump scope (meta, core and mart; `ref` is rebuilt from sources), retention of 14 daily and 8 weekly, the weekly off-site copy, the quarterly restore test. |
| Alerts and publishing | The Dagster failure sensor and the systemd `alert@` unit; what the `site` asset writes and uploads. |
| Infra | Terraform resources at summary level; the bootstrap state exists only on lux. |
| Rules | No-touch windows, ship only main commits, never interrupt a Dagster run, one-shot ops actions, names only for secrets, the Tailscale fallback. |

### 2.2 `docs/runbooks/` (phase 1)

One short file per procedure. Every runbook has exactly these H2 headings in order: When to use, Before you start, Steps, Check it worked, Undo, Last exercised. Last exercised holds a date and links to the ops-log headings where the procedure was really performed, or the exact phrase "not yet exercised".

| File | Procedure | Source records |
|---|---|---|
| `ship.md` | Ship a main commit, then `deploy/backup/install.sh` for the timers | Walkthroughs 24b, 26; every ship in the ops log |
| `rollback.md` | Repoint `current` to an earlier release; ids changed by the 2026-12-08 history rewrite; never roll back past st-1950 | Walkthrough 24b, ops-log rewrite section |
| `restore-local.md` | Restore test of the newest local dump; the disaster restore into the live database (not yet exercised) | Walkthrough 26, ops log 2026-11-22 |
| `restore-offsite.md` | Download from the backup bucket with the option A read path and restore into a scratch database | st-191c |
| `failed-partition.md` | Diagnose and repair a failed daily partition | Walkthroughs 62, 63 |
| `move-data-dir.md` | Move the PostGIS data directory | Walkthroughs 55, 58, 61 |
| `rotate-key.md` | Rotate an AWS key or the FIRMS MAP_KEY | not yet exercised |
| `alerts.md` | Triage a Discord alert: which path fired, first checks | Walkthrough 22, ops log |

### 2.3 `AGENTS.md` (phase 1)

The stale status map and the S01 lines are replaced by links to `docs/architecture.md` and `docs/runbooks/`.

### 2.4 Phase 2 documents

- `docs/method.md`: how exposure is computed (buffers and distance bands, mesh blocks to Postal Areas, dwellings and buildings, the static heat-source mask, NRT and SP), the lineage from source to table, and the known limits, written for an outside reader.
- ADRs 0005 to 0009 in `docs/decisions/`: the pair-form exposure query, the same-id conflict rule, PostGIS data on the SSD, the tailnet-only webserver bind, the off-site copy scope.
- `README.md`: fix stale lines (st-970e is done), add an Operations section that links `docs/architecture.md`, the runbooks, `docs/method.md` and the new ADRs.
- The 2026-11-20 design doc gets a banner naming it the original plan and pointing to `docs/architecture.md` for the current state. Its text is not rewritten; `tests/test_deploy_config.py` reads it.

## 3. Drift tests

Docs are hand-written and kept current by tests that read the code and fail when an item is missing. None needs the database.

`tests/test_architecture_doc.py` derives each inventory from the code and asserts every item is named in `docs/architecture.md`:

| Inventory | Source | Must appear |
|---|---|---|
| CLI commands | The registered Typer app, including `ref` subcommands | Each command name |
| Migrations | `src/fire_exposure/sql/migrations/*.sql` | Each file stem |
| Tables and views | `CREATE TABLE` and `CREATE VIEW` in the migrations, without run-time partition children | Each `schema.name` |
| Dagster | The imported `Definitions` | Each asset, job, schedule and sensor name, and each schedule cron string |
| systemd | `deploy/systemd/*` | Each unit file name and each timer `OnCalendar` value |
| Compose | `deploy/compose.yaml` with `yaml.safe_load` | Each service name and memory limit |
| Environment | `os.environ` and `getenv` in `src/`, names in `.env.tpl`, `${VAR}` in compose | Each variable name |
| Terraform | `resource "type" "name"` in `infra/*.tf` | Each resource name |

A reverse check fails when a backticked unit file, migration or CLI command in the doc no longer exists. Failure messages name the missing item and the section it belongs in, so a story that adds a timer or command without documenting it fails its own gate.

`tests/test_runbooks.py` asserts for every file in `docs/runbooks/`: the six headings in order; Last exercised holds a `YYYY-MM-DD` date with a link to an existing ops-log heading, or "not yet exercised"; every cited `deploy/` or `scripts/` path and every `fire-exposure <command>` exists; `docs/architecture.md` and `AGENTS.md` link every runbook and no runbook is orphaned.

All new docs follow the existing doc-test rules: no em dash, no IP other than the IPv4 loopback address, no 12-digit number, no home path, no email address (the systemd template unit `fire-exposure-alert@.service` is a name, not an address, so the check matches addresses rather than every `@`), and `ssh luminosity` lines quote the remote command. If these checks are repeated across many tests, the plan may move them into one test helper. Phase 2 docs get the same kind of test: the `docs/method.md` headings, the ADR format and README links for ADRs 0005 to 0009, and the design-doc banner.

## 4. Stories (epic M8, Technical documentation)

All routine complexity. Each story adds the next free walkthrough number from 66.

| Story | Content | Depends on | Luminosity | Priority |
|---|---|---|---|---|
| D1 | `docs/architecture.md`, `tests/test_architecture_doc.py`, `AGENTS.md` refresh. Schedule and sensor state from the dated ops-log record. | none | none | P2 |
| D2 | All eight runbooks from the records, `tests/test_runbooks.py`, the runbook links in `docs/architecture.md` and `AGENTS.md`. `restore-offsite.md` starts as not yet exercised. | D1 | none | P2 |
| D3 | Safe checks, each once, inside 04:30Z to 15:00Z with no Dagster run in progress: `deploy/ship.sh --dry-run` of current main, `systemctl --user list-timers`, `restore-test.sh` on the newest local dump, and the st-191c ops-log evidence for the off-site restore (no new download). Updates Last exercised in `ship.md`, `restore-local.md` and `restore-offsite.md`; adds an ops-log section. | D2, st-191c | yes | P2 |
| D4 | `docs/method.md` and its test. | D1 | none | P3 |
| D5 | ADRs 0005 to 0009 and their format test. | D1 | none | P3 |
| D6 | README refresh, design-doc banner, `tests/test_readme_links.py` update for the new heading. | D2, D4, D5 | none | P3 |

D2 owns every runbook link, so later stories edit only their own runbook and do not conflict in `AGENTS.md` or `docs/architecture.md`.

## 5. Rules and failure handling

- Writing follows `pillars/writing.md` in the standards repo: flat factual prose, headers that name content, no em dashes.
- Every fact comes from the code or the ops log and is cited with a repo path, an ops-log heading link, or a post-rewrite commit sha. Where the code and an older doc disagree, the code wins and the story walkthrough lists the disagreement.
- The docs record observed state with its date. They never decide what should be on.
- Names only for secrets and 1Password fields. Tracked files hold no IP, username, home path, account id or email. `scripts/scan-identity` and `scripts/scan-identity --history` must print nothing.
- If a D3 check fails (`ship.sh --dry-run` non-zero, `restore-test.sh` FAIL), D3 does not fix or retry it. It records the scrubbed reading in the ops log, files a bug story with `--discovered-from`, parks with the reading, and the runbook keeps its earlier Last exercised entry.
- If a drift test exposes something surprising in the code, the doc describes what is there and a separate story is filed. Documentation stories never change behaviour.
- D3 follows every luminosity rule: the no-touch windows 01:50Z to 04:30Z and 15:20Z to 16:10Z, no Dagster run in progress, one-shot checks, reviewers never repeat a check.
- Gates are unchanged: `uv run pytest -q` (the drift and doc tests run inside it), `uv run ruff check && uv run ruff format --check && uv run mypy`, and both identity scans.

## 6. Out of scope

- Rewriting the 2026-11-20 design doc or the walkthroughs.
- Generated documentation.
- Exercising a rollback, data move or key rotation only to prove a runbook.
- Changes to the standards repo.
