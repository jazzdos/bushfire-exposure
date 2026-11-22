---
id: st-deb5
title: Fall back to the newest served OSM extract when latest points at an unserved file
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [src/fire_exposure/sources/osm.py, tests/test_osm_fetch.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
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

## Implementation Notes

## Questions
