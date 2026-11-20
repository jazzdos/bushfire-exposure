# 07 HTTP fetch with retry and secret redaction

## What changed

- Added `src/fire_exposure/http.py`, a small standard-library `urllib` module for every outbound HTTP call in the package.
- `fetch(url, *, opener=None, sleep=time.sleep, attempts=5, timeout=60) -> bytes` retries HTTP 429, 5xx, timeouts, connection resets and other network errors with exponential backoff of 1, 2, 4 and 8 seconds. It does not sleep after the last attempt. A numeric `Retry-After` header is honoured, capped at 60 seconds. Any other 4xx raises `FetchError` at once.
- `FetchError` carries `status` (`None` for network errors) and `body_head`, the first 200 bytes of the response body decoded as UTF-8 with secrets redacted.
- `redact(url)` replaces the MAP_KEY path segment after `/api/area/csv/` or `/api/data_availability/csv/` with `***`, and blanks query parameters named `key`, `map_key` (the FIRMS usage endpoint's `MAP_KEY=`), `token` or `access_token`.
- `SecretFilter` is a `logging.Filter` that replaces configured secret values with `***` in a record's message, args and cached exception text. The CLI installs it in a later story (S11).
- Added `tests/test_http.py`. The tests use a fake opener, a fake sleep and a fake 32-character key, so they never touch the network.
- The retry patterns were adapted, with a provenance comment and no import, from accu-tracker (`http_fetch`), swan-wetland-change (`raster/retry.py`) and env-health (`core/http.py`).

## Why

FIRMS puts the MAP_KEY in the URL path, so a plain URL in a log line or exception message leaks the key. FIRMS also rate limits and has transient outages, so a daily run needs bounded retries that do not hammer the service. Every log line and exception message therefore uses the redacted URL, and none include the text of a urllib exception.

`opener` and `sleep` are injectable so the retry schedule can be checked exactly and quickly. `status` and `body_head` give the FIRMS client story (S09) enough to classify errors: FIRMS reports a bad key as HTTP 400 (area API) or 401 (data_availability) with the plain-text body `Invalid MAP_KEY.`.

## How to check

Run the module tests, then the full gates:

```
uv run pytest -q tests/test_http.py
uv run pytest -q
uv run ruff check
uv run ruff format --check
uv run mypy
```

A reviewer reading the tests should see:

- A fake opener that fails twice with a retryable error and then succeeds. The recorded sleeps are 1 then 2.
- A 404 that raises `FetchError` after exactly one opener call, with no sleep.
- A `caplog` capture of a failing fetch to a URL containing the fake key `0123456789abcdef0123456789abcdef`. The captured text contains `***` and never the key.
- The walkthrough heading test, which checks the four H2 headings in this file.

## Likely questions

### Why urllib and not requests?

The package has no other need for a third-party HTTP client, and a standard-library module adds no dependency to pin. The fetch is a single GET returning bytes, which `urllib` handles directly.

### Why retry only some statuses?

429, 5xx and network failures are usually transient, so waiting and retrying can succeed. Other 4xx responses, such as a bad key or a wrong URL, are the same on every attempt. Retrying them wastes time and, for a bad key, adds failed requests against the account.

### Why does body_head exist?

FIRMS distinguishes some failures only by body text, such as `Invalid MAP_KEY.` on both 400 and 401. S09 classifies errors from `status` and `body_head`. It is capped at 200 bytes and redacted so a server that echoes the request cannot put the key in an exception.

### Can the key still leak, and what covers it?

Yes. The key sits in the URL path, so any code that logs a URL before it reaches `redact` can leak it, and third-party libraries log request URLs themselves. `redact` covers the messages this module writes. `SecretFilter` is a second line of defence for log records from anything else: it replaces the configured secret values in the message, args, formatted exception text and stack info at the handler. Neither helps if code writes the raw URL somewhere outside logging.

### Why is FetchError raised `from None`?

A chained urllib exception can carry the full URL in its text, and traceback printing would show it. Raising `from None` drops the chain so only the redacted message is visible.

### What happens on Retry-After?

If a retryable response has a numeric `Retry-After` header, that many seconds are slept instead of the backoff step, capped at 60. A non-numeric value, such as an HTTP date, is ignored and the normal backoff applies.
