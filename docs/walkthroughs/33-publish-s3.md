# 33 Publish to S3

## What changed

After each daily run, the site that `fire-exposure publish` writes (story 31) is now copied to the S3 bucket that CloudFront serves (story 32). The files and what each adds:

- `src/fire_exposure/s3.py` is a thin boto3 client. `BotoStore` is built from an explicit key id, secret and region and never reads the default AWS credential chain or a profile. `sync_tree` makes the bucket match a local directory: it uploads files whose MD5 differs from the object's ETag, sets a content type and a per-path `Cache-Control` on each upload, then deletes keys that are no longer in the tree. `invalidate` creates one CloudFront invalidation for `/index.html`, `/status.*`, `/data/*_latest.*` and `/data/postal_areas.geojson`.
- `src/fire_exposure/orchestration/steps.py` adds `publish_site`. It writes the site to a temporary directory, syncs it, invalidates, removes the directory and returns the counts and the latest date.
- `src/fire_exposure/orchestration/resources.py` adds the `Site` resource: bucket, distribution id, region, key id and secret, each read from an environment variable.
- `src/fire_exposure/orchestration/definitions.py` adds the unpartitioned asset `site`, the job `site_job`, the `fire_exposure/tick_date` tag on the `daily_refresh` run requests, and the sensor `site_after_daily`. The sensor polls the `daily_refresh` runs. When the newest tick has at least 5 distinct partitions and every run has finished (success, failure or canceled), it requests one `site` run with run key `site:<tick date>` and stores that date as its cursor. It ships stopped.
- `.env.tpl` now holds six `op://` references. The two new ones are `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`.
- `deploy/compose.yaml` passes those two secrets to the `code` service only, with the non-secret literals `FIRE_EXPOSURE_SITE_BUCKET`, `FIRE_EXPOSURE_SITE_DISTRIBUTION_ID` and `FIRE_EXPOSURE_SITE_REGION`.
- `pyproject.toml` and `uv.lock` add `boto3` and, for the dev group, `boto3-stubs`.
- `docs/ops-log.md` has the section `## 2026-12-06 H4: S3 and CloudFront applied`, the record of human step H4 (the resources and their names, the keys' vault fields, the post-apply checks).
- `docs/handoffs/2026-12-standards-inventory-site.patch` is a `git format-patch` file for the standards repo. It updates the `fire-exposure` row in `inventory/projects.md` and adds a `CHANGELOG.md` entry. Jarrod applies it at merge; nothing in `~/Documents/standards` was changed.
- Tests: `tests/test_s3.py`, `tests/test_site_orchestration.py`, `tests/test_site_records.py`, `tests/test_site_walkthrough.py`, and additions to `tests/test_deploy_config.py`, `tests/test_orchestration.py` and `tests/test_orchestration_checks.py`.
- `docs/walkthroughs/33-publish-s3.md` is this note.

Every test uses a fake store. Nothing in this story uploaded to the real bucket or invalidated the real distribution.

## Why

- **Explicit credentials, SITE_ names.** The variables are `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`. They are not the `AWS_ACCESS_KEY_ID` names that boto3's default chain reads. The later backup story (st-6e43) adds a second key for a different bucket, and a default chain could pick up the wrong one. With explicit arguments the site code can only ever use the site key, and the backup key can only be used by code that names it.
- **One run per day, from a sensor.** `daily_refresh` requests five runs, one per partition. A site run per partition would publish five times, four of them from a mart that is still being updated. The sensor waits for the whole tick and requests one run.
- **The tick tag.** All five runs of a tick share `fire_exposure/tick_date`. The sensor groups runs by it, so it can tell which runs belong to one tick and whether any is still queued or running. The tag is also the sensor's run key and cursor, so a tick is requested once.
- **Cache times.** `index.html`, `status.*` and the `_latest` files change every day and are invalidated after each publish, so they carry `max-age=60`. If an invalidation fails, a stale copy ages out in a minute. The CSV files under `data/history/` are dated and no page links to them. Recent ones do change, because `daily_refresh` recomputes the last five dates on every tick and `sp_catchup` recomputes older dates, so a publish can rewrite them. They carry `max-age=3600` and are not invalidated, which means a direct download can lag by up to an hour. That lag is accepted.
- **Sync refuses an empty tree.** A sync makes the bucket match the directory, so an empty directory would delete the whole site. `sync_tree` raises `SyncError` before any store call if the tree is empty or has no `index.html`. It also resolves the headers for every file first, so an unexpected file stops the sync before anything is uploaded.
- **Uploads, then deletes, then invalidation.** Pages that link to new files never point at files that are not there yet, because the new files are uploaded first. Stale keys are removed only after every upload has succeeded. The invalidation comes last so a failed sync never invalidates. The invalidation reference is the Dagster run id, so a retry of the same run cannot create a second one.
- **The sensor ships stopped.** The first real upload should be one Jarrod has watched. Starting the sensor is part of the follow-up check below.

## How to check

The gates:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
git diff main -- . ':!uv.lock' | grep -E '^\+.*[0-9]{12}'
```

The last two must print nothing. The last one checks only the lines this story adds, because older files hold 12-digit runs that are not account ids (sha256 digests, WKT coordinates). The tests that cover the sensor are in `tests/test_site_orchestration.py`: `test_complete_tick_yields_one_request_for_site_job`, `test_unfinished_run_blocks_the_tick`, `test_four_distinct_partitions_is_not_a_complete_tick`, `test_tick_is_not_requested_twice`, `test_later_complete_tick_after_cursor_is_requested`, `test_newest_complete_tick_wins_and_only_one_is_requested` and `test_canceled_run_counts_as_finished`. The sync rules are in `tests/test_s3.py`, including `test_empty_or_indexless_tree_is_refused_before_any_call` and `test_uploads_precede_deletes`.

The bucket is private. An unauthenticated request straight to S3 must return 403:

```
curl -s -o /dev/null -w '%{http_code}' https://jazzdos-fire-exposure-site.s3.ap-southeast-2.amazonaws.com/index.html
```

Expected: `403`.

CloudFront, right now:

```
curl -s -o /dev/null -w '%{http_code}' https://dezbazxl8aqhc.cloudfront.net/index.html
```

Expected today: `403`, because the bucket is empty. After the first `site` run it is `200`.

The standards patch applies cleanly to a fresh clone of the standards repo:

```
git clone <path to the standards repo> /tmp/standards-check
cd /tmp/standards-check
git apply --check <path to this repo>/docs/handoffs/2026-12-standards-inventory-site.patch
```

Expected: no output and exit 0. Use a clone, not the working copy.

### What cannot be checked before merge

The live proof of the first acceptance criterion needs the code on luminosity, and `deploy/ship.sh` ships only commits on main. After the merge it needs these steps: ship main, start the `site_after_daily` sensor, observe a `site` run, then confirm that the distribution's `index.html` returns 200 and that `status.json` carries the expected date. That check moves to a follow-up story. Nothing in this story uploaded to the real bucket or invalidated the real distribution. Right now the CloudFront `index.html` returns 403 because the bucket is empty.

## Likely questions

**Why not a partitioned asset?** The site is one tree built from the mart as it stands. It has no per-date output, so a partition per day would only mean five identical publishes per tick.

**What happens if a daily run fails?** The sensor counts a failed run as finished, and the `site` asset has no dependency on the daily assets. The site still publishes, and `status.json` and `status.html` show the failure from the run record.

**What if the sensor misses a tick?** The sensor looks at the last 200 `daily_refresh` runs and requests the newest complete tick after its cursor. If it was stopped or the daemon was down, the next evaluation requests the newest complete tick, and older missed ticks are skipped because the site only ever shows the latest state.

**Can I launch `site` by hand from the UI?** Yes. It needs no config. The run id is used as the invalidation reference.

**Why is `/index.html` invalidated but not `/`?** The distribution has `index.html` as its default root object. CloudFront applies the default root object to a request for `/` before it looks in its cache, so the cache entry is keyed on `/index.html` and invalidating that path covers both. This is from the CloudFront documentation, not something this story has seen on the live distribution. The live check in the follow-up story will confirm it.

**How do I rotate the site key?** Create a new key for the `fire-exposure-site-uploader` user, put the new values in the `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY` fields of the `fire-exposure` item in the luminosity vault, ship, and then delete the old key. The values are never written to a tracked file.

**Why do the daemon and webserver not get the key?** They load the code from the `code` service's gRPC server (`deploy/workspace.yaml`) and do not import `fire_exposure` themselves. The `code` service evaluates the sensor and executes the `site` run, so it is the only container that reads the `Site` variables. The fewer containers hold the key, the fewer places it can leak from, and `tests/test_deploy_config.py` checks that no other service gets it.
