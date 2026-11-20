---
id: st-7f84
title: Fetch FIRMS area CSV with NRT or SP routing
type: feature
epic: st-dde4
priority: P1
depends_on: [st-5d9c, st-c264]
touches: [src/fire_exposure/sources/firms.py, src/fire_exposure/areas.toml, data/SOURCES.md, tests/test_firms_client.py, tests/fixtures/firms/**, docs/walkthroughs/09-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

`src/fire_exposure/sources/firms.py`, built on `http.fetch` (S07) and `firms_parse` (S06).

Facts this story relies on are in epic E1 (checked 2026-11-20).

- `area_url(key, source, bbox, day_range, start)`. A DAY_RANGE that is not an int from 1 to 5 raises `ValueError`.
- `availability(key, opener, cache_dir)` fetches `/api/data_availability/csv/<key>/ALL` at most once per UTC day: the body is written to `cache_dir/data_availability_<UTC date>.csv` and reused that day, so a backfill does not spend 5 transactions per partition. S11 passes a directory under the raw landing root. It returns min and max date per `data_id`; a missing `data_id` means no coverage.
- `route(sensor, date, availability) -> source | None`: the SP source when it covers the date, else the NRT source when it covers the date, else None (the slice is unavailable, which is different from empty).
- `fetch_day(key, sensor, date, bbox, opener) -> FirmsBody` (bytes, source, product NRT or SP, url_redacted, transactions, the FIRMS cost for the call). Error classification, from `FetchError.status` and `body_head` (S07) or from a 200 body that is not CSV: text starting `Invalid MAP_KEY` gives `FirmsAuthError` and is never retried; text containing `limit` or `exceed` (case-insensitive) gives `FirmsRateLimited`; any other `Invalid ...` text gives `FirmsRequestError`. Fixture bodies use the observed texts in epic E1; the rate-limit fixture is marked unobserved in `tests/fixtures/firms/README.md`. A body without a trailing newline, or whose parsed row count differs from its line count minus one, raises `FirmsTruncatedError`.
- `src/fire_exposure/areas.toml`: area `wa` with bbox west 112.5, south -35.5, east 129.1, north -13.5, `abs_state_code = "5"` (read by S13b) and a sensor table with optional `from` and `until` dates: `VIIRS_SNPP` (until 2026-11-02), `VIIRS_NOAA20`, `VIIRS_NOAA21` and `MODIS`. `sensors_for(area, date)` returns only sensors whose range covers the date, so S-NPP is never requested after 2026-11-02. National coverage later is a new entry, not a code change.
- Add the NASA FIRMS row to `data/SOURCES.md` before any live call: licence NASA open data (no restriction on reuse), attribution "NASA FIRMS (LANCE/EOSDIS)", crs EPSG:4326, URL with the key removed.
- A live test (`@pytest.mark.live`) fetches yesterday for VIIRS NOAA-20 NRT with `FIRMS_MAP_KEY` and asserts the response header equals the header of `tests/fixtures/firms/viirs_noaa20_nrt.csv`.

## Acceptance Criteria

- [ ] `area_url` output for a fixed input with a dummy key equals a literal string in the test.
- [ ] `area_url` with day_range 0, 6 and 2.5 raises `ValueError`.
- [ ] With a fake availability table, a date inside the SP range routes to the `_SP` source, a later date to `_NRT`, and a date covered by neither to None.
- [ ] An availability body without a `VIIRS_NOAA21_SP` row routes every NOAA-21 date to NRT or None, never to SP.
- [ ] Two `availability` calls on the same UTC day make one opener call.
- [ ] `sensors_for("wa", date(2026, 11, 3))` excludes `VIIRS_SNPP` and `sensors_for("wa", date(2021, 2, 1))` includes it.
- [ ] `fetch_day` reports `transactions` 2 for a one-day VIIRS call and 1 for a one-day MODIS call over the WA bbox.
- [ ] A fake 400 `Invalid MAP_KEY.` raises `FirmsAuthError` after one opener call; a 200 body `Invalid MAP_KEY.` raises `FirmsAuthError`; `Invalid source.` raises `FirmsRequestError`; the rate-limit fixture raises `FirmsRateLimited`.
- [ ] A body cut mid-line raises `FirmsTruncatedError`.
- [ ] A header-only body is accepted and parses to zero rows.
- [ ] `uv run pytest --collect-only -q -m live` lists the live test and the default `uv run pytest -q` does not run it.
- [ ] `data/SOURCES.md` has a FIRMS row whose URL contains no key.
- [ ] `docs/walkthroughs/09-firms-client.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
