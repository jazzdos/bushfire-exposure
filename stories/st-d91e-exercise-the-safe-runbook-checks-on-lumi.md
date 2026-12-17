---
id: st-d91e
title: Exercise the safe runbook checks on luminosity and record them
type: chore
epic: st-7287
priority: P2
depends_on: [st-6ad4, st-191c]
touches: [docs/runbooks/ship.md, docs/runbooks/restore-local.md, docs/runbooks/restore-offsite.md, docs/ops-log.md, tests/test_runbooks_exercised_records.py, docs/walkthroughs/68-runbooks-exercised.md]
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
