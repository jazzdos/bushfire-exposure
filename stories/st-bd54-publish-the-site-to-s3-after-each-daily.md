---
id: st-bd54
title: Publish the site to S3 after each daily run
type: feature
epic: st-074d
priority: P2
depends_on: [st-66d1, st-df13, st-59bd]
touches: [src/fire_exposure/publish/**, src/fire_exposure/orchestration/**, src/fire_exposure/s3.py, deploy/compose.yaml, .env.tpl, pyproject.toml, uv.lock, docs/ops-log.md, docs/handoffs/2026-11-standards-inventory-site.patch, tests/test_publish_upload.py, docs/walkthroughs/33-publish-s3.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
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

## Implementation Notes

## Questions

- 2026-11-22T03:30:07.913Z: Has human step H4 been run (terraform apply in infra/bootstrap then infra, per walkthrough 32's H4 handoff, with the site uploader key stored in the luminosity 1Password vault)? The story's first and fourth acceptance criteria need the live CloudFront distribution and bucket, and worker sessions hold no AWS credentials. Reply with the distribution domain and the vault item and field names for the uploader key once H4 is done, and a worker can take it.
