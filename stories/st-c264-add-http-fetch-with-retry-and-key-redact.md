---
id: st-c264
title: Add HTTP fetch with retry and key redaction
type: feature
epic: st-dde4
priority: P1
depends_on: []
touches: [docs/walkthroughs/07-http.md, src/fire_exposure/http.py, tests/test_http.py]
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

# st-c264 plan: HTTP fetch with retry and secret redaction

Verified in worktree `.worktrees/st-c264` (branch `story/st-c264`): `src/fire_exposure/` holds only `__init__.py` and `py.typed`; `tests/` holds only `test_smoke.py`; there is no `docs/walkthroughs/` directory and no walkthroughs README (st-a950 has not merged), so the new walkthrough creates the directory and uses the four H2 headings directly. `pyproject.toml` has no runtime dependencies (stdlib only is right), ruff E,F,I,B,UP at line length 88, mypy strict on `src` only, and pytest runs with `-m 'not live'`. Sibling patterns read: accu-tracker `ingest.py::http_fetch` (injectable opener and sleep, retry loop shape), swan-wetland-change `raster/retry.py` (`retry_transient`), env-health `dataplatform/core/http.py` (`redact_url`, Retry-After cap 60 s). Sibling repo HEAD short shas for provenance comments: accu-tracker `b576c85`, swan-wetland-change `4f20c85`, env-health `1756ff1`. Nothing in the story contradicts the code; no prerequisite is missing.

Touches only: `src/fire_exposure/http.py`, `tests/test_http.py`, `docs/walkthroughs/07-http.md`. Do not commit.

## Design decisions (where the story is silent)

- Opener contract: `opener(url, timeout=timeout)` returns a context manager whose `.read()` returns bytes (matches `urllib.request.urlopen` and accu-tracker). Default `urllib.request.urlopen` is resolved when `opener is None`. A real opener raises `urllib.error.HTTPError` for non-2xx; tests fake that by raising `HTTPError(url, code, msg, hdrs, io.BytesIO(body))`.
- Retryable: `HTTPError` with code 429 or >= 500; `TimeoutError`; any other `OSError` (covers `ConnectionError`/reset, `URLError` including a timeout reason); `http.client.HTTPException` (IncompleteRead, RemoteDisconnected). Any other `HTTPError` (all remaining codes, including 3xx that urllib did not follow) raises `FetchError` at once.
- Backoff: `1 * 2 ** (attempt - 1)` seconds after failed attempt n (1, 2, 4, 8 for attempts=5); no sleep after the final attempt. If a 429 or 5xx carries a `Retry-After` header in integer or decimal seconds, sleep that value instead, capped at 60 s (`RETRY_AFTER_CAP`), floored at 0; the HTTP-date form and unparsable values fall back to the exponential delay.
- `attempts < 1` raises `ValueError`.
- `FetchError(message, *, status=None, body_head="")`: `Exception` subclass with `.status: int | None` and `.body_head: str`. Messages are built only from the redacted URL, the status or exception type name, and attempt counts. Never `str(error)` of a urllib error, never the raw URL. Raise with `from None` so no chained urllib exception (whose message could echo the URL) is printed.
- `body_head`: read at most 200 bytes from the HTTPError (`error.read(200)`, wrapped in try/except returning b""), decode UTF-8 with `errors="replace"`, no stripping, then replace every secret value found in the request URL (MAP_KEY path segment, values of `key`/`token`/`access_token` query params, case-insensitive names, skipping empty values) with `***`.
- On exhaustion the `FetchError` carries the status and `body_head` of the last HTTP failure, or `status=None`, `body_head=""` for network errors.
- `redact(url)`: regex over the path replacing the segment after `/api/area/csv/` or `/api/data_availability/csv/` with `***` (segment is `[^/?#]+`); then rebuild the query by splitting on `&`, and for each part whose name (before the first `=`, URL-unquoted, lower-cased) is in `{"key", "token", "access_token"}` emit `name=` (blank value), leaving every other part byte-for-byte unchanged. Scheme, host, other path segments and fragment preserved.
- `SecretFilter(secrets: Iterable[str])`: `logging.Filter` subclass; drops empty secrets, sorts longest first, `filter(record)` always returns True. It replaces secrets with `***` in `record.msg` when it is a str, in each str element of tuple `record.args`, in dict `record.args` values, and, for non-str args, replaces with the scrubbed `str(arg)` only when `str(arg)` contains a secret (otherwise leaves the arg untouched so `%d` formats still work). Also scrubs `record.exc_text` if set.
- Logging: module logger `logging.getLogger(__name__)` (`fire_exposure.http`); DEBUG per attempt, WARNING per retry with `%s` args using the redacted URL and the failure description (status or exception type name), never the raw URL or `str(exc)`.
- Provenance comment at top of module: `# Adapted from accu-tracker/src/accu_tracker/ingest.py (http_fetch) at b576c85`, `# swan-wetland-change/src/wetland_change/raster/retry.py at 4f20c85`, `# env-health/dataplatform/core/http.py (redact_url) at 1756ff1`. No imports from those repos, no absolute home paths, no personal data.

## Steps

1. `tests/test_http.py` first (TDD, red): helpers `FakeOpener` (scripted list of outcomes: bytes to return, or an exception to raise; records calls, supports `.calls`), a `FakeResponse` context manager with `.read()`, `make_http_error(url, code, body=b"", headers=None)`, and a `Sleeps` list (`sleep=sleeps.append`). `FAKE_KEY = "0123456789abcdef0123456789abcdef"` (32 chars) used for every URL, e.g. `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{FAKE_KEY}/VIIRS_SNPP_NRT/112,-36,129,-13/1/2026-11-20`.
2. Implement `src/fire_exposure/http.py` to pass them (green), then refactor and run the gates.
3. `docs/walkthroughs/07-http.md` with H2 sections `## What changed`, `## Why`, `## How to check`, `## Likely questions`; no home paths, IPs or emails; the key shown only as `***` or a clearly fake value.
4. Gates: `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`.

## Tests and what each proves

- `test_retries_503_then_succeeds`: opener scripted 503, 503, 200 returns the body, 3 opener calls, `sleeps == [1, 2]` (AC1; backoff sequence).
- `test_backoff_sequence_for_five_attempts`: five 503s raise `FetchError`, `sleeps == [1, 2, 4, 8]`, 5 opener calls (no sleep after the last attempt).
- `test_404_raises_after_one_call`: `FetchError` with `status == 404`, exactly one opener call, no sleeps (AC2).
- `test_400_invalid_key_body_head`: 400 with body `Invalid MAP_KEY.` raises `FetchError` with `status == 400` and `body_head == "Invalid MAP_KEY."`, one call (AC3). A sibling case with 401 shows the same.
- `test_body_head_truncates_to_200_bytes_and_redacts`: 400 body of 300 bytes starting with the fake key gives `len(body_head) <= 200` and no key in it, `***` present.
- `test_body_head_invalid_utf8_does_not_crash`: body `b"\xff\xfe bad"` decodes with replacement.
- `test_timeout_first_call_is_retried`: opener raises `TimeoutError` then returns 200; result returned, `sleeps == [1]` (AC4). Parametrize also `URLError(TimeoutError())`, `ConnectionResetError`, `http.client.RemoteDisconnected` as retried network errors.
- `test_429_honours_retry_after`: 429 with `Retry-After: 7` then 200 gives `sleeps == [7]`; `Retry-After: 9999` is capped at 60; `Retry-After` in HTTP-date form or `abc` falls back to 1.
- `test_exhaustion_raises_fetch_error_without_key`: all attempts 503 gives `FetchError`, `status == 503`, `FAKE_KEY not in str(error)` and not in `repr(error)` and not in `"".join(traceback.format_exception(error))` (AC5). Network-error exhaustion gives `status is None`.
- `test_attempts_below_one_raises_value_error`.
- `test_redact_area_url`: 32-char key removed, `***` present, rest of URL intact (AC6); parametrized for the `data_availability` URL with `ALL` source and a URL with no key segment unchanged.
- `test_redact_query_parameters`: `key`, `token`, `access_token` (and `KEY` upper-case) values blanked, other params such as `day_range=1` preserved in order.
- `test_caplog_has_no_key`: `caplog.set_level(logging.DEBUG, logger="fire_exposure.http")`, drive a failing fetch (503s, with a `URLError` whose message embeds the raw URL on another run), assert `FAKE_KEY not in caplog.text` and not in any `record.getMessage()` and that some records exist (AC7).
- `test_secret_filter_message_and_args`: record with `msg="key=%s"`, `args=(KEY,)` and another with the key in `msg` itself; after `filter` both `getMessage()` outputs lack the key and contain `***`; returns True (AC8). Extra cases: dict args, non-str arg whose `str()` contains the secret, `%d` int arg untouched, empty-string secret ignored (does not mangle everything), longer-first ordering.
- `test_secret_filter_on_real_logger`: attach filter and a `logging.StreamHandler(io.StringIO())` to a throwaway logger, log with the key, assert stream lacks the key.
- `test_walkthrough_has_four_headings`: reads `docs/walkthroughs/07-http.md` (path from `Path(__file__).resolve().parents[1]`) and asserts the four `## ` headings in order (AC9).
- No test opens a socket; every test injects opener and sleep.

## Implementation Notes

## Questions
