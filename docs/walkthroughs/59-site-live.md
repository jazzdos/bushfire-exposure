# 59 Site live

## What changed

Nothing tracked in the code changed. The steps, on luminosity:

- 2026-12-06: main `6d070698ae23648d11606a09768134a4bd296800` was shipped once with `deploy/ship.sh`. The previous release was `60e7819`. The stack came up healthy.
- 2026-12-06: `site_job` was launched once by hand. It succeeded in about 65 s and uploaded 388 files.
- 2026-12-06: the `site_after_daily` sensor was started. Its first tick was a skip and requested no run.
- 2026-12-07: the next-tick check. After the 02:17Z `daily_refresh` tick finished, the sensor requested exactly one `site` run with run key `site:2026-12-07`. It succeeded and `status.json` then showed the 2026-12-06 data.

In the repo: the entry `2026-12-06 Site publisher shipped and live site confirmed` in `docs/ops-log.md`, this file, and the new tests in `tests/test_site_live_records.py`.

## Why

- **The split from st-bd54.** The first acceptance criterion of st-bd54 needed a live run on luminosity, and `deploy/ship.sh` ships only commits on main. So st-bd54 merged first and this story did the live part. Jarrod approved the split on 2026-12-06.
- **Manual run before the sensor.** A manual `site_job` run proves the upload, the invalidation and the CloudFront page work before anything runs unattended.
- **The sensor skips on old runs.** `site_after_daily` only groups daily runs that carry the `fire_exposure/tick_date` tag. The 2026-12-06 daily runs were made by the old code and have no tag, so the first tick had to skip with "no daily tick has finished since the last site publish". The manual run has no schedule tag either, so it is not counted.
- **Nothing is uploaded or invalidated by hand.** Only the Dagster `site` run uploads and invalidates, so every published file comes from one code path and one recorded run. The ship and the checks were read-only apart from the one launch and the one sensor start.
- **The direct S3 URL stays 403.** The bucket is private and only CloudFront reads it. A 200 from the S3 URL would mean the bucket had become public.

## How to check

Read-only commands. Expected output is from 2026-12-07.

```
curl -s -o /dev/null -w '%{http_code}' https://dezbazxl8aqhc.cloudfront.net/index.html
```

Expected: `200`.

```
curl -s https://dezbazxl8aqhc.cloudfront.net/status.json
```

Expected: JSON whose `latest_date` is `2026-12-06` on 2026-12-07 and whose `last_daily_run` has status `succeeded`. The date moves forward after each later daily tick.

```
curl -s -o /dev/null -w '%{http_code}' https://jazzdos-fire-exposure-site.s3.ap-southeast-2.amazonaws.com/index.html
```

Expected: `403`.

The sensor and the run, in the Dagster UI (reached over `ssh luminosity`): the `site_after_daily` sensor shows RUNNING. In the runs list, filter on the tag `dagster/run_key=site:2026-12-07`. Expected: exactly one run, job `site_job`, status SUCCESS, with tags `dagster/sensor_name=site_after_daily` and `fire_exposure/tick_date=2026-12-07`. The GraphQL `runsOrError` query with a tag filter on `dagster/run_key` and the value `site:2026-12-07` returns the same single run. The manual run from 2026-12-06 is a separate run with neither tag.

The record: the section `2026-12-06 Site publisher shipped and live site confirmed` in `docs/ops-log.md`.

## Likely questions

- **What if a daily tick fails?** A failed run counts as finished for the sensor, so the site still publishes what the mart holds. On 2026-12-07 the 2026-12-04 partition failed at `hotspots` and the site run went ahead.
- **What if the sensor is restarted?** Its cursor stops a repeat for a tick it has already handled, and the run key `site:<tick date>` makes Dagster refuse a second run for the same date.
- **How do I stop it?** Stop the `site_after_daily` sensor in the Dagster UI. Nothing else publishes, and the last published site stays up.
- **How long does the CloudFront invalidation take?** The readings did not time it. The `200` and the new `status.json` were there on the first poll after each run, with no wait.
- **Is the site key anywhere in the repo or the logs?** No. It lives in the 1Password item `fire-exposure`, and only the variable names were checked on luminosity.
