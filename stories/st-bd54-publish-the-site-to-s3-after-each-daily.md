---
id: st-bd54
title: Publish the site to S3 after each daily run
type: feature
epic: st-074d
priority: P2
depends_on: [st-66d1, st-df13, st-59bd]
touches: [.env.tpl, deploy/compose.yaml, docs/handoffs/2026-12-standards-inventory-site.patch, docs/ops-log.md, docs/walkthroughs/33-publish-s3.md, pyproject.toml, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/resources.py, src/fire_exposure/orchestration/steps.py, src/fire_exposure/s3.py, tests/test_deploy_config.py, tests/test_orchestration.py, tests/test_orchestration_checks.py, tests/test_s3.py, tests/test_site_orchestration.py, tests/test_site_records.py, tests/test_site_walkthrough.py, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-12-06
parked_complexity: routine
---
## Description

Needs human step H4.

- `src/fire_exposure/s3.py`: a thin S3 and CloudFront client on `boto3` (runtime dependency with an upper bound), injectable so tests use a fake; S37 reuses it.
- An unpartitioned Dagster `site` asset runs `publish` into a temp directory, syncs it to the site bucket with content types and per-path `Cache-Control`, deletes stale objects and invalidates `/index.html`, `/status.*` and `/data/*_latest.*`.
- It runs once per day, not once per partition: a run-status sensor requests one `site` run (run key = the tick date) when every run from that day's `daily_refresh` tick has finished. A manual launch from the UI also works.
- Credential: one mechanism only, `op://luminosity/...` references in `.env.tpl` for the site uploader key from H4, passed to `code` in `deploy/compose.yaml` and read through `dagster.EnvVar`.
- Records: the bucket and distribution in the ops-log and in a standards inventory patch (epic E0).

## Acceptance Criteria

- [ ] After a scheduled or manually launched run, `curl -s -o /dev/null -w '%{http_code}' https://<distribution domain>/index.html` prints 200 and `status.json` shows that run's date.
- [ ] Evaluating the sensor with all 5 runs of a tick finished yields one RunRequest; with 4 finished it yields none; evaluating again after the request yields none.
- [ ] A test with a fake S3 client asserts the sync uploads changed files, deletes removed ones and sets `Cache-Control` per path.
- [ ] The direct S3 URL for `index.html` returns 403.
- [ ] An ops-log entry exists, and `git apply --check` of the inventory patch against a fresh clone of the standards repo exits 0.
- [ ] `docs/walkthroughs/33-publish-s3.md` exists with the four walkthrough headings.

## Implementation Plan

# st-bd54 plan: publish the site to S3 after each daily run

Worktree: .worktrees/st-bd54 (branch story/st-bd54, clean at ce2b40f). Pointers verified against the tree:

- `src/fire_exposure/publish/site.py` already has `publish(conn, out) -> PublishResult(files, latest_date)`. It writes through a staging dir beside `out`, so a temp dir parent is fine.
- `src/fire_exposure/orchestration/definitions.py` has 6 assets, 5 jobs, 4 schedules and 1 sensor (`alerts.run_failure_alert`). Secrets use `dg.EnvVar` in `RESOURCES`. `opener` is a `none_resource` that tests replace.
- `.env.tpl` has 4 `op://` lines. `tests/test_deploy_config.py` pins the count (`test_env_tpl_has_exactly_four_op_references`) and the key list (`test_env_tpl_names_each_secret_in_the_fire_exposure_item`). It also holds `DUMMY_ENV` for `docker compose config -q`.
- `deploy/compose.yaml` passes secrets to `code` only as `NAME: ${NAME}`.
- boto3 is not installed yet. `infra/` already holds the buckets, distribution and uploader policy: `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket` and `cloudfront:CreateInvalidation`.
- No `s3.py` and no `docs/walkthroughs/33-*` exist yet.
- `tests/test_orchestration.py` pins 6 assets and 5 jobs.
- `tests/test_orchestration_checks.py::test_sensors_are_registered_and_stopped` pins the sensor set.
- `tests/test_orchestration.py::test_daily_refresh_requests_five_previous_utc_dates` asserts every request tag starts with `dagster/`.
- `src/fire_exposure/orchestration/*.py` must not contain the uppercase words SELECT, INSERT or DELETE (`test_orchestration_files_hold_no_sql_words`). Keep S3 sync logic in `src/fire_exposure/s3.py`.

Design decisions:

- The credential reaches the container as `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`. These are not the default AWS variable names. `s3.py` passes them explicitly to boto3, so the default AWS chain is never used and the later backup key (st-6e43) cannot be picked up.
- Bucket, distribution id and region are non-secret. They are tracked literals in compose (`FIRE_EXPOSURE_SITE_BUCKET`, `FIRE_EXPOSURE_SITE_DISTRIBUTION_ID`, `FIRE_EXPOSURE_SITE_REGION`), read through `dg.EnvVar`. The bucket name is already tracked in `infra/variables.tf`. The distribution id is not an account id or a secret.
- The sensor needs to group daily runs by tick. `daily_refresh` gains one extra run tag, `fire_exposure/tick_date`, with the tick's UTC date. This is the least fragile identifier. The existing test that expects every tag to start with `dagster/` is updated on purpose.
- The sensor is a plain `dg.sensor` that polls the instance. It is stopped by default like the others, and a later story starts it. A cursor holds the last requested tick date. The run key is `site:<\tick date>`, so Dagster also dedupes.
- A tick is complete when it has at least `DAILY_LOOKBACK` (5) distinct partitions and every run carrying its tag is finished. A run counts as finished when it is SUCCESS, FAILURE or CANCELED. A failed run still lets the site publish, because status.json reports the failure.
- Cache-Control by path:
  - `index.html`, `status.json`, `status.html` and `data/*_latest.*`: `public, max-age=60`.
  - `data/history/*.csv`: `public, max-age=3600`. History is not invalidated and can be revised when SP replaces NRT data.
- Invalidation paths are exactly `/index.html`, `/status.*` and `/data/*_latest.*`.
- Sync safety:
  - It refuses an empty tree or a tree without `index.html`, so a bad publish cannot empty the bucket.
  - It uploads changed files first (ETag against local md5, plus content type and Cache-Control), then deletes stale keys, then invalidates.
- Nothing in tests touches real AWS. All tests use a fake store. Nothing is shipped or deployed from the worker.

## Steps

1. `src/fire_exposure/s3.py`, `tests/test_s3.py`, `pyproject.toml`, `uv.lock` (batch 1, task A).
   - Add `boto3>=1.35,<2` as a runtime dependency and run `uv lock`. Add stubs (`boto3-stubs[s3,cloudfront]`) or a mypy override so `uv run mypy` stays strict.
   - `ObjectStore` is a Protocol with `list_etags(bucket)`, `put_object(...)`, `delete_objects(...)` and `create_invalidation(...)`.
   - `BotoStore` is built from explicit access key id, secret and region.
   - `sync_tree(...)` and `content_type_for` / `cache_control_for` are plain functions.
   - Tests prove:
     - The first sync uploads every file.
     - A resync with the same bytes uploads nothing.
     - A changed file is uploaded.
     - A removed file is deleted from the bucket.
     - Content types and Cache-Control are right per path.
     - An empty tree, or one without `index.html`, is refused and deletes nothing.
     - Invalidation is requested with exactly the three paths.
     - `BotoStore` passes explicit credentials. This is checked with a stubbed `boto3.client` or `boto3.session.Session` and no network. The explicit credentials mean the default chain is never consulted, even when `AWS_ACCESS_KEY_ID` is set in the environment.

2. Deploy wiring (batch 1, task C): `.env.tpl`, `deploy/compose.yaml`, `tests/test_deploy_config.py`.
   - Add `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY` to `.env.tpl` as `op://luminosity/fire-exposure/<NAME>`. That makes 6 `op://` lines.
   - Pass the two keys to `code` only, as `${...}`. Add the three non-secret literals to `code` as well. Add the new names to `DUMMY_ENV`.
   - Tests prove:
     - The key list and count are now 6, with no backup key.
     - `code` gets exactly those variables, and `dagster-webserver`, `dagster-daemon` and `postgis` get none.
     - Compose never guards a secret.
     - `docker compose config -q` still accepts the dummy env file.
   - Dry check that `op run --env-file .env.tpl` resolves both references. Print only set or empty, never values. Record the result in the task report. If `op` is not signed in on the machine, say so.

3. Records (batch 1, task D): `docs/ops-log.md`, `docs/handoffs/2026-12-standards-inventory-site.patch`, `tests/test_site_records.py`.
   - Add an ops-log section `## 2026-12-06 H4: S3 and CloudFront applied` with the H4 facts. It names the vault item and field names, never values.
   - Build the patch in a scratchpad clone of `~/Documents/standards`. Never commit there. Run `git format-patch`, then prove `git apply --check` in a second fresh clone.
   - Tests prove the ops-log section and the patch's content, with no em dash, no 12-digit number, no IP and no email.

4. Dagster wiring (batch 2, task B): `src/fire_exposure/orchestration/resources.py`, `definitions.py`, `steps.py`, `tests/test_site_orchestration.py` and the updated counts in the existing tests.
   - `Site` is a `ConfigurableResource` with `bucket`, `distribution_id`, `region`, `access_key_id` and `secret_access_key`, all `dg.EnvVar` in `RESOURCES`.
   - A `site_store` resource follows the `opener` pattern: `none_resource` in production, a fake in tests.
   - `site` is an unpartitioned asset with no deps. It opens a DB connection, publishes into a `TemporaryDirectory`, syncs it, invalidates, and returns metadata (counts and latest date). It runs under `failures_scrubbed` with the key id and secret as secrets.
   - `site_job` selects `site`.
   - `site_after_daily` is the sensor. `daily_refresh` adds the tick tag.
   - Tests prove:
     - 5 finished runs of a tick give one RunRequest with run key `site:<date>`, and it targets `site_job`.
     - 4 finished plus 1 started give none.
     - A re-evaluation with the returned cursor gives none.
     - A newer tick after the cursor is requested again.
     - A failed run counts as finished.
     - Runs from another tick do not mix in.
     - The secret resources are `EnvVar`s named `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`.
     - `site` materializes against a fake store. This is a db-marked test following the `bare` fixture pattern. It checks the files uploaded, the invalidation, and that no secret marker leaks into the event log.
     - `definitions validate` still exits 0, via the existing test.

5. `docs/walkthroughs/33-publish-s3.md` (batch 3, task E).
   - H2 headings in order: What changed, Why, How to check, Likely questions.
   - It states what AC1 needs after merge and that nothing was uploaded to the real bucket.
   - A test checks the headings, with no em dash.
   - Then run the final gates and the scans.

## AC mapping

- AC1: everything up to the live check is covered by steps 1, 2 and 4. The live check moves to the follow-up story. It covers shipping main, starting the sensor and launching `site`, `curl` 200 on the distribution `index.html`, `status.json` showing the date, and the ops-log entry. No ship, deploy or luminosity action is planned here.
- AC2: step 4 sensor tests.
- AC3: step 1 tests.
- AC4: an unauthenticated `curl` of the direct S3 URL, run once in task A or E and recorded. It returns 403 now.
- AC5: step 3.
- AC6: step 5.

## Implementation Notes

- 2026-12-06T03:20:44.929Z: H4 answer (2026-12-06, run by Claude with Jarrod's approval). infra/bootstrap and infra were applied with the fire-exposure-tf profile: 4 resources, then 16, all creates. Outputs: site_bucket jazzdos-fire-exposure-site, backup_bucket jazzdos-fire-exposure-backup, distribution_domain dezbazxl8aqhc.cloudfront.net, distribution_id EOI8ASOXCUZUN. The uploader keys are fields on the existing fire-exposure item in the luminosity vault: op://luminosity/fire-exposure/SITE_AWS_ACCESS_KEY_ID and op://luminosity/fire-exposure/SITE_AWS_SECRET_ACCESS_KEY (site), and BACKUP_AWS_ACCESS_KEY_ID and BACKUP_AWS_SECRET_ACCESS_KEY (backup, for st-6e43). Checks: each key authenticates as its own uploader user, and the site key can list the site bucket. Direct S3 index.html returns 403, CloudFront index.html returns 403 because the bucket is empty, and http redirects with 301. Bootstrap state is local, untracked, at infra/bootstrap/terraform.tfstate in the main checkout. The ops-log entry and the standards inventory patch (H4 step 6) are left to this story's acceptance criteria.
- 2026-12-06T03:38:52.055Z: Jarrod approved option (a) on 2026-12-06: AC1's live check (ship main, launch site, curl 200 on the CloudFront index.html, status.json date) moves to st-168e, which depends on this story. This story proves everything before the live run: the site asset, sensor, sync and invalidation against a fake store, and the compose and .env.tpl wiring.
- 2026-12-06T04:01:54.914Z: Lease: still working (heartbeat 1).
- 2026-12-06T04:41:55.171Z: Lease: still working (heartbeat 2).
- 2026-12-06T05:21:55.378Z: Lease: still working (heartbeat 3).
- 2026-12-06T05:28:53.841Z: Build done and committed as 68febdd. Verification: 1267 passed, 1 skipped, 3 deselected with db tests on Colima; ruff, format and mypy clean; scan-identity prints nothing. AC2 and AC3 are covered by tests/test_site_orchestration.py and tests/test_s3.py with a fake store; AC4 checked by unauthenticated curl (403); AC5 ops-log H4 entry plus docs/handoffs/2026-12-standards-inventory-site.patch (git apply --check passed in a fresh clone); AC6 walkthrough 33. AC1 live check is st-168e. Nothing was uploaded to the real bucket. Running story done.

## Questions

- 2026-11-22T03:30:07.913Z: Has human step H4 been run (terraform apply in infra/bootstrap then infra, per walkthrough 32's H4 handoff, with the site uploader key stored in the luminosity 1Password vault)? The story's first and fourth acceptance criteria need the live CloudFront distribution and bucket, and worker sessions hold no AWS credentials. Reply with the distribution domain and the vault item and field names for the uploader key once H4 is done, and a worker can take it.
