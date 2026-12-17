# 68 Runbooks exercised

## What changed

No code changed in this story, and nothing ran beyond the recorded checks. What is added or edited:

- `docs/ops-log.md`: the new section `2026-12-17 Runbook checks exercised`. It records the luminosity clock before and after, the no-run check, the `ship.sh --dry-run` of main (exit code 0, 9 planned lines), the four fire-exposure timers with their next ticks, the installed `restore-test.sh` on the newest local dump (PASS for 10 tables, 0 DIFF lines, scratch database gone), a pointer to the st-191c section as the off-site restore evidence, the deviations and the acceptance criteria.
- `docs/runbooks/ship.md`: Last exercised now reads 2026-12-17 and links the new section for the dry run. It still links the real ship of 2026-12-09 and the `deploy/backup/install.sh` run.
- `docs/runbooks/restore-local.md`: Last exercised now reads 2026-12-17 and links the new section for the restore test of Part A. The disaster restore has not been run, and the page says so.
- `docs/runbooks/restore-offsite.md`: unchanged. Its Last exercised already carried the link to the st-191c section, added by that story.
- `tests/test_runbooks_exercised_records.py`: pins the section heading once and in order after the st-191c section of the ops log, the facts in the section, the three Last exercised links, and this file.
- `docs/walkthroughs/68-runbooks-exercised.md`: this file.

## Why

- **Story D3 of epic M8.** The design is `docs/plans/2026-12-09-technical-docs-design.md`, sections 4 and 5. The runbooks of story D2 (see `67-runbooks.md`) say what to do, and this story shows the safe parts working on the real host, so each Last exercised entry rests on a record.
- **A dry run, not a ship.** `deploy/ship.sh --dry-run` prints the planned commands and runs none, so it checks the runbook's command and the sha rule without changing the host. A real ship of main is a separate decision and is not needed to confirm the runbook.
- **No new off-site download.** The restore from the bucket was done and recorded by st-191c on 2026-12-17. A second download would add a bearer credential and a long transfer for no new evidence, so the new section cites the st-191c section instead.
- **One-shot checks.** Each check ran once, inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. Reviewers read the scrubbed readings in the ops-log section and do not repeat a check.

## How to check

```
uv run pytest -q tests/test_runbooks_exercised_records.py tests/test_runbooks.py
```

Expected: every test passes. `tests/test_runbooks.py` also checks that each Last exercised date and ops-log link resolves to an existing heading.

The other gates are the full suite, the lint gate and the two identity scans.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the suite passes, ruff and mypy report no issues, and both scans print nothing.

To read the records, open the `2026-12-17 Runbook checks exercised` section at the end of `docs/ops-log.md`, and the Last exercised section of `docs/runbooks/ship.md` and `docs/runbooks/restore-local.md`. Do not run the checks again: the section holds the readings.

## Likely questions

- **What if a check fails?** The failing scrubbed reading is recorded in the ops log, a bug story is filed with `--discovered-from` this story, the story is parked with the reading, and the runbook keeps its earlier Last exercised entry. Nothing is fixed or retried inside this story. All four checks passed, so this did not happen.
- **Why number 68?** The numbers 66, 67 and 69 are taken by the other D stories (see `67-runbooks.md`), so D3 takes 68.
- **Why is the section dated 2026-12-17?** The date is the UTC date of the luminosity clock when the checks ran, not the date on the machine that ran this story.
- **Why is the dry-run sha not the deployed release?** Main has moved on from the release shipped on 2026-12-09, and a dry run does not ship. The deployed release was read after the checks and is unchanged.
