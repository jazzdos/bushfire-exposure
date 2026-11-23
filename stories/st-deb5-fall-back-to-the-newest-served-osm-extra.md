---
id: st-deb5
title: Fall back to the newest served OSM extract when latest points at an unserved file
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [docs/walkthroughs/48-osm-extract-fallback.md, src/fire_exposure/cli/ref_fetch_osm.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/steps.py, src/fire_exposure/sources/osm.py, tests/test_orchestration.py, tests/test_osm_fetch.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-23
---

## Description

On 2026-11-22 from about 06:24Z to at least 06:37Z (served again at 07:08:59Z), Geofabrik's australia-latest.osm.pbf redirected (307) to australia-261121.osm.pbf, which returned HTTP 404 for HEAD, ranged GET and its .md5, although the directory page listed it; australia-261120.osm.pbf returned 200 throughout. resolve_latest in src/fire_exposure/sources/osm.py resolves only the latest redirect and ref fetch-osm has no way to pick another extract, so the fetch failed and downloaded nothing (story st-83f8 waited and reran). The osm_monthly schedule (cron 41 3 3 * *) would fail the same way and raise a run-failure alert if it fires inside such a window. Out of scope for st-83f8, a live-load story that changes no loader code. Edge for the planner: the fallback must never replace a newer ref.building_version extract with an older one.

## Acceptance Criteria

- [ ] When the dated file that australia-latest redirects to returns 404 on HEAD
- [ ] ref fetch-osm falls back to the previous dated extracts in turn (up to 7 days back) and uses the newest whose .osm.pbf and .md5 both return 200; it logs the unserved name and the name used. A test with a fake opener (404 on the latest target
- [ ] 200 on the day before) asserts the extract used and the log line.
- [ ] If no dated extract within 7 days is served
- [ ] ref fetch-osm exits non-zero with an error that names the latest target and its HTTP status
- [ ] as today; a test covers it.
- [ ] If the extract chosen is not newer than the newest ref.building_version extract_date
- [ ] ref fetch-osm downloads nothing and exits 0 with a message saying so; a db-marked test covers it.
- [ ] uv run pytest -q tests/test_osm_fetch.py and the two gates pass.

## Implementation Plan

# st-deb5 plan: osm extract fallback

All paths are relative to the worktree `.worktrees/st-deb5`. Verified there at base commit 8bfc6c9. No prerequisite has changed the files the story names.

## Verified facts

- `src/fire_exposure/sources/osm.py`: `resolve_latest` follows the `-latest` redirect with HEAD and the no-redirect opener (`_default_head_opener`, `_location_of`) and returns an `Extract` without checking the dated target is served. `fetch_osm` reads the `.md5`, downloads, checks md5, reads `extract_date` from the PBF header, clips, lands, inserts `ref.building_version`. There is no logging in osm.py.
- `src/fire_exposure/cli/ref_fetch_osm.py` order today: unknown area (2), resolve (FetchError 1), echo `latest extract: <name>`, `budget.estimate` HEAD of the extract (a 404 surfaces here as FetchError, exit 1), threshold/`--yes` gate (1), DSN check (2), `osm.require_osmium` (2), `connect`, `fetch_osm` (fetch errors 1).
- `src/fire_exposure/orchestration/steps.py` `refresh_osm` returns `(report, extract.name, BuildingLoadResult)`. `src/fire_exposure/orchestration/definitions.py` `osm_buildings` unpacks it and reads `result.action`, `result.version_id`, `result.row_count`. No test calls `refresh_osm` today. The `opener` is one callable used for both HEAD (Request) and GET (str URL) in production (None).
- `ref.building_version` (`1401_building_version.sql`): `extract_date date`, one row per fetched extract, unique `(source_sha256, filtered_sha256)`. `meta.fetch_log` has `dataset`, `as_of`, `url_redacted`, `sha256`.
- Existing CLI tests constrain order: `test_cli_refuses_over_threshold_without_yes` has no DSN and forbids `connect`; `test_cli_missing_osmium_exits_2_before_download` passes a DSN but forbids `connect`. So the CLI skip check cannot run before the threshold gate or before `require_osmium`. It runs right after `connect`, before `fetch_osm`. The step `refresh_osm` has no such constraint, so there the skip check runs first (an up-to-date scheduled run needs no budget gate and no osmium).
- Read-only luminosity check (2026-11-23 15:48Z, inside the access window): `ref.building_version` has one row, version 1, `extract_date` 2026-11-21, fetched 2026-11-22 07:18Z, joined to its `meta.fetch_log` row whose `url_redacted` ends `australia-261121.osm.pbf` (as_of `20261121T212051Z`). So the name date (name 261121, header date 2026-11-21) and the header date agree for the loaded extract.

## Design decisions

1. Fallback lives in one function, `osm.resolve_served`, used by both the CLI and `steps.refresh_osm`, so the `osm_monthly` schedule gets it. `resolve_latest` is left unchanged (its tests stay as they are); `resolve_served` calls it.
2. "Served" means HEAD through the existing no-redirect opener returns 200 for both the `.osm.pbf` and the `.md5`. The latest target is checked the same way as every candidate (in the incident both returned 404). The pbf is probed first; the md5 only when the pbf is 200.
3. Candidates: the dated name is `australia-YYMMDD.osm.pbf`, URL `GEOFABRIK_DIR + name`. Starting from the latest target's date, step back 1 to 7 calendar days, newest first, so at most 8 candidates including the latest. A 404 means unserved and moves on. Any other non-200 status (5xx, 403, 3xx) or a network error raises FetchError at once with no fallback: only a missing file is a reason to use an older extract.
4. No served extract: FetchError `HEAD <first unserved url> failed: HTTP <status>; no extract in the 7 days before <latest name> is served`, `status` set. The first unserved URL is the latest target's pbf (or its md5 when the pbf is served), so the error names the latest target and its status, in the same `HEAD ... failed: HTTP 404` shape as today. CLI exit 1.
5. Log line (deterministic, stdout via `typer.echo`, and prepended to the report in the step): `unserved extract: <file> (HTTP <code>)[, <file> (HTTP <code>)...]; using <name>`, listing every unserved file in order tried. `<file>` is the pbf name, or the md5 file name when only the md5 failed. Only printed when a fallback happened.
6. Skip rule (`osm.skip_reason(conn, extract) -> str | None`), checked before any download: (a) if `meta.fetch_log` already has a row for dataset `osm_buildings` with `url_redacted` equal to the extract URL, skip with `skipping <name>: already fetched; nothing downloaded`; (b) else, with `M = max(extract_date)` of `ref.building_version` (NULL means no skip), skip when the date in the file name is less than or equal to `M`, with `skipping <name>: not newer than the loaded building version (extract_date <M>); nothing downloaded`. Why this is safe given the header date can differ from the name date: the header date H of a file named D is D or D minus 1 (Geofabrik stamps the data at the end of the previous day). A stored version from name Ds has M in {Ds-1, Ds}. Any candidate with D at most M is older than or equal to the stored extract, so it is skipped and an older extract never replaces a newer one. A candidate with D greater than M is either strictly newer than Ds, or the very same file as Ds when M = Ds-1; rule (a) catches that same file via the fetch log, and even if it were re-fetched the insert is idempotent on the digests. For the loaded version 1 (name 261121, extract_date 2026-11-21) the rule skips it correctly.
7. CLI: keep every existing exit code and message. Order becomes unknown area (2), `resolve_served` (FetchError 1), echo `latest extract: <latest name>` and the fallback line if any, budget estimate on the served extract (1), threshold gate (1), DSN (2), osmium (2), connect, skip check (exit 0 with the message, nothing downloaded), `fetch_osm`. Trade-off stated in the walkthrough: an up-to-date but over-threshold extract still needs `--yes` to reach the skip message, because the existing tests fix the gate order.
8. Step and asset: `refresh_osm` resolves with `resolve_served`, then (own connection) applies `skip_reason`. On a skip it returns `(report, name, None)` where report is the skip message, without budget gate, osmium, download or load. The `osm_buildings` asset handles `None` by logging the report and returning `MaterializeResult(metadata={"extract": name, "action": "skipped"})`, so the run succeeds and raises no alert. All-unserved raises the same FetchError text, so the run fails as it does today. A fallback prepends the log line to the report. Note: no new code path calls any real network. `osm_monthly` stays STOPPED; nothing is started or stopped on luminosity.
9. The change reaches luminosity only at the next `deploy/ship.sh` from a main commit after merge. No code ran on luminosity.

## Steps (TDD, each test red before its change)

1. `src/fire_exposure/sources/osm.py` plus `tests/test_osm_fetch.py` (batch 1): add `FALLBACK_DAYS`, `name_date`, `Resolution`, `resolve_served`, `skip_reason`; update the module docstring. Unit tests with a fake HEAD opener: latest served means no fallback and no message; latest pbf 404 and the day before served returns the day before with the exact log line; a day whose md5 is 404 is skipped; unserved for all 8 candidates raises FetchError naming the latest URL and `HTTP 404`, and the 8th-day-back name is never probed; a 503 raises at once with no fallback; month boundary steps back correctly. The `skip_reason` rule tests are db-marked and belong to batch 2.
2. `src/fire_exposure/cli/ref_fetch_osm.py`, `src/fire_exposure/orchestration/steps.py`, `src/fire_exposure/orchestration/definitions.py` plus tests (batch 2): wire the CLI and the step; update the existing `CliHeadOpener` test helper to answer HEAD for the dated md5 URL with 200 (additive only; no assertion is loosened or removed). Tests: CLI fallback line and chosen extract; CLI all-unserved exit 1 with the latest URL and `HTTP 404`, no GET; db-marked skip cases (equal date, newer stored date, fallback landing on a stored date, fetch-log hit) exit 0 with `nothing downloaded` and no GET and `fetch_osm` not called; db-marked proceed case with an older stored date; a `refresh_osm` db-marked skip returning `None`; an asset-level test that a `None` result materializes with action `skipped`.
3. `docs/walkthroughs/48-osm-extract-fallback.md`, then gates (batch 3).

## Implementation Notes

- 2026-11-23T16:27:57.038Z: Work in progress (orchestrator heartbeat 16:27Z).
- 2026-11-23T17:00:42.873Z: Build-flow wf_aa732b12-101 done: 1135 passed, 1 skipped, 3 deselected; lint and mypy clean; scan-identity 6 baseline lines. Deviation from the plan, made by a review fix: skip_reason counts only loaded versions (row_count NOT NULL), and the already-fetched check joins meta.fetch_log to a loaded version on the filtered digest. Reason: otherwise a fetch whose load failed would make every later scheduled run skip and never load. AC3 is read as the newest loaded building version. A first build launch used startBatch 1 and skipped batch 1; relaunched at 0 (loop learning recorded). Commit 648e650.
- 2026-11-23T17:08:19.004Z: Work in progress (orchestrator heartbeat 17:08Z).
- 2026-11-23T17:17:11.409Z: integration conflict with main; merge main into story/st-deb5 in the worktree, resolve, then re-run `story done st-deb5`

## Questions
