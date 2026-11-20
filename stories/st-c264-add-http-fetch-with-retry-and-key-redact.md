---
id: st-c264
title: Add HTTP fetch with retry and key redaction
type: feature
epic: st-dde4
priority: P1
depends_on: []
touches: [src/fire_exposure/http.py, tests/test_http.py, docs/walkthroughs/07-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

`src/fire_exposure/http.py` on standard-library `urllib`, with an injectable opener and sleep so tests never touch the network.

- `fetch(url, *, opener=None, sleep=time.sleep, attempts=5, timeout=60) -> bytes` retries HTTP 429, 5xx, timeouts and connection resets with exponential backoff (1, 2, 4, 8 s; honours `Retry-After`), and raises `FetchError` at once on any other 4xx. `FetchError` carries `status` (None for network errors) and `body_head`, the first 200 bytes of the response body decoded as UTF-8 with secrets redacted, because FIRMS reports a bad key as HTTP 400 or 401 with a plain-text body (S09 classifies it).
- `redact(url)` replaces the MAP_KEY path segment (the one after `/api/area/csv/` or `/api/data_availability/csv/`) with `***` and blanks query parameters named `key`, `token` or `access_token`. Every log line and exception message uses the redacted URL.
- `SecretFilter`, a `logging.Filter` that replaces configured secret values in a record's message and args. The CLI installs it in S11.

Patterns: `~/Documents/accu-tracker/src/accu_tracker/ingest.py` (`http_fetch`), `~/Documents/swan-wetland-change/src/wetland_change/raster/retry.py`, `~/Documents/env-health/dataplatform/core/http.py` near line 47.

## Acceptance Criteria

- [ ] With a fake opener returning 503, 503, then 200, `fetch` returns the body and the fake sleep was called with 1 then 2.
- [ ] A 404 raises `FetchError` after exactly one opener call.
- [ ] A fake 400 response with body `Invalid MAP_KEY.` raises `FetchError` with `status == 400` and `body_head == "Invalid MAP_KEY."`.
- [ ] A timeout on the first call is retried.
- [ ] When attempts run out, `FetchError` is raised and its message does not contain the key.
- [ ] `redact` on an area URL with a 32-character key returns a URL without the key and with `***`.
- [ ] A `caplog` test drives a failing fetch with a known key and asserts the key is absent from all captured log text.
- [ ] `SecretFilter` replaces a configured value in both a record's message and its args.
- [ ] `docs/walkthroughs/07-http.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
