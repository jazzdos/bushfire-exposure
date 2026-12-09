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
