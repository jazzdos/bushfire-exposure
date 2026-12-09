---
id: st-204e
title: Add the current-state architecture reference and its drift test
type: chore
epic: st-7287
priority: P2
depends_on: []
touches: [AGENTS.md, docs/architecture.md, docs/plans/2026-12-09-technical-docs-design.md, docs/walkthroughs/66-architecture.md, stories/st-3975-publish-all-postal-area-outlines-as-data.md, tests/test_architecture_doc.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---
# Add the current-state architecture reference and its drift test

## Description

Story D1 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` sections 2.1, 2.3 and 3. This story lands that design doc on main: copy it unchanged from `.worktrees/feature/technical-docs/docs/plans/2026-12-09-technical-docs-design.md` under the repository root (it is uncommitted there).

`docs/architecture.md` is the single technical description of what the repo runs, modelled on the `docs/architecture.md` rule in the standards `ops` profile (`profiles/ops.md` in the standards repo). Sections, in order: Overview (one paragraph and a mermaid diagram from FIRMS, ABS, OSM and DEA through the raw landing store, `core`, `ref` and `mart` to the site in S3 behind CloudFront), Hosts, Services, Dagster, Host timers, Database, CLI and config, Paths, Backups, Alerts and publishing, Infra, Rules. The design doc table lists what each section holds.

Sources to read: `src/fire_exposure/` (package, `cli/`, `orchestration/definitions.py`, `sql/migrations/`, `*.toml`), `deploy/` (compose, Dockerfile, systemd, `ship.sh`, `backup/`, `dagster.yaml`, `workspace.yaml`), `infra/*.tf`, `.env.tpl`, `docs/ops-log.md`, `docs/walkthroughs/`. Which Dagster schedules and sensors are on lives in the Dagster database, not the code: record the state from the latest dated ops-log reading (cite its heading) together with a read-only way to re-check it. No luminosity contact in this story.

`tests/test_architecture_doc.py` (no database) derives eight inventories from the code and asserts each item is named in `docs/architecture.md`: CLI commands from the registered Typer app including `ref` subcommands; migration file stems; `schema.name` of every `CREATE TABLE` and `CREATE VIEW` in the migrations (not run-time partition children such as `ref.building_v<N>`); Dagster asset, job, schedule and sensor names and each schedule's cron string from the imported `Definitions`; `deploy/systemd/*` unit file names and each timer's `OnCalendar` value; compose service names and memory limits (`yaml.safe_load`); env var names read in `src/` (`os.environ`, `getenv`), named in `.env.tpl` or interpolated in compose; Terraform `resource "type" "name"` names in `infra/*.tf`. A reverse check fails when a backticked unit file, migration stem or `fire-exposure <command>` in the doc no longer exists. Failure messages name the missing item and the doc section it belongs in.

`AGENTS.md`: replace the stale Status map with a short current-state pointer to `docs/architecture.md`, and remove the stale S01 lines (`scripts/db-up: added by story S01; not present until that merges`, "Once S01 lands"). Do not add runbook links here (story D2 owns them) and do not change the Locked decisions list (story D6 owns it).

## Acceptance Criteria

- [ ] `cmp docs/plans/2026-12-09-technical-docs-design.md <repository root>/.worktrees/feature/technical-docs/docs/plans/2026-12-09-technical-docs-design.md` exits 0 when run before merge.
- [ ] `docs/architecture.md` has exactly these H2 headings in this order: Overview, Hosts, Services, Dagster, Host timers, Database, CLI and config, Paths, Backups, Alerts and publishing, Infra, Rules; the Overview section contains a mermaid block. A test asserts both.
- [ ] `tests/test_architecture_doc.py` checks all eight inventories (CLI, migrations, tables and views, Dagster, systemd, compose, env vars, Terraform) against `docs/architecture.md` and passes.
- [ ] The test file includes a parametrized case per inventory that removes one known item from the doc text in memory and asserts the check reports that item, so no check is vacuous.
- [ ] The reverse check exists and passes: every backticked `*.service`, `*.timer`, migration stem and `fire-exposure <command>` in `docs/architecture.md` exists in the repo.
- [ ] The Dagster section states each schedule's and sensor's on or off state with the date and a link to the ops-log heading it came from.
- [ ] `AGENTS.md` no longer contains `M0 (in progress)`, `not present until that merges` or `Once S01 lands`, and links `docs/architecture.md`; a test asserts this.
- [ ] `docs/walkthroughs/66-architecture.md` has the four walkthrough H2 headings and lists each disagreement found between the code and the 2026-11-20 design doc.
- [ ] No new or changed file contains an em dash; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.

## Implementation Notes

- 2026-12-09T02:29:59.644Z: Touches narrowed from docs/walkthroughs/66-* to the exact file the AC names (likewise 67 to 71 on st-6ad4, st-d91e, st-d96e, st-35a7, st-32a0): the one-segment glob was read as overlapping st-191c's walkthrough 65 and blocked the ready set while st-191c runs in another session.
- 2026-12-09T03:10:48.081Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T03:50:49.731Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T04:30:50.785Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T05:10:52.316Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T05:50:54.041Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T06:30:55.153Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T07:10:56.051Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T07:50:57.414Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T08:30:58.257Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T09:10:59.541Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T09:51:00.924Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T10:31:01.621Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T11:11:02.897Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T11:51:03.975Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T12:31:04.908Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T13:11:05.482Z: Lease heartbeat: st-204e work running in the orchestrator session.
- 2026-12-09T13:51:06.723Z: Lease heartbeat: st-204e work running in the orchestrator session.

## Implementation Plan

# Plan for st-204e: current-state architecture reference and drift test

All work happens in the worktree `.worktrees/st-204e` (branch `story/st-204e`, base 28d39d3). Pointers in the story were verified against the code there. Nothing blocks the story. Two facts to carry:

- The design doc exists only as an uncommitted file at `.worktrees/feature/technical-docs/docs/plans/2026-12-09-technical-docs-design.md`. It must be copied byte for byte to `docs/plans/2026-12-09-technical-docs-design.md` in the story worktree (AC: `cmp` exits 0).
- Walkthrough 65 (st-191c) does not exist in this tree and `docs/ops-log.md` must not be edited here. This story reads the ops log only.

## Verified facts the implementer needs

- CLI: `fire_exposure.cli.build_app()` (Typer; modules in `src/fire_exposure/cli/` each expose `register(app)`; group helper `fire_exposure.cli.group`). Registered commands are check, demo, exposure, fetch, load, hotspots, migrate, offsite-sync, publish, sp-catchup, verify-dea, plus group `ref` with build-heat-mask, fetch-abs, fetch-osm, load-abs, load-osm. Derive the list from the app with `typer.main.get_command(build_app())`, walking `.commands` recursively; do not hardcode.
- Migrations (12): 0001_base, 0801_landing, 1001_hotspot, 1101_run, 1301_abs_reference, 1401_building_version, 1501_building, 1601_exposure_mart, 1701_abs_dwellings, 1801_exposure_history, 3001_verify, 3801_hotspot_brightness. Four schemas meta, core, ref, mart. `mart.exposure_current` is created twice (1601 as VIEW, 1701 as CREATE OR REPLACE VIEW), so dedupe. Strip `--` comments before parsing and check for CREATE statements inside dollar-quoted bodies or dynamic names.
- Dagster (`src/fire_exposure/orchestration/definitions.py`, object `defs`): assets abs_layers, osm_buildings, firms_raw, hotspots, exposure_daily, static_heat_source, site; jobs daily_assets, osm_buildings_job, sp_catchup_assets, verify_dea_job, heat_mask_job, site_job; schedules daily_refresh `17 2 * * *`, osm_monthly `41 3 3 * *`, sp_catchup `23 4 * * 0`, verify_dea_weekly `13 3 * * 1` (all UTC); sensors run_failure_alert (in `orchestration/alerts.py`) and site_after_daily (minimum interval 300 s, default status stopped). Eight asset checks (`orchestration/asset_checks.py`). Resolve names from the `Definitions` object using the installed dagster API (for example `defs.get_repository_def()`); skip internal names starting `__`.
- Compose (`deploy/compose.yaml`): services postgis (mem_limit 2g, cpus 1.0, stop_grace_period 60s), code (6g, 1.5), dagster-webserver (512m, 0.5), dagster-daemon (512m, 0.5). Parse with `yaml.safe_load` (see how `tests/test_deploy_config.py` imports yaml and satisfies mypy).
- systemd (`deploy/systemd/`, 10 files): fire-exposure.service, fire-exposure-alert@.service, and service/timer pairs for backup (`*-*-* 02:30:00`, host local time), logrotate (`daily`), offsite (`Sun *-*-* 05:11:00 UTC`), restore-test (`quarterly`). That is 5 timers, not the design doc's "six units"; record it in the walkthrough.
- Env vars: names appear as module constants (`DATA_ROOT_ENV`, `LOG_ROOT_ENV` in `config.py`; `GIT_SHA_ENV`, `UV_LOCK_SHA256_ENV` in `runlog.py`; `KEY_ENV` in `cli/hotspots.py`; four in `cli/offsite.py`), as `os.environ`/`getenv` calls, as Typer `envvar="FIRE_EXPOSURE_DSN"` options, and as `dg.EnvVar("...")` in `definitions.py`. The test derives them with `ast`: module-level string constants named `*_ENV`, literal arguments of `os.environ.get`, `os.environ[...]`, `os.getenv`, `envvar=` keywords and `EnvVar(...)`. Also add names from `.env.tpl` (8 `NAME=op://...` lines) and `${VAR}` / `${VAR:?...}` in compose text (RELEASE, UID, GID, BIND_ADDR, PG_DATA, POSTGRES_PASSWORD, plus the `.env.tpl` secrets). Group them in the doc by source: 1Password through `.env.tpl`, compose literals, `host.env`, tests (`FIRE_EXPOSURE_TEST_DSN`).
- Terraform (`infra/*.tf`): aws_budgets_budget.cost; aws_cloudfront_origin_access_control.this; aws_cloudfront_cache_policy.latest; aws_cloudfront_distribution.this; aws_iam_user.site_uploader and .backup_uploader; aws_iam_user_policy.site_uploader and .backup_uploader; aws_s3_bucket.site and .backup; aws_s3_bucket_public_access_block.site and .backup; aws_s3_bucket_policy.site; aws_s3_bucket_versioning.backup; aws_s3_bucket_server_side_encryption_configuration.backup; aws_s3_bucket_lifecycle_configuration.backup. Derive with a regex over `resource "type" "name"`; re-check which of these actually exist, since the list above came from a grep of `^resource` over all files. `infra/bootstrap/` holds a separate state that exists only on lux; mention it under Hosts and Infra but do not include it in the inventory unless the test also scans it deliberately.
- Schedule and sensor state: the latest dated reading is `## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` in `docs/ops-log.md` (Dagster bullet in section "Preflight"/"Health after the ship" and the segment B paragraph): daily_refresh RUNNING (next 2026-12-09T02:17Z), osm_monthly RUNNING (next 2027-01-03T03:41Z), sp_catchup STOPPED, verify_dea_weekly STOPPED, run_failure_alert RUNNING, site_after_daily RUNNING. Confirm against the log text before citing (check that no later section changes it; the 2026-12-08 history-rewrite and off-site sections did not read Dagster). Link form: `docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded` (GitHub slug of the heading). Read-only re-check, quoting the remote command: `ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'` and the same with `sensor list` (from the 2026-11-22 first-deploy entry in the ops log, lines near "Check and schedule commands"). The doc records state; it never says what should be on.

## Steps

1. Copy the design doc: `cp` from the feature worktree path to `docs/plans/2026-12-09-technical-docs-design.md`; verify with `cmp`.
2. Write `tests/test_architecture_doc.py` first (red). Contents:
   - Helpers: ROOT from `Path(__file__).resolve().parents[1]`; `DOC = ROOT/"docs"/"architecture.md"`; split the doc into H2 sections; a token matcher `re.compile(r"(?<![\w.-])" + re.escape(item) + r"(?!\w)")` so `ref.building` is not satisfied by `ref.building_current`.
   - Eight inventory functions, each returning list of items with the doc section they belong in: CLI (section "CLI and config"), migrations and tables-and-views (both "Database"; tables from regex over comment-stripped migration SQL, `schema.name` of every `CREATE [OR REPLACE] TABLE|VIEW [IF NOT EXISTS]`, deduped, no run-time partition children like `ref.building_v<N>`), Dagster (assets, jobs, schedules, sensors, plus schedule cron strings; section "Dagster"), systemd (unit file names plus timer OnCalendar; "Host timers"), compose (service names and mem_limit; "Services"), env vars ("CLI and config"), Terraform ("Infra").
   - Paired checks so a value cannot be satisfied by an unrelated mention: schedule name and cron on the same doc line; timer file name and its OnCalendar on the same line; compose service and memory limit on the same line.
   - Each check returns a list of failure strings of the form `missing <kind> <item> (add it to the "<Section>" section of docs/architecture.md)`; the real tests assert the list is empty.
   - Parametrized mutation test, one case per inventory (eight ids): take the first item of the inventory, remove its tokens from the in-memory doc text (for paired checks remove the value token), assert the check reports that item. Also assert each inventory is non-empty so no check is vacuous.
   - Structure test: H2 headings exactly Overview, Hosts, Services, Dagster, Host timers, Database, CLI and config, Paths, Backups, Alerts and publishing, Infra, Rules in that order; the Overview section contains a ```mermaid fenced block.
   - Reverse check: backticked `*.service`/`*.timer` names must exist in `deploy/systemd/`; backticked `\d{4}_[a-z0-9_]+` stems (with optional `.sql`) must exist in the migrations directory; backticked `fire-exposure <command ...>` must resolve to a registered command path (first word a command or group, second word a subcommand when the first is a group; the regex needs a space after `fire-exposure` so `fire-exposure-tf` and `fire-exposure.service` are not matched). A mutation test appends a fake unit, stem and command to the text and asserts all three are reported.
   - Dagster state test: for each schedule and sensor name there is a doc line containing the name, the word RUNNING or STOPPED (any case) or "on"/"off", a `YYYY-MM-DD` date and a link `docs/ops-log.md#<slug>`; each slug matches a `##` or `###` heading in `docs/ops-log.md` (compute the GitHub slug: lowercase, drop punctuation except spaces and hyphens, spaces to hyphens).
   - AGENTS test: `AGENTS.md` contains none of `M0 (in progress)`, `not present until that merges`, `Once S01 lands`, and contains `docs/architecture.md`.
   - Style tests: no em dash (U+2014) in `docs/architecture.md`, the design doc copy and `docs/walkthroughs/66-architecture.md`; the walkthrough has exactly the four H2 headings What changed, Why, How to check, Likely questions in order.
   - Keep everything type-clean for `mypy` and ruff (the repo runs mypy over tests).
3. Write `docs/architecture.md` (green), flat factual prose per `~/Documents/standards/pillars/writing.md`, no em dashes, no IP other than 127.0.0.1, no usernames, home paths, 12-digit numbers or emails. Cite repo paths. H2 sections in the required order, contents per design section 2.1 table. Use tables for services, schedules, timers and CLI commands. Facts to take from the code: Services (image `postgis/postgis:17-3.5` pinned by digest in compose, `fire-exposure:<release>` for the other three; binds; healthchecks; ports bound to `FIRE_EXPOSURE_BIND_ADDR` port 3000); Dagster (`deploy/dagster.yaml`: Postgres run storage in database `dagster`, QueuedRunCoordinator max 2 concurrent runs and one per partition, DefaultRunLauncher; `deploy/workspace.yaml`: gRPC code server `code:4000`; seven assets with partitioning and the DAILY partitions, the eight asset checks, jobs, schedules, sensors, observed state with date and ops-log link and the read-only re-check); Host timers (note backup timer is host local time, Dagster schedules UTC; also list the stack unit and the alert template unit); Database (schemas, tables and views grouped by schema, `ref.building` LIST partitioning with run-time children `ref.building_v<N>`, append-only triggers: read the migrations to confirm which tables have them, migration list with stems); CLI and config (one line per command, `areas.toml`, `profiles.toml`, `checks.toml`, env vars grouped by source); Paths (data root `FIRE_EXPOSURE_DATA_ROOT` layout raw, interim, curated; log root; `releases/` and `current` under the projects directory as `deploy/ship.sh` describes; installed backup scripts per `deploy/backup/install.sh`; PostGIS data directory setting `FIRE_EXPOSURE_PG_DATA` from `host.env`, no value that is a home path); Backups (`deploy/backup/backup.sh` dumps meta, core and mart; `ref` rebuilt; retention 14 daily and 8 weekly from `deploy/backup/prune.py`, verify the numbers there; weekly `offsite-sync`; quarterly restore test); Alerts and publishing (`run_failure_alert` sensor posting to Discord, `fire-exposure-alert@.service` via OnFailure, `site` asset and `site_after_daily`, what is uploaded to S3 and CloudFront invalidation; see `src/fire_exposure/publish/` and `steps.publish_site`); Infra (Terraform at summary level, bootstrap state only on lux); Rules (no-touch windows 01:50Z to 04:30Z and 15:20Z to 16:10Z, ship only main commits via `deploy/ship.sh`, never interrupt a Dagster run, one-shot ops actions, names only for secrets, `ssh luminosity` with LAN fallback when Tailscale is down; confirm each in `AGENTS.md`, `docs/ops-log.md` or the design doc). Run the test until green. Do not describe anything that the code does not do; where the code surprises, describe it as is and list it in your report.
4. Edit `AGENTS.md`: replace the `## Status map` section with a short `## Current state` pointer sentence linking `docs/architecture.md` (no runbook links, D2 owns those); delete the line `- \`scripts/db-up\`: added by story S01; not present until that merges.`; reword the Board conventions line to `The test gate runs db-marked tests, so Colima must be running and \`scripts/db-up\` run before a story is done.` (drops "Once S01 lands"); leave Locked decisions untouched.
5. Write `docs/walkthroughs/66-architecture.md` with H2s What changed, Why, How to check, Likely questions (follow the style of `docs/walkthroughs/64-history-home-paths.md`). Add a list of every disagreement found between the code and `docs/plans/2026-11-20-bushfire-exposure-design.md` (grep that doc and compare): known ones are the code container limit 6g vs 4 GB, modules/jobs/sensor missing from the design, the PostGIS data on the SSD move, the same-id conflict rule, and that the 2026-12-09 design doc says "six systemd units" while `deploy/systemd/` has ten files (five timers); find the rest by reading the design doc. Also record items to file as separate stories (report them in the final message, do not fix behaviour).
6. Gates: `uv run pytest -q tests/test_architecture_doc.py`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing (commit first so the history scan sees the commit); `grep -n $'\xe2\x80\x94'` on new and changed files prints nothing; `cmp` of the design doc exits 0. Colima must be up and `scripts/db-up` run, then one full `uv run pytest -q` (20 to 25 minutes, never two at once). No luminosity contact, no edit to `docs/ops-log.md`.
7. Commit on `story/st-204e`, message ending with the Co-Authored-By line given in the session attribution.

## What each test proves

- Eight inventory tests: every command, migration, table or view, Dagster object and cron, unit file and OnCalendar, compose service and limit, env var and Terraform resource is documented; failure text names the item and the section.
- Eight mutation cases: each check really fails when its item is removed.
- Reverse test and its mutation: stale unit, migration or command mentions in the doc fail.
- Structure test: exact H2 order and mermaid block.
- Dagster state test: each schedule and sensor has state, date and a link to a real ops-log heading.
- AGENTS test: stale lines gone, pointer present.
- Style tests: no em dash, walkthrough headings.
