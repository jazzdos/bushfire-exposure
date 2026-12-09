---
id: st-6ad4
title: Write the eight operator runbooks and their structure test
type: chore
epic: st-7287
priority: P2
depends_on: [st-204e]
touches: [AGENTS.md, docs/architecture.md, docs/runbooks/alerts.md, docs/runbooks/failed-partition.md, docs/runbooks/move-data-dir.md, docs/runbooks/restore-local.md, docs/runbooks/restore-offsite.md, docs/runbooks/rollback.md, docs/runbooks/rotate-key.md, docs/runbooks/ship.md, docs/walkthroughs/67-runbooks.md, stories/st-6ad4-write-the-eight-operator-runbooks-and-th.md, tests/test_architecture_doc.py, tests/test_runbooks.py]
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

## Implementation Plan

## Verified state of the worktree (story branch `story/st-6ad4`, based on main 19b54ab)

- `docs/runbooks/` does not exist. `docs/architecture.md` (12 H2 sections, last is `Rules`), `tests/test_architecture_doc.py` (pins the 12 headings in its `HEADINGS` constant), `docs/plans/2026-12-09-technical-docs-design.md`, `docs/walkthroughs/66-architecture.md`, ADRs 0005 to 0009 and `docs/walkthroughs/70-adrs.md` are all on main. Walkthrough 67 is free.
- Every `deploy/` and `scripts/` file the runbooks need exists: `deploy/ship.sh`, `deploy/backup/{install.sh,backup.sh,restore-test.sh,lib.sh,discord-post.sh,prune.py,row-counts.sql}`, `deploy/systemd/*` (ten units), `deploy/compose.yaml`, `deploy/dagster.yaml`, `scripts/{db-up,scan-identity,scan-history}`, `.env.tpl`, `infra/iam.tf`. Registered CLI commands include `migrate`, `offsite-sync`, `hotspots`, `fetch`, `load`, `check`, `exposure`, `ref ...`. `tests/test_architecture_doc.py` already exports reusable helpers (`command_paths`, `group_names`, `github_slug`, `sections`, `token`); sibling-module imports between tests are an existing pattern (for example `from test_orchestration import ...`), and mypy covers only `src` and `scripts`.
- ops-log headings that exist (all H2 or H3, so valid link targets): `2026-11-22 Nightly backups and restore test`, `2026-11-22 First deploy to luminosity`, `2026-11-28 Shipped main for the OSM fallback`, `2026-12-04 Verification ships for the PostGIS clean restart`, `2026-12-05 PostGIS data directory moved to the root SSD` (with H3 `Ship of main with the host env file`, `Move`, `Rollback and removal of the old directory`), `2026-12-07 Old PostGIS data directory removed from the USB disk` (H3 `Rollback and recovery`), `2026-12-07 Daily hotspots failure for partition 2026-12-04`, `2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded`, `2026-12-08 History rewritten to remove home paths` (H3 `Old-to-new commit ids`, `Releases on luminosity`), `2026-12-08 Off-site sync added, not yet shipped` (H3 `Restore credential gap`).
- No ops-log record exists of: a rollback being run (2026-12-08 hotspots section says "None was needed and none was run"), a real Discord alert being triaged, a key rotation, a restore from the bucket, or a disaster restore into the live database. So `rollback.md`, `alerts.md`, `rotate-key.md` and `restore-offsite.md` read `not yet exercised`. Dated: `ship.md` 2026-12-07, `restore-local.md` 2026-11-22, `failed-partition.md` 2026-12-08, `move-data-dir.md` 2026-12-07.
- st-191c records are not on main, so nothing is described as an off-site copy that was run or restored.

## Disagreements and surprises (go into walkthrough 67; none is fixed here)

1. Rollback. The story and the design say repoint `current` and restart. Walkthrough 24b says run `deploy/ship.sh <older main sha>`. The 2026-12-08 history-rewrite ops-log section ("Releases on luminosity") says a rollback uses `deploy/ship.sh` with the post-rewrite id and that repointing `current` alone is not enough because it does not reinstall the units or restart the service. The code: `deploy/systemd/fire-exposure.service` takes `WorkingDirectory=.../current` and derives `FIRE_EXPOSURE_RELEASE` from `basename "$(pwd -P)"`, so repoint plus `systemctl --user restart fire-exposure.service` does run the older image, but leaves the newer unit files installed. `rollback.md` gives the repoint-and-restart path first, as the story specifies, and the `ship.sh` path with the post-rewrite id as the alternative, with the ops-log reasoning. Neither is exercised. File as a possible follow-up: no single recorded rollback procedure.
2. Walkthrough 22 describes a `kuma_heartbeat` sensor; the code and `docs/architecture.md` have only `run_failure_alert` and `site_after_daily` (Kuma removed, walkthroughs 39). `alerts.md` follows the code.
3. Walkthrough 26 says the off-site copy does not exist; ADR 0009 and `deploy/systemd/fire-exposure-offsite.*` show it now exists in the code, unshipped as of the 2026-12-08 ops-log section. `restore-offsite.md` follows ADR 0009 and says `not yet exercised`.
4. Older ops-log entries (2026-11-28) use a narrower window (02:10Z to 04:00Z); the current rule in `docs/architecture.md` Rules, `docs/walkthroughs/55-postgis-data-on-ssd.md` and the 2026-12-08 ship is: never act 01:50Z to 04:30Z or 15:20Z to 16:10Z; ship from 04:30Z to 15:00Z. Runbooks use the current rule.
5. Surprise, not fixed: there is no script or recorded procedure for a disaster restore into the live database. `restore-local.md` derives it from `deploy/backup/restore-test.sh` (`pg_restore --no-owner --no-privileges`, tolerated `ref` errors) and the 2026-12-07 "Rollback and recovery" section, and labels it not yet exercised. Also: the dump excludes `ref` and the `dagster` database. File a story if a scripted live restore is wanted.
6. Release directories and images on luminosity keep pre-rewrite sha names; `ship.sh` refuses a sha not on main, so a pre-rewrite release can only be reached by repointing `current`, never by `ship.sh` with its old id.

## Plan

Test-first. Batch 1 writes `tests/test_runbooks.py` and proves it fails for the right reasons (no runbooks yet). Batch 2 writes the eight runbooks (two parallel tasks, disjoint files). Batch 3 adds the Runbooks sections to `docs/architecture.md` and `AGENTS.md`, updates the D1 heading test, writes walkthrough 67 and runs the full gates once.

1. `tests/test_runbooks.py` (no database, no network). Constants: `ROOT`, `RUNBOOKS = docs/runbooks`, `OPS_LOG`, `ARCH`, `AGENTS`; `EXPECTED_FILES` (the eight names); `HEADINGS = (When to use, Before you start, Steps, Check it worked, Undo, Last exercised)`. Import `command_paths`, `group_names`, `github_slug` from `test_architecture_doc`. Add an ops-log slug helper that gives GitHub's duplicate suffixes (`-1`, `-2`) for repeated headings such as `Acceptance criteria`. Tests:
   - `test_directory_holds_exactly_the_eight_runbooks`: `sorted(p.name for p in RUNBOOKS.iterdir())` equals the eight names. Proves no extra or missing file.
   - Parametrised over the eight files, with fenced code blocks ignored when finding headings: `test_h2_headings_in_order` (exactly the six, in order, nothing else at H2); `test_last_exercised_rule`; `test_every_link_resolves` (every relative markdown link target exists relative to the runbook; any link whose path ends `ops-log.md` must resolve to `docs/ops-log.md` and carry a `#slug` in the computed slug set); `test_cited_repo_paths_exist`; `test_cited_cli_commands_exist`; `test_identity_and_style_rules`; `test_ssh_luminosity_quotes_the_remote_command`.
   - Last exercised rule: the stripped section body is either exactly `not yet exercised`, or it contains a `YYYY-MM-DD` date, at least one markdown link to an existing `docs/ops-log.md` heading, and does not contain the phrase `not yet exercised` (case-sensitive). `restore-offsite.md` and `rotate-key.md` are pinned to the exact phrase by a separate test (the story's AC).
   - Cited paths: in backticked spans and fenced code lines, every match of `(?<![\w./<>$-])(?:deploy|scripts)/[\w./@-]+` (trailing `.`, `,`, `:` stripped) exists under `ROOT` (file or directory). Paths reached through `$RELEASE/deploy/...` or `releases/<sha>/deploy/...` do not count, hence the lookbehind.
   - Cited commands: in backticked spans and fenced code lines, every `fire-exposure <word>[ <word>]` match (regex `(?<![\w./-])(?<!-p )fire-exposure ([a-z][a-z-]*)(?: ([a-z][a-z-]*))?`) has a first word that is a top-level command of the registered app, and when that word is a group (`group_names()`), a second word naming a registered leaf. `fire-exposure-tf`, `fire-exposure.service`, `-p fire-exposure exec` and `fire-exposure-alert@.service` must not match.
   - Style: no em dash (U+2014), no IPv4 other than `127.0.0.1` (`\b\d{1,3}(?:\.\d{1,3}){3}\b`), no 12-digit number (`\b\d{12}\b`), no home path (`/Users/<x>` or `/home/<x>`), no email (`[\w.+-]+@[\w-]+(?:\.[\w-]+)+`, which does not match `fire-exposure-alert@.service`). Apply to every file in `docs/runbooks/` and to `docs/walkthroughs/67-runbooks.md`.
   - ssh rule: every occurrence of `ssh luminosity` (not `ssh luminosity.local`) is followed by whitespace and then a `'` or `"`.
   - Linking: `test_architecture_doc_links_every_runbook` and `test_agents_md_links_every_runbook`: each file must contain, outside code fences, a markdown link whose resolved target is each of the eight runbook files, so an unlinked runbook fails and the message names it. Also `test_architecture_doc_has_a_runbooks_section` (the `Runbooks` H2 exists and holds the links).
   - Walkthrough: `docs/walkthroughs/67-runbooks.md` exists, H2 headings are exactly What changed, Why, How to check, Likely questions.
   - Mutation tests on the helpers using small in-memory samples (not the real files): a runbook missing a heading, a swapped heading order, a Last exercised with a date and no link, a link to a missing ops-log slug, `ssh luminosity date` unquoted, `fire-exposure bogus`, `fire-exposure ref bogus`, a missing `deploy/` path, an email, an IP, a 12-digit number and an unlinked runbook each produce a failure. This proves each rule can fail. To make these testable, write each rule as a pure function taking text and returning a list of failure strings, and have the real-file tests assert the list is empty.
2. Runbooks, `docs/runbooks/*.md`. Each starts with an H1 title, then the six H2 headings in order. Facts come from the records named in each task prompt; every procedure that contacts luminosity states the window (never 01:50Z to 04:30Z or 15:20Z to 16:10Z; ship and risky work from 04:30Z to 15:00Z; read the clock with `ssh luminosity 'date -u'`), no Dagster run in progress, never interrupt a run, one-shot actions recorded in `docs/ops-log.md`. Secrets by field name only (`FIRMS_MAP_KEY`, `BACKUP_AWS_ACCESS_KEY_ID`, `DISCORD_WEBHOOK_URL` and so on), never values. No bucket-owner account id. Writing follows `pillars/writing.md`: flat prose, no em dash.
3. `docs/architecture.md`: add a last H2 `Runbooks` (after `Rules`) with a bulleted list of the eight links (relative `runbooks/<file>.md`) and a one-line description each. Update `HEADINGS` in `tests/test_architecture_doc.py` to append `"Runbooks"`; the `Overview`-diagram and inventory tests are unaffected.
4. `AGENTS.md`: add a `## Runbooks` section (after `Current state`) listing the eight links as `docs/runbooks/<file>.md`.
5. `docs/walkthroughs/67-runbooks.md` with the four H2 headings, listing the disagreements above under What changed or Why, and the checks under How to check.
6. Final verification, once: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history` (both must print nothing). Do not touch `README.md` (D6) or anything on luminosity.

## Implementation Notes

- 2026-12-09T18:27:43.833Z: Lease heartbeat: st-6ad4 work running in the orchestrator session.
- 2026-12-09T19:07:44.470Z: Lease heartbeat: st-6ad4 work running in the orchestrator session.
- 2026-12-09T19:47:44.980Z: Lease heartbeat: st-6ad4 work running in the orchestrator session.
- 2026-12-09T20:25:17.243Z: Committed 8a1d926 on story/st-6ad4 (one commit; build agents had committed 337748d and 8906aed against the never-commit rule, both folded in by soft reset). Build verification: pytest 1683 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. Filed st-fbdf for the live-database restore gap. Walkthrough 67 lists six disagreements, including the rollback procedure (repoint current vs ship.sh) for the walkthrough with Jarrod.
- 2026-12-09T20:27:46.135Z: Lease heartbeat: st-6ad4 work running in the orchestrator session.
- 2026-12-09T21:07:46.767Z: Lease heartbeat: st-6ad4 work running in the orchestrator session.
