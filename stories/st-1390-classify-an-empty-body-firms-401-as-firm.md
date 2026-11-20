---
id: st-1390
title: Classify an empty-body FIRMS 401 as FirmsAuthError and type the live opener
type: bug
priority: P3
depends_on: [st-7f84]
discovered_from: st-7f84
touches: [src/fire_exposure/sources/firms.py, tests/test_firms_client.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---

## Description

In src/fire_exposure/sources/firms.py (st-7f84), error classification reads the response body text, so an HTTP 401 with an empty body propagates as a plain FetchError instead of FirmsAuthError, and a revoked key on data_availability could then be retried. Separately, the Opener alias is Callable[..., Any] while the live test passes None to mean real urlopen; mypy covers only src, so the mismatch is unflagged. Both were found while building st-7f84 and are out of its scope.

## Acceptance Criteria

- [ ] A fake opener raising FetchError with status 401 and an empty body_head makes fetch_day and availability raise FirmsAuthError after one opener call
- [ ] The opener parameters are typed Opener | None (None means the real urlopen) and uv run mypy passes
- [ ] uv run pytest -q passes

## Implementation Plan

## Verified against the worktree (cut at 1ed1456)

- `src/fire_exposure/http.py::fetch` treats `opener=None` as `urllib.request.urlopen` (looked up at call time, so `monkeypatch.setattr("urllib.request.urlopen", ...)` works). It retries only 429, status >= 500 and OSError or HTTPException. A 401 or 403 HTTPError becomes a `FetchError(status=..., body_head=...)` at once. A `FetchError` raised by the opener itself is not caught by `fetch` (it is neither HTTPError nor OSError), so it propagates after exactly one opener call. That is the AC's fake-opener shape.
- `src/fire_exposure/sources/firms.py::_get_text` is the single place where FetchError is classified: `_classify_text(exc.body_head...)`, then `status == 429` gives FirmsRateLimited, else the FetchError is re-raised. So an empty or non-matching 401 body currently escapes as FetchError. `availability` and `fetch_source_day` (and so `fetch_day`) all go through `_get_text`.
- `Opener = Callable[..., Any]` is used as `opener: Opener` on `_get_text`, `availability`, `fetch_source_day` and `fetch_day`. `fetch` already accepts `Callable[..., Any] | None`. `tests/test_firms_client.py::test_live_fetch_source_day_matches_fixture_header` passes `None` (mypy covers src only, so this was unflagged). No other src module takes an opener.
- Existing tests to keep green: ERROR_CASES (`http401` with the Invalid MAP_KEY fixture gives FirmsAuthError in 1 call; 400 invalid source gives FirmsRequestError; rate-limit body gives FirmsRateLimited), `test_fetch_day_five_429s_raise_rate_limited`, `test_fetch_day_404_propagates_fetch_error`.

## Steps

1. Test first, `tests/test_firms_client.py` (red, then green after step 2). Add after `test_fetch_day_404_propagates_fetch_error`. Use the existing `FakeOpener`, `fetch_nrt`, `availability`, `FAKE_KEY`, `no_sleep`, `err_outcome`, and import `FetchError` (already imported).
   - `test_fetch_day_empty_body_401_fetch_error_is_auth_error`: `FakeOpener([FetchError("GET https://x/ failed: HTTP 401", status=401, body_head="")])`, `fetch_nrt` raises FirmsAuthError; `len(opener.calls) == 1`; FAKE_KEY not in str or repr; `__cause__ is None`. Proves the AC for fetch_day.
   - `test_availability_empty_body_401_fetch_error_is_auth_error(tmp_path)`: same opener, call `availability(FAKE_KEY, opener, tmp_path, clock=lambda: date(2026, 11, 20), sleep=no_sleep)`; FirmsAuthError after 1 call; no cache file written (`list(tmp_path.iterdir()) == []`). Proves the AC for availability.
   - Parametrised `test_fetch_day_401_403_with_blank_or_unmatched_body_is_auth_error` over (401, b""), (403, b""), (401, b"<html>denied</html>"), (403, b"Forbidden") using `err_outcome` (real HTTPError through `http.fetch`): FirmsAuthError, 1 call, `sleeps == []`, key absent from str and repr. Proves non-retry and the 401/403 rule via the real path.
   - `test_fetch_day_401_with_rate_limit_text_keeps_text_classification`: `err_outcome(401, read_fixture_text("rate_limit.txt"))` gives FirmsRateLimited (text classification still wins; existing behaviour preserved).
   - `test_fetch_day_401_with_message_containing_key_is_masked`: FetchError with status 401 and message containing FAKE_KEY gives FirmsAuthError whose str/repr lack FAKE_KEY.
   - `test_none_opener_uses_urlopen(monkeypatch)`: monkeypatch `urllib.request.urlopen` with a `FakeOpener([NRT_BYTES])`-style callable (accepts `(url, timeout)`), call `fetch_source_day(FAKE_KEY, "VIIRS_NOAA20_NRT", date(2026, 11, 18), bbox, None, sleep=no_sleep)`, assert it returns a FirmsBody and the fake was called once. Proves None means real urlopen with no network. Never call the live test.
   - Confirm 404 test still asserts FetchError (unchanged; 404 must not become auth).
2. Implement in `src/fire_exposure/sources/firms.py`:
   - In `_get_text`'s `except FetchError as exc:` keep the text classification first, keep the 429 branch, then add `if exc.status in (401, 403): raise FirmsAuthError(str(exc).replace(key, _MASK)) from None` before the bare `raise`. Add a short comment: an HTTP 401 or 403 is an auth rejection even when the body is empty or unrecognised, so it must not fall through to a retryable FetchError.
   - Change `opener: Opener` to `opener: Opener | None` on `_get_text`, `availability`, `fetch_source_day`, `fetch_day`. Keep `Opener = Callable[..., Any]`. Add one docstring sentence on `fetch_source_day` and `availability`: `opener` of None means the real urlopen. Update the `fetch_source_day` Raises text to say FirmsAuthError also covers any HTTP 401 or 403 with an empty or unrecognised body.
   - Do not edit `src/fire_exposure/http.py`, `pyproject.toml`, `uv.lock` or the walkthrough.
3. Gates (run from the worktree root, no network, never the live test, never read `FIRMS_MAP_KEY`, never run `op`): `uv run pytest -q` (the live test is skipped or deselected as configured; do not set FIRMS_MAP_KEY), `uv run ruff check && uv run ruff format --check && uv run mypy`, then `scripts/scan-identity` and `scripts/scan-history` both exit 0. Optional check that the typing mismatch is gone: `uv run mypy tests/test_firms_client.py` (informational; mypy config only covers src, so unrelated test-typing noise is not in scope). Do not `git commit`; the orchestrator commits after review.

## Follow-up (not done here)
`docs/walkthroughs/09-firms-client.md` may deserve one sentence saying an HTTP 401 or 403 is always FirmsAuthError whatever the body. That file is outside this story's touches; raise it as a follow-up.

## Implementation Notes

## Questions
