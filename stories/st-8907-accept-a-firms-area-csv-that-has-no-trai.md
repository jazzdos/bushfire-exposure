---
id: st-8907
title: Accept a FIRMS area CSV that has no trailing newline
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [src/fire_exposure/sources/firms.py, tests/test_firms_client.py]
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

## Implementation Notes

## Questions
