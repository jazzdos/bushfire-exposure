---
id: st-8907
title: Accept a FIRMS area CSV that has no trailing newline
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/43-firms-no-trailing-newline.md, src/fire_exposure/sources/firms.py, tests/fixtures/firms/README.md, tests/test_cli_hotspots.py, tests/test_firms_client.py, tests/test_firms_parse.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---

## Description

The first Dagster backfill of daily_assets on luminosity (story st-83f8, release d7b4a43, dates 2026-11-17 to 2026-11-21, backfill vxlphykv) failed all 5 runs at firms_raw with: FirmsTruncatedError: GET <redacted area URL>/VIIRS_NOAA20_NRT/112.5,-35.5,129.1,-13.5/1/<date>: body does not end with a newline. fetch_source_day in src/fire_exposure/sources/firms.py (about line 463) rejects any body where not text.endswith('\n'). A diagnostic GET of the live area CSV endpoint from inside the code container for 2026-11-21 and 2026-11-17 returned 127567 and 154913 characters with no trailing newline, no CRLF, and a complete last row ending in the daynight value. The live format has never had a trailing newline as far as the evidence shows: every fixture in tests/fixtures/firms/ ends with one, and test_fetch_day_no_trailing_newline_is_truncation in tests/test_firms_client.py encodes the wrong assumption, so the suite never saw a real body. The row-count check (parsed rows equal data lines) and per-row parsing stay as the truncation guard; a cut inside the last row must still be caught. Out of scope for st-83f8, which is a live-load story that does not change loader code; st-83f8 depends on this story and reruns the backfill once it merges.

## Acceptance Criteria

- [ ] fetch_source_day accepts a 200 CSV body with no trailing newline whose last row is complete: a test strips the final newline from the VIIRS_NOAA20_NRT fixture and gets the same parsed rows as the unmodified fixture
- [ ] and the returned FirmsBody.body equals the bytes received (no newline added).
- [ ] A body cut inside its last row still raises FirmsTruncatedError: the existing NRT_BYTES[:-20] test passes
- [ ] and a new test that removes only the last field value of the final row (the body ends in a comma) also raises FirmsTruncatedError.
- [ ] test_fetch_day_no_trailing_newline_is_truncation is replaced by the accepting test; the header-only body and blank-line-inside-body tests still pass unchanged.
- [ ] Every later reader of a landed FIRMS body (the hotspots load into core.hotspot and the sensor-day slice replacement) accepts a body with no trailing newline: a db-marked test lands one and loads it with the fixture's row count.
- [ ] uv run pytest -q tests/test_firms_client.py and the two gates pass.

## Implementation Plan

## Findings from the story worktree

- `fetch_source_day` in `src/fire_exposure/sources/firms.py` (about line 463) is the only place that requires a trailing newline. The reader of landed bodies (`_read_landed` and `_load` in `src/fire_exposure/cli/hotspots.py`, then `parse_hotspots` in `src/fire_exposure/sources/firms_parse.py` and `replace_slice`) has no newline assumption: `parse_hotspots` uses `text.splitlines()`, and `landing.store_raw` writes the bytes unchanged. Nothing else in `src/` calls `endswith("\n")` on a FIRMS body. `sp_catchup` and `catchup` go through the same `hotspots._execute` path.
- Simply deleting the `endswith` check breaks the existing `NRT_BYTES[:-20]` test. That cut ends the body at `...,n,` after the confidence field. `parse_hotspots` then raises `FirmsRowError` ('bright_ti5' value missing), which is a `ValueError` and not a `FirmsTruncatedError`. A body that loses only the final field value (ends in `,0.78,`) parses without error, because an empty `daynight` is accepted, and returns 20 rows. So a last-row completeness check is needed in `fetch_source_day`, and it must run before `parse_hotspots`.
- Design: when the decoded text does not end with a newline, split the last line with `csv.reader` and compare it with the header line. If its field count differs from the header's, or its final field is empty, raise `FirmsTruncatedError` with a message naming the cause. When a trailing newline is present the check is skipped, so complete-row bodies with an empty last field behave as before. The existing check that parsed rows equal data lines stays. `FirmsBody.body` stays `text.encode("utf-8")`, with no newline added.
- A cut that lands exactly on a row boundary cannot be told from a shorter complete body. That was true before this change, and there is no Content-Length or length guard in `http.fetch`. The walkthrough says so.
- The next free walkthrough number is 43 (40 to 42 exist, no 43).

## Steps

1. Tests first in `tests/test_firms_client.py`:
   - Replace `test_fetch_day_no_trailing_newline_is_truncation` with `test_fetch_day_no_trailing_newline_complete_last_row_is_accepted`. It serves `NRT_BYTES.rstrip(b"\n")` and asserts that `result.body` equals those bytes, that `parse_hotspots("VIIRS_NOAA20_NRT", result.body.decode())` equals the parsed rows of the unmodified fixture, and that there are 20 rows.
   - Add `test_fetch_day_no_trailing_newline_last_field_removed_is_truncation`. It builds a body from the fixture with the final newline stripped and the last field value (`N`) removed, so the body ends in a comma, and asserts `FirmsTruncatedError`. It also asserts the message mentions the last row.
   - Keep `test_fetch_day_truncated_mid_line` (`NRT_BYTES[:-20]`), the header-only test and the blank-line test unchanged.
   - Run `uv run pytest -q tests/test_firms_client.py` and confirm the new tests fail (the accepting test, and the `[:-20]` and comma cases once the old check is removed).
2. Implement in `src/fire_exposure/sources/firms.py`: add a private helper `_check_last_row_whole(safe_url, lines, text)`. In `fetch_source_day`, replace the `endswith("\n")` block with a call that runs only when `not text.endswith("\n")`. The call goes before `parse_hotspots`. The row-count check after parsing stays as is. Update the `fetch_source_day` docstring and `FirmsTruncatedError` docstring wording if needed. `csv` is already imported there.
3. db-marked test in `tests/test_cli_hotspots.py`: add `test_body_without_trailing_newline_lands_and_loads`. It uses `install_firms(monkeypatch, [BODY.rstrip("\n")])`, runs `run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)` and asserts exit 0, `SELECT count(*) FROM core.hotspot` equals 20, `core.hotspot_slice` count is 1, and the landed file under `raw_files(env, "firms_viirs_noaa20_nrt")` has bytes equal to `BODY.rstrip("\n").encode()`. It then runs `run_cli("load", "--date", DAY)` and asserts the count is still 20. This proves the loader reads a newline-less landed body, the sha256 check passes, and `replace_slice` takes the rows.
4. Add a no-db test in `tests/test_firms_parse.py` that `parse_hotspots` returns the same rows with and without the final newline (a cheap guard for the loader path).
5. Docs: add `docs/walkthroughs/43-firms-no-trailing-newline.md` with H2 sections What changed, Why, How to check, Likely questions, in flat factual prose with no em dashes and no absolute home paths. It records the evidence (live body 127567 and 154913 chars, no trailing newline, backfill vxlphykv failed at firms_raw) and that fixtures all ended in a newline. It states the exact-row-boundary limit (a cut on a row boundary looks like a shorter complete body, as before). It says the loader needed no change. It names the follow-up, st-83f8, which reruns the backfill. Also append one sentence to `tests/fixtures/firms/README.md` saying live bodies have no trailing newline and that tests strip it to cover that.
6. Verify (implementer, targeted only): `uv run pytest -q tests/test_firms_client.py tests/test_firms_parse.py`, the db test (needs `scripts/db-up` and Colima), `uv run pytest -q tests/test_cli_hotspots.py -k trailing_newline`, `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity`, which must print only the known st-445e and st-6527 baseline lines. Do not commit and do not edit `stories/**`.

## Implementation Notes

## Questions
