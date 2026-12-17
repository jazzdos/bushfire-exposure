---
id: st-d91e
title: Exercise the safe runbook checks on luminosity and record them
type: chore
epic: st-7287
priority: P2
depends_on: [st-6ad4, st-191c]
touches: [docs/ops-log.md, docs/runbooks/restore-local.md, docs/runbooks/ship.md, docs/walkthroughs/68-runbooks-exercised.md, tests/test_runbooks_exercised_records.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-17
---
# Exercise the safe runbook checks on luminosity and record them

## Description

Story D3 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` sections 4 and 5. Runs after D2 (the runbooks exist) and st-191c (the off-site restore was performed and recorded).

Perform each read-only or scratch-only check once on luminosity, inside 04:30Z to 15:00Z by the luminosity clock (`ssh luminosity 'date -u'`), never from 01:50Z to 04:30Z or 15:20Z to 16:10Z, and only when no Dagster run is in progress (STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING). Never interrupt a run. Reviewers and fixers never repeat a check; they read the scrubbed readings.

1. `deploy/ship.sh --dry-run <40-character sha of main at the time>`: record exit code and planned line count. Nothing is shipped.
2. `systemctl --user list-timers --all` on luminosity: record the fire-exposure timers and their next ticks.
3. The installed `restore-test.sh` on the newest local dump (as `docs/runbooks/restore-local.md` describes), not within 30 minutes of the backup timer and not while the backup, restore-test or offsite unit is active. Record the PASS or FAIL line, tables compared and DIFF count; the scratch database must be gone afterwards.
4. No new download for the off-site restore: cite the st-191c ops-log section as its evidence.

Then update Last exercised in `docs/runbooks/ship.md` and `docs/runbooks/restore-local.md` (date plus a link to the new ops-log section) and in `docs/runbooks/restore-offsite.md` (date plus a link to the st-191c section), and append an ops-log section `## <date> Runbook checks exercised`.

If a check fails (`ship.sh --dry-run` non-zero, `restore-test.sh` FAIL), do not fix or retry it: record the scrubbed reading in the ops log, file a bug story with `--discovered-from` this story, keep the runbook's earlier Last exercised entry, and park this story with the reading.

Never print, log or save AWS keys, MAP_KEY, FIRE_EXPOSURE_DSN, POSTGRES_PASSWORD, the op token or any container environment. No manual partition or site run, no CloudFront invalidation, no change to the backup bucket.

## Acceptance Criteria

- [ ] `docs/ops-log.md` has exactly one new section `## <date> Runbook checks exercised` after the existing last section, recording the luminosity clock times, the no-run check, the `ship.sh --dry-run` sha, exit code 0 and line count, the four fire-exposure timer names with next ticks, and the restore-test PASS line with tables compared and 0 DIFF lines.
- [ ] `docs/runbooks/ship.md` and `docs/runbooks/restore-local.md` Last exercised sections carry that date and link that section; `docs/runbooks/restore-offsite.md` Last exercised links the st-191c ops-log section.
- [ ] `tests/test_runbooks_exercised_records.py` pins the section heading once and in order, the facts listed above, and the three Last exercised links, and passes.
- [ ] `docs/walkthroughs/68-runbooks-exercised.md` has the four walkthrough H2 headings.
- [ ] `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.

## Implementation Notes

- 2026-12-17T05:20:58.181Z: From st-191c (2026-12-17): docs/runbooks/restore-offsite.md Last exercised already links the st-191c ops-log section '2026-12-17 Off-site sync shipped, first copy confirmed and restored', and tests/test_runbooks.py no longer pins restore-offsite.md as not exercised. Check item 4 and the restore-offsite part of acceptance criterion 2 against main; they may need no change. The section heading is dated 2026-12-17, the day of the restore.

## Implementation Plan

## Verified against the worktree (.worktrees/st-d91e, main at a2ed9b2)

- st-191c has merged. `docs/ops-log.md` last section is `## 2026-12-17 Off-site sync shipped, first copy confirmed and restored` (slug `2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored`). `docs/runbooks/restore-offsite.md` Last exercised already reads `2026-12-17.` and links that section, and `tests/test_runbooks.py` pins only `rotate-key.md` as not exercised. So check 4 and the restore-offsite part of criterion 2 need NO file change; the new records test only pins the existing link.
- `docs/runbooks/ship.md` Last exercised is 2026-12-07 (links `2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded`); `docs/runbooks/restore-local.md` Last exercised is 2026-11-22 (links `2026-11-22-nightly-backups-and-restore-test`, and says the disaster restore (Part B) has not been run). Both need updating. `tests/test_runbooks.py::check_last_exercised` requires a YYYY-MM-DD date plus a link to an existing ops-log heading slug, and `test_runbook_links_resolve` checks the slug, so the ops-log section must be added in the same commit as the runbook links.
- Walkthrough number 68 is free (66, 67, 69 exist; 82 is the latest). No `tests/test_runbooks_exercised_records.py` exists yet.
- `deploy/ship.sh --dry-run <sha>` runs locally, prints the ssh commands and runs none (ship.md says 9 commands as of 2026-12-05). `restore-test.sh` with no argument restores the newest dump that has a sidecar (installed at `~/.local/lib/fire-exposure/backup/restore-test.sh` on luminosity), prints per-table rows, a `restore-test: inventory ...` line and a final `restore-test: PASS dump <name>, basis sidecar, <N> tables` line, and drops `exposure_restore_test` on exit.
- Pattern to copy: `tests/test_offsite_shipped_records.py` and `docs/walkthroughs/82-offsite-shipped.md`.

## Steps

### Batch 1, task A: luminosity checks (live, one-shot, read-only or scratch-only)

Nothing is committed in this task. Readings go to a scratch file outside the repo (scratchpad), scrubbed. Follow every luminosity rule: windows 04:30Z to 15:00Z only, never 01:50Z to 04:30Z or 15:20Z to 16:10Z, no Dagster run in progress, no retry, never print secrets or a container environment.

1. `ssh luminosity 'date -u'`. Proceed only if the time is 04:30Z to 15:00Z. If outside the window, stop and return needsHumanInput (do not run any check).
2. No-run check: read-only Dagster GraphQL query through the dagster-webserver container (as the 2026-12-07 and 2026-12-17 ops-log sections did), asking for runs with status STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING. Proceed only if the count is 0. Record the count and the clock.
3. `ssh luminosity 'systemctl --user list-timers --all'`: record the four fire-exposure timers (`fire-exposure-backup.timer`, `fire-exposure-logrotate.timer`, `fire-exposure-offsite.timer`, `fire-exposure-restore-test.timer`) and their next ticks (AEDT as printed plus UTC). Confirm none is within 30 minutes of now, and that backup, restore-test and offsite services are inactive (`systemctl --user is-active` on each service). If any is active or a timer is due within 30 minutes, wait or park; do not run step 5.
4. Ship dry run, from the worktree: `sha=$(git rev-parse main)` (40 chars, record it), then `deploy/ship.sh --dry-run "$sha" > <scratch>/dry.txt 2>&1; echo $?`. Record the exit code and `wc -l` of the output. Scan the output for secrets (names only; it should print the ssh commands, not values). Nothing is shipped. If the exit code is non-zero: do NOT retry or fix; go to the failure path below.
5. Restore test, once: `ssh luminosity '~/.local/lib/fire-exposure/backup/restore-test.sh'` (no argument, newest dump with sidecar). Capture stdout and stderr to the scratch file. Record: dump name, the final `restore-test: PASS dump ..., basis sidecar, <N> tables` line, tables compared, number of DIFF lines (must be 0), the inventory line, the number of tolerated `pg_restore` errors, start and end clock, and that every row printed OK. Then confirm the scratch database is gone: `ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -Atc "select count(*) from pg_database where datname = \$\$exposure_restore_test\$\$"'` must print 0. If the script prints FAIL: do NOT retry or fix; go to the failure path.
6. `ssh luminosity 'date -u'` again for the end clock (must still be before 15:00Z).
7. Never run a partition or site run, a CloudFront invalidation, any bucket change or the off-site download (check 4 is the st-191c evidence).

Failure path (ship.sh --dry-run non-zero or restore-test.sh FAIL): do not run later destructive steps, do not edit the two runbooks' Last exercised. Append the ops-log section `## <date> Runbook checks exercised` with the scrubbed reading only, add the walkthrough and records test for what was recorded; the orchestrator files a bug story with --discovered-from st-d91e and parks st-d91e with the reading. Do not mark the story done.

### Batch 2, task B: record the readings (TDD, no luminosity contact)

Let `<date>` be the UTC date of the luminosity clock when the checks ran. The ops-log slug is `<date>-runbook-checks-exercised`.

1. Write `tests/test_runbooks_exercised_records.py` FIRST (red), modelled on `tests/test_offsite_shipped_records.py` (same `_ops_log_section`, `_assert_identity_safe`, FORBIDDEN_STRINGS, LEAK_MARKERS, runtime-built home prefixes). It pins:
   - `HEADING = "## <date> Runbook checks exercised"` occurs exactly once, and its index is greater than that of `## 2026-12-17 Off-site sync shipped, first copy confirmed and restored` (so it is after the existing last section; also assert it is the last `## ` heading in the file).
   - Section needles: the 40-character main sha, `ship.sh --dry-run`, `exit code 0`, the planned line count text exactly as written, `systemctl --user list-timers`, the four timer names, the luminosity clock times (start and end), the no-run statuses text (`STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING` and `0 runs`), `restore-test.sh`, the exact PASS line `restore-test: PASS dump <name>, basis sidecar, <N> tables`, `0 DIFF`, scratch database gone (`0 rows in pg_database`), `st-191c` citation with a link or the section name for the off-site restore, `no manual`, a `### Acceptance criteria` subsection.
   - Last exercised: parse `docs/runbooks/ship.md` and `docs/runbooks/restore-local.md` Last exercised bodies, each contains `<date>` and `../ops-log.md#<date>-runbook-checks-exercised`; `restore-offsite.md` Last exercised contains `../ops-log.md#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored`.
   - Walkthrough `docs/walkthroughs/68-runbooks-exercised.md`: starts with `# 68 Runbooks exercised`, its H2 headings equal exactly `## What changed`, `## Why`, `## How to check`, `## Likely questions`; needles `docs/ops-log.md`, `docs/runbooks/ship.md`, `docs/runbooks/restore-local.md`, `docs/runbooks/restore-offsite.md`, `tests/test_runbooks_exercised_records.py`, `67-runbooks.md`.
   - Section and walkthrough are identity safe (no em dash, no 12-digit number, no IP other than 127.0.0.1, no home path, no `@`, no AKIA, no forbidden secret strings, no presigned-URL markers).
   Run `uv run pytest -q tests/test_runbooks_exercised_records.py` and watch it fail.
2. Append to the END of `docs/ops-log.md` the section `## <date> Runbook checks exercised` (flat factual prose, no em dashes, bold-label bullets like the neighbouring sections). Subsections: intro (story st-d91e, epic M8 story D3, nothing shipped, names only for secrets), `### Preconditions` (luminosity clock before and after, inside the window, the no-run query result with the five statuses and 0 runs, no timer within 30 minutes, backup/restore-test/offsite services inactive), `### ship.sh dry run` (sha, exit 0, planned line count, nothing shipped), `### Timers` (the four timers with next ticks in AEDT and UTC), `### Restore test` (dump name, run window, final PASS line, tables compared with counts if short, 0 DIFF lines, tolerated `ref` errors, inventory line, scratch database gone with 0 rows in pg_database), `### Off-site restore` (not repeated, evidence is the st-191c section, linked), `### Deviations and observations`, `### Acceptance criteria` (numbered, each Met with evidence, the same style as the st-191c section). State "no manual partition or site run, no CloudFront invalidation, no change to the backup bucket".
3. Edit Last exercised:
   - `docs/runbooks/ship.md`: `<date>. The dry run (exit 0, <N> lines) is in [Runbook checks exercised](../ops-log.md#<date>-runbook-checks-exercised). The last real ship was 2026-12-17 ...` keeping the earlier real-ship link (the 2026-12-17 ship section is also valid evidence) so the entry stays truthful: the new check is a dry run, not a ship.
   - `docs/runbooks/restore-local.md`: `<date>, see [Runbook checks exercised](../ops-log.md#<date>-runbook-checks-exercised). That is the restore test of Part A on the newest local dump. The disaster restore has not been run.` Keep the 2026-11-22 link as the earlier record if wished.
   - `docs/runbooks/restore-offsite.md`: verify it already links the st-191c section (it does); change nothing unless that has changed on main.
4. Write `docs/walkthroughs/68-runbooks-exercised.md` with H1 `# 68 Runbooks exercised` and exactly the four H2s (What changed: the ops-log section, the two runbook Last exercised edits, the test, this file, no code change, no luminosity change; Why: D3 of epic M8, design `docs/plans/2026-12-09-technical-docs-design.md` sections 4 and 5, one-shot checks, restore-offsite already recorded by st-191c; How to check: `uv run pytest -q tests/test_runbooks_exercised_records.py tests/test_runbooks.py`, reviewers read the scrubbed readings and never repeat a check; Likely questions: why a dry run and not a ship, why no new off-site download, what if a check fails, why walkthrough 68). Do not edit walkthrough 67 or any older record.
5. Gates, from the worktree: `uv run pytest -q tests/test_runbooks_exercised_records.py tests/test_runbooks.py`, then `scripts/db-up` and `uv run pytest -q`, then `uv run ruff check && uv run ruff format --check && uv run mypy`, then `scripts/scan-identity` and `scripts/scan-identity --history` (both must print nothing). Fix only the new files if a gate fails. The build runner runs the full suite once at the end; the orchestrator commits.

## What the tests prove

- `tests/test_runbooks_exercised_records.py`: the ops-log section exists once, is last, and carries the sha, exit 0, line count, four timer names with ticks, clock times, no-run check and the restore PASS line with tables compared and 0 DIFF; the ship and restore-local Last exercised entries carry the date and link the new section; restore-offsite links the st-191c section; walkthrough 68 has the four headings; the new text leaks nothing identifying or secret.
- Existing `tests/test_runbooks.py` proves the edited Last exercised sections still hold a date and an existing ops-log slug, so the heading text and slug must match the links exactly.
