---
id: st-7f84
title: Fetch FIRMS area CSV with NRT or SP routing
type: feature
epic: st-dde4
priority: P1
depends_on: [st-5d9c, st-c264]
touches: [data/SOURCES.md, docs/walkthroughs/09-firms-client.md, src/fire_exposure/areas.toml, src/fire_exposure/sources/firms.py, tests/fixtures/firms/README.md, tests/fixtures/firms/data_availability.csv, tests/fixtures/firms/invalid_day_range.txt, tests/fixtures/firms/invalid_map_key.txt, tests/fixtures/firms/invalid_source.txt, tests/fixtures/firms/rate_limit.txt, tests/test_firms_client.py]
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

# st-7f84 plan: FIRMS area CSV client with NRT or SP routing

Checked against the worktree at e927a30: `src/fire_exposure/http.py` (`fetch(url, *, opener, sleep, attempts, timeout)`, `FetchError.status/.body_head`, `redact`), `src/fire_exposure/sources/firms_parse.py` (`SOURCES`, `parse_hotspots(source, text)`, `required_columns`), fixtures `tests/fixtures/firms/{README.md,viirs_noaa20_nrt.csv,viirs_noaa20_sp.csv,modis_sp.csv}`, an empty `data/SOURCES.md` table, `docs/walkthroughs/README.md`, and pyproject with `live` marker plus `addopts = "--strict-markers -m 'not live'"`. All pointers in the story are accurate. `src/fire_exposure/sources/__init__.py` is a docstring only. `tests/test_http.py` shows the fake opener and walkthrough-heading test patterns to copy. Last line of `viirs_noaa20_nrt.csv` ends with a newline, header is `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight`.

No change outside the story's touches is needed. Do not edit http.py, firms_parse.py, pyproject.toml or uv.lock.

## Deviations and decisions the orchestrator should know

- The story's `fetch_day(key, sensor, date, bbox, opener)` cannot route without an availability table. Plan: `fetch_day(key, sensor, day, bbox, opener, *, availability, sleep=time.sleep)` routes with `route()` and raises `FirmsUnavailableError` when route returns None (unavailable is not empty). A lower-level `fetch_source_day(key, source, day, bbox, opener, *, sleep=time.sleep)` does the actual fetch, classification and checks for an explicit source; S11 and S36 can use it and the live test uses it, so the live test needs no 5-transaction availability call. Parameter is named `day`, not `date`, to avoid shadowing `datetime.date`.
- Two exception classes beyond the story's list, both subclasses of a common `FirmsError`: `FirmsResponseError` (a 200 body that is neither CSV nor classifiable error text, or a bad `data_availability` header) and `FirmsUnavailableError` (route returned None). The story's classes (`FirmsAuthError`, `FirmsRateLimited`, `FirmsRequestError`, `FirmsTruncatedError`) also subclass `FirmsError`. Unclassified `FetchError` (network, 404, 5xx after retries) propagates unchanged, except status 429 after retries maps to `FirmsRateLimited`.
- A header-only body must end in a newline to be accepted (story rule: no trailing newline means truncated). The real FIRMS header-only body is unobserved, so flag this in the walkthrough "Likely questions".
- `areas.toml` ships inside the package because pyproject uses `packages = ["src/fire_exposure"]` (hatch includes non-Python files under a listed package). A test reads it via `importlib.resources`. Do not add `from` dates for NOAA-20, NOAA-21 or MODIS: only `VIIRS_SNPP` gets `until = 2026-11-02` (inclusive).
- The availability fixture `tests/fixtures/firms/data_availability.csv` is synthetic, modelled on the E1 facts, and is labelled so in the fixtures README. The rate-limit text fixture is labelled unobserved.

## Module API (all in `src/fire_exposure/sources/firms.py`)

- `Opener = Callable[..., Any]`; `Bbox(NamedTuple: west, south, east, north)`; `DateRange(NamedTuple: first, last)`; `Availability = Mapping[str, DateRange]`.
- `SensorRange(first: date | None, last: date | None)`, `Area(key, bbox, abs_state_code, sensors: Mapping[str, SensorRange])`, `parse_areas(text) -> dict[str, Area]`, `load_areas() -> Mapping[str, Area]` (cached, reads `areas.toml` via `importlib.resources`), `sensors_for(area_key, day) -> tuple[str, ...]` in toml order, bounds inclusive.
- `area_url(key, source, bbox, day_range, start=None) -> str`; `transaction_cost(source, bbox, day_range) -> int`.
- `utc_today() -> date`; `parse_availability(text)`; `availability(key, opener, cache_dir, *, clock=utc_today, sleep=time.sleep)`; `route(sensor, day, availability) -> str | None`.
- `FirmsBody(body: bytes, source: str, product: Literal["NRT","SP"], url_redacted: str, transactions: int)` frozen dataclass; `fetch_source_day`; `fetch_day`.
- Error classification (shared helper): strip text; starts with `Invalid MAP_KEY` gives `FirmsAuthError`; contains `limit` or `exceed` (case-insensitive) gives `FirmsRateLimited`; other text starting `Invalid` gives `FirmsRequestError`. Applied to `FetchError.body_head` and to any 200 body whose first line is not a CSV header. Order: auth, rate limit, request. Messages use only `redact(url)`, status and the error text, never the key.

## Steps

1. T1 (batch 1, data only): add the NASA FIRMS rows to `data/SOURCES.md`; add fixtures `tests/fixtures/firms/{invalid_map_key.txt,invalid_source.txt,invalid_day_range.txt,rate_limit.txt,data_availability.csv}`; extend `tests/fixtures/firms/README.md` (rate-limit fixture marked unobserved, availability fixture marked synthetic).
2. T2 (batch 1, parallel with T1, disjoint files): `src/fire_exposure/areas.toml`, area loading and `sensors_for`, `area_url`, `transaction_cost` in `firms.py`, with TDD tests in `tests/test_firms_client.py`. Proves: literal URL equality, ValueError for day_range 0, 6, 2.5, `sensors_for` boundaries, WA cost 2 for VIIRS and 1 for MODIS, areas.toml reachable through importlib.resources.
3. T3 (batch 2): `parse_availability`, `availability` with per-UTC-day cache and injected clock, `route`. Proves: SP/NRT/None routing, no NOAA-21 SP row never routes to SP, one opener call for two same-day calls, a second call after the clock rolls over, auth error not cached.
4. T4 (batch 3): `FirmsBody`, exception classes, classification, `fetch_source_day`, `fetch_day`. Proves: transactions 2 and 1, 400 and 200 `Invalid MAP_KEY.` give `FirmsAuthError` after one opener call, `Invalid source.` gives `FirmsRequestError`, rate-limit fixture gives `FirmsRateLimited`, mid-line cut gives `FirmsTruncatedError`, header-only accepted and parses to zero rows, no key in any message.
5. T5 (batch 4): live test, SOURCES/fixture-README/walkthrough tests, `docs/walkthroughs/09-firms-client.md`, final gates, identity scan. Proves: `uv run pytest --collect-only -q -m live` lists the live test and the default run does not run it, the SOURCES row has no key, walkthrough headings exist in order.

Gates at the end: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `git add -N .` then `scripts/scan-identity` exits 0 and prints nothing. The orchestrator commits; implementers do not.

## Implementation Notes

- 2026-11-20T05:48:47.962Z: Build notes: fetch_day takes a keyword availability (routing needs it) and fetch_source_day is the explicit-source fetch the live test uses. A 401 with an empty body propagates as FetchError, since classification is by body text. The Opener alias is Callable[..., Any] while the live test passes None (real urlopen); mypy does not cover tests, so widening it to Opener | None is a small follow-up.

## Questions
