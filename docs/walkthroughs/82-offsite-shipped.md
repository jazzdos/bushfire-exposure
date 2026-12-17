# 82 Offsite shipped

## What changed

No code changed in this story. The off-site sync of st-6e43 (see `37-offsite.md`) was already on main, and this story shipped it, ran it once for real and restored from the bucket. What is added to the repo:

- `docs/ops-log.md`: the entry `2026-12-17 Off-site sync shipped, first copy confirmed and restored`, with the preflight, the ship, the install, the dry run and both syncs, the bucket check, the restore comparison and the acceptance criteria.
- `docs/walkthroughs/82-offsite-shipped.md`: this file. Number 65 is taken by `65-postal-areas-geojson.md` and 66 to 71 are reserved, hence 82.
- `tests/test_offsite_shipped_records.py`: pins the entry and this file.

What was shipped and run, on 2026-12-09 by the luminosity clock:

- `deploy/ship.sh` shipped main `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece` once, after a clean `--dry-run`, at 04:37Z to 04:38Z. The stack was healthy at that sha 34 s after the end.
- `deploy/backup/install.sh` ran from the new release and installed `fire-exposure-offsite.timer`, `Sun *-*-* 05:11:00 UTC`.
- `fire-exposure offsite-sync --dry-run` said 2858 would be uploaded and 0 present. The first real run uploaded 2858 objects (2856 raw files, the dump `curated/pgdump/2026-12-09.dump` and its sidecar). The second run, started through `fire-exposure-offsite.service`, uploaded 0 and found 2858 present.

What was checked on 2026-12-17:

- The bucket `jazzdos-fire-exposure-backup` holds 2980 objects: the first 2858 plus 122 from the timer's own run on 2026-12-13 (120 new raw files, and the 2026-12-13 dump and sidecar). The 2026-12-09 dump is 31930526 bytes in the bucket, as at upload.
- The 2026-12-09 dump was fetched back and restored into a scratch database with `deploy/backup/restore-test.sh`. Its sha256 equals the one recorded at upload, and the result was `PASS` for 10 tables with 0 DIFF lines. The scratch database and the download were removed and the bucket did not change.

## Why

- **A follow-up story.** `deploy/ship.sh` ships only commits on main, so st-6e43 could not ship its own luminosity part. This story is the ship, the install, the first copy and the restore.
- **Restore read path A.** The backup uploader can only put and list, by design, so it cannot download. Jarrod chose option A on 2026-12-09 and reconfirmed it on 2026-12-16: use the existing operator profile `fire-exposure-tf` on lux for a one-off read after a head-object check. Option B was a new read-only user and key created by hand, which adds a long-lived credential and a human step. Option C was to compare only the bucket listing, which restores nothing and does not show that the copy is usable.
- **Presigned URL over stdin.** A presigned URL is a bearer credential for 900 s. It was made on lux and handed to curl on luminosity over ssh stdin, so it was never printed, logged or saved, and the download ran on luminosity, which holds the data and the scratch database, not on lux.
- **One-shot ops steps.** Each step ran once: one ship, one install, one dry run, two syncs, one download of the dump and one of its sidecar, one restore. Nothing was repeated to look better, and no later step compensated for an earlier one.
- **The restored dump is the first copy.** Its size and sha256 were recorded at upload, so the comparison is against known values. Newer dumps in the bucket from the weekly run were listed only.

## How to check

```
uv run pytest -q tests/test_offsite_shipped_records.py
```

Expected: every test passes, with no failures.

The db tests need the test server, so run `scripts/db-up` first for the full gates.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the whole suite passes, ruff reports all checks passed and all files formatted, mypy reports no issues, and both scans print nothing.

The live checks are read-only.

```
ssh luminosity 'systemctl --user list-timers'
```

Expected: a line for `fire-exposure-offsite.timer` with its next tick on a Sunday at 05:11 UTC (16:11 in the host zone, AEDT).

```
aws s3api list-objects-v2 --bucket jazzdos-fire-exposure-backup --profile fire-exposure-tf --query 'length(Contents)'
```

Expected: 2980 or more. The count grows each Sunday as the weekly run adds files, so a lower count would be a problem. The profile needs a valid session on lux first.

## Likely questions

- **Why can the uploader not download?** Its policy in `infra/iam.tf` allows only `s3:PutObject` and `s3:ListBucket`. A leaked key then cannot read the data or delete a key. The price is that a restore needs another credential, which is why option A was used for one run.
- **When does the weekly timer next fire?** Sunday 2026-12-20 at 05:11 UTC, then every Sunday. `Persistent=true` runs a missed tick when the host is back.
- **How do I roll back?** Repoint `current` to the previous release directory (`releases/b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3`) and restart `fire-exposure.service`, or ship an earlier main commit with `deploy/ship.sh`, outside the no-action windows and with no run in progress. The runbook is `docs/runbooks/rollback.md`. No rollback was needed.
- **What happens to an unchanged key?** Nothing. Presence is checked by key only, so a key already in the bucket is skipped without a comparison. That is why the second run uploaded 0.
- **Why is the bucket only ever grown?** The sync has no delete call and the uploader has no delete permission. Versioning and the 90 day noncurrent rule handle retention, so the local prune of old dumps never removes anything from the bucket. This is ADR 0009.
- **Where are the readings?** The scrubbed readings are in the story worktree's git directory, outside tracked files. The record is in `docs/ops-log.md`, and the restore steps for a real loss are in `docs/runbooks/restore-offsite.md`.
