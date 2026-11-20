---
id: st-dcd8
title: Add the Wooroloo golden-run regression fixture
type: feature
epic: st-1380
priority: P1
depends_on: [st-06f9]
touches: [tests/fixtures/golden_wooroloo/**, tests/test_golden_run.py, scripts/make_golden_fixture.py, src/fire_exposure/demo.py, src/fire_exposure/cli/demo.py, pyproject.toml, uv.lock, docs/walkthroughs/29-golden-run.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 8 (Golden run). From luminosity's data, extract a clip around Wooroloo (about 116.20 to 116.45 E, 31.70 to 31.90 S): FIRMS SP rows from 2021-01-31 to 2021-02-06, the OSM buildings in the clip, and the mesh blocks and Postal Areas touching it. If the clip exceeds the size limit, shrink it around the townsite and state the final bbox in `NOTICE.md`; store geometries as gzipped WKB. Commit them under `tests/fixtures/golden_wooroloo/` with a `NOTICE.md`, plus `scripts/make_golden_fixture.py`, which regenerates them on lux by streaming `COPY (...) TO STDOUT` through `docker -H ssh://luminosity exec -T fire-exposure-postgis-1 psql -U postgres exposure` (PostGIS publishes no port). This is the first Python file in `scripts/`, so add `scripts` to `[tool.mypy] files` in `pyproject.toml` (design section 8).

`src/fire_exposure/demo.py` holds the fixture loader the golden test uses, and `fire-exposure demo [--dsn]` (default: the `scripts/db-up` server) creates a `demo` database, migrates it, loads the fixture, runs exposure for each date and prints the Postal Areas with exposed buildings. It makes no network call, so a fresh clone without a MAP_KEY can run it (S35). A `db` test loads the fixtures into an empty test database, runs hotspots, exposure and history for each date, and compares `mart.exposure_daily` with stored expected output through `pytest-regressions` (dev dependency). Pattern: `~/Documents/swan-wetland-change/tests/test_golden_run.py`.

## Acceptance Criteria

- [ ] `du -sk tests/fixtures/golden_wooroloo` reports under 2048.
- [ ] `NOTICE.md` names ODbL for the OSM data, CC BY 4.0 for the ABS data and the NASA FIRMS attribution.
- [ ] The golden test passes; changing one fixture hotspot's coordinates makes it fail (shown in the walkthrough).
- [ ] Two consecutive runs produce byte-identical output.
- [ ] `fire-exposure demo` with an HTTP opener that raises on any call exits 0 and prints the Postal Area containing the Wooroloo townsite (db test).
- [ ] `[tool.mypy] files` in `pyproject.toml` is `["src", "scripts"]` and `uv run mypy` exits 0.
- [ ] `docs/walkthroughs/29-golden-run.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
