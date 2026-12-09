---
id: st-3975
title: Publish all Postal Area outlines as data/postal_areas.geojson for arcgis-hub
type: feature
priority: P2
depends_on: []
touches: [src/fire_exposure/publish/**, tests/test_publish.py]
exclusive: false
gates: [test, lint]
created: 2026-12-09
updated: 2026-12-09
---
## Description

Publish `data/postal_areas.geojson` on the public site so arcgis-hub's bushfire feed can show every WA Postal Area, not only those with exposure rows. One feature per row of `ref.postal_area` (385 today), property `poa_code_2021` only, geometry simplified with `POA_SIMPLIFY_M` in EPSG:9473 then transformed to EPSG:4326 with 6 decimals, ordered by `poa_code_2021`.

Add `src/fire_exposure/publish/sql/postal_areas.sql`:

```sql
SELECT poa_code_2021,
       ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(geom, %(tolerance_m)s::double precision), 4326), 6) AS geometry
FROM ref.postal_area
ORDER BY poa_code_2021
```

Read it in `read_snapshot`, render it in `render.py` with `dump_json`, add the path to `LAYOUT_FILES` and `build_site`, and extend the site tests in `tests/test_publish.py`.

Outlines are ABS ASGS data (CC BY 4.0) and carry no building data, so ADR 0004 holds.

Consumer: arcgis-hub's bushfire feed (`~/Documents/arcgis-hub`, plan `docs/plans/2026-12-09-arcgis-hub.md`, prerequisite P1). The hub's live bushfire run waits for this file; its offline tests do not.

## Acceptance Criteria

- [ ] `src/fire_exposure/publish/sql/postal_areas.sql` exists with the query above, and `read_snapshot` passes `tolerance_m` from `POA_SIMPLIFY_M`.
- [ ] `data/postal_areas.geojson` is in `LAYOUT_FILES` and is written by `build_site` as a FeatureCollection with one feature per `ref.postal_area` row, property `poa_code_2021` only, coordinates with at most 6 decimals, features ordered by `poa_code_2021`.
- [ ] `tests/test_publish.py` covers the new file (layout membership, property set, ordering, coordinate precision); `uv run pytest -q` and the lint gate pass.
- [ ] After a ship to luminosity, `data/postal_areas.geojson` is served on the public site and holds 385 features (or the current `ref.postal_area` row count).

## Implementation Plan

Verified against the worktree: `queries.py` already defines `POA_SIMPLIFY_M = 100.0`; `render.py` has `dump_json` and `_geometry`; `site.py` has `LAYOUT_FILES` and `build_site`; `s3.py` already maps `.geojson` to `application/geo+json`, so the upload needs no change. `Snapshot` is a frozen dataclass with no defaults, and `tests/test_publish.py::make_snapshot` builds it by keyword, so the new field must be added there too. Only the `Snapshot` construction in `read_snapshot` (two places, including the empty-mart early return) needs the new field. No blocking prerequisite found.

Design note: the new query must run even when `mart.exposure_current` is empty (`latest is None`), because the file is one feature per `ref.postal_area` row and does not depend on exposure. So it is read before the early return and passed through the shared `status` dict.

Steps (TDD, one batch):

1. Tests first in `tests/test_publish.py` (all `@pytest.mark.db` except where noted), using the existing `seeded(conn)` fixture which inserts postal areas 6001, 6002, 6003 as rectangles in EPSG:9473:
   - Add `"data/postal_areas.geojson"` to `DATA_FILES`. `test_file_set`, `test_empty_mart`, `test_publish_writes_exact_file_set` already assert against `LAYOUT_FILES`, so they cover layout membership once the constant changes. Add an explicit assertion in `test_layout_constants`: `"data/postal_areas.geojson" in LAYOUT_FILES`.
   - `test_postal_areas_geojson`: FeatureCollection; one feature per `SELECT count(*) FROM ref.postal_area` row; every feature has `properties == {"poa_code_2021": <code>}` (property set); codes equal `sorted(codes)` and equal the DB `ORDER BY poa_code_2021` list (ordering); every geometry is non-null Polygon/MultiPolygon.
   - `test_postal_areas_include_areas_without_exposure`: after `seeded`, insert a fourth area (e.g. '6999', a box far from the hotspots, EPSG:9473) and assert it appears even though it has no `mart.exposure_current` row (proves the file is not tied to exposure rows).
   - `test_postal_areas_coordinate_precision`: walk coordinates with the existing `coords()` helper, and check that every coordinate's repr has at most 6 decimals, e.g. `len(repr(v).split(".")[1]) <= 6`. Parse the raw file text with `json.loads(..., parse_float=str)` to avoid float repr artefacts, or compare `round(v, 6) == v`.
   - `test_postal_areas_extent_matches_reference`: coordinates lie within the `ST_Extent(ST_Transform(geom, 4326))` of `ref.postal_area` plus a 1e-6 tolerance (same approach as `test_exposure_geojson`).
   - Add a case to `test_empty_mart`: with no seeded data `data/postal_areas.geojson` parses to `{"type": "FeatureCollection", "features": []}` (ref.postal_area empty in a migrated empty DB). Add a second test seeding only `add_postal_areas(conn)` with no exposure, asserting 3 features, to prove it is read before the `latest is None` early return.
   - `make_snapshot`: add `"postal_areas": []` to the default fields.
   - Non-DB test `test_postal_areas_render_pure`: `render.postal_areas_geojson(make_snapshot(postal_areas=[("6001", '{"type":"Polygon","coordinates":[]}')]))` returns the expected compact, sorted-key bytes with a trailing newline.
   - Privacy: existing `test_privacy` iterates every `.geojson` file and checks geometry type is Polygon/MultiPolygon or None, so it covers the new file automatically.
   - In `tests/test_s3.py` add a `("data/postal_areas.geojson", "application/geo+json", "public, max-age=60")` row to `test_headers_recorded_per_path`.
   Run them and confirm they fail.

2. Create `src/fire_exposure/publish/sql/postal_areas.sql` with the exact query from the story, with a header comment naming the `tolerance_m` parameter (same style as `poa_features.sql`).

3. `src/fire_exposure/publish/queries.py`: add `type PostalArea = tuple[str, str | None]`; add `postal_areas: list[PostalArea]` to `Snapshot` (after `poa_features`) and document it in the docstring. In `read_snapshot`, read it right after `verify_rows` is computed: `conn.execute(_sql("postal_areas.sql"), {"tolerance_m": POA_SIMPLIFY_M}).fetchall()`, and add `"postal_areas": [(r[0], r[1]) for r in ...]` to the `status` dict, so both Snapshot constructions (the empty-mart early return and the normal one) receive it through `**status`.

4. `src/fire_exposure/publish/render.py`: add `postal_areas_geojson(snapshot) -> bytes` building a FeatureCollection with one feature per `snapshot.postal_areas` entry, `properties: {"poa_code_2021": code}`, `geometry: _geometry(geometry)`, serialised with `dump_json`. Keep the SQL order (already `ORDER BY poa_code_2021`); do not re-sort.

5. `src/fire_exposure/publish/site.py`: append `"data/postal_areas.geojson"` to `LAYOUT_FILES` and add `"data/postal_areas.geojson": render.postal_areas_geojson(snapshot)` to `files` in `build_site`.

6. Docs: update `docs/walkthroughs/31-site.md` (file list adds `data/postal_areas.geojson`, one feature per `ref.postal_area` row with only `poa_code_2021`, simplified at `POA_SIMPLIFY_M`; list `postal_areas.sql` in the SQL file list; note that an empty mart still writes the file, with whatever `ref.postal_area` holds, so the empty-mart paragraph must be adjusted).

7. Gate: `uv run pytest -q` (db tests need the repo's usual db DSN setup; if the DB is unavailable, report which tests were skipped), `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` (whatever the repo's lint gate in pyproject.toml/story config lists). Commit.

8. Acceptance item 4 (serve from luminosity with 385 features) is an operational check after ship; it is not part of the code task. After the ship, verify with `curl -s <public-site>/data/postal_areas.geojson | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["features"]))'` against the `ref.postal_area` count.

## Implementation Notes

- 2026-12-09T16:05:38.916Z: 2026-12-10: the code merged to main as 073df68 (merge of 3907c32) after both gates passed at 2026-12-09T16:04:47Z (evidence/st-3975). The final in-progress to done transition failed with 'illegal transition todo → done' because the claim lease expired while the gates waited about 2.5 h for the gate lock and then ran under heavy load, and the story was reset to todo. Re-claimed and closed with --allow-empty to make the board match main; no new code.
