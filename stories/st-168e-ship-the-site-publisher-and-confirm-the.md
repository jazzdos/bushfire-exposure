---
id: st-168e
title: Ship the site publisher and confirm the live site
type: chore
epic: st-074d
priority: P2
depends_on: [st-bd54]
discovered_from: st-bd54
touches: [docs/ops-log.md, docs/walkthroughs/59-site-live.md, tests/test_site_records.py]
exclusive: false
created: 2026-12-06
updated: 2026-12-06
---
## Description

Split from st-bd54 with Jarrod's approval on 2026-12-06. st-bd54 adds the S3 client, the unpartitioned Dagster `site` asset, the `site_after_daily` sensor (registered stopped) and the site-key wiring, but its first acceptance criterion needs a live run on luminosity, and `deploy/ship.sh` ships only commits on main. This story does the live part once st-bd54 is merged.

- Ship main (containing st-bd54) once with `deploy/ship.sh`, inside the ship window 04:30Z to 15:00Z, never from 01:50Z to 04:30Z or 15:20Z to 16:10Z, and never while a Dagster run is in progress.
- Launch the `site` job once from the Dagster UI or CLI on luminosity, then start the `site_after_daily` sensor so later daily ticks publish on their own.
- Check the live site through CloudFront (`dezbazxl8aqhc.cloudfront.net`, distribution `EOI8ASOXCUZUN`) and record it.
- Never print or save the site key, the MAP_KEY, the DSN, POSTGRES_PASSWORD or a container environment. Tracked files get no AWS account id, IP, home path or ssh username.

## Acceptance Criteria

- [ ] After the manually launched `site` run succeeds, `curl -s -o /dev/null -w '%{http_code}' https://dezbazxl8aqhc.cloudfront.net/index.html` prints 200 and `https://dezbazxl8aqhc.cloudfront.net/status.json` shows that run's date.
- [ ] The direct S3 URL for `index.html` in the site bucket still returns 403.
- [ ] The `site_after_daily` sensor is running on luminosity, and after the next `daily_refresh` tick finishes it has requested exactly one `site` run with run key `site:<tick date>`.
- [ ] A dated `docs/ops-log.md` entry records the ship, the site run, both curl results and the sensor state, with no em dash, IP or 12-digit number.
- [ ] `docs/walkthroughs/59-site-live.md` exists with the four walkthrough headings in order.
