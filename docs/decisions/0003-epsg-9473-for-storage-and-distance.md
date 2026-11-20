# 0003 EPSG:9473 for storage and distance

Status: accepted, 2026-11-20.

## Context

Exposure is defined by distance from a hotspot to a building footprint at
radii of 1, 5 and 10 km. The layers come from different sources: ABS
boundaries use GDA2020 (EPSG:7844), and FIRMS and OSM arrive in EPSG:4326.
Joins and distance tests need one metric CRS that covers Australia without
zone changes.

## Decision

Every layer is stored and joined in EPSG:9473 (GDA2020 Australian Albers,
metres), with a GiST index on each geometry column. This matches the ABS
datum (EPSG:7844). FIRMS and OSM data are reprojected from EPSG:4326 on
load, and the transformation used is logged.

## Consequences

- EPSG:9473 scale error, computed with pyproj on 2026-11-20, is 0.9% at
  Perth, 1.24% at 27 degrees S and 1.40% at 13.5 degrees S (the northern
  edge of WA). That is at most about 140 m at 10 km, below the 375 m VIIRS
  pixel size at nadir.
- A test compares a sample of `ST_DWithin` results in EPSG:9473 against
  `geography` on the spheroid, with a tolerance of 1.5%.
- The README states the scale error and the radius semantics.
- The first migration asserts that SRID 9473 exists in `spatial_ref_sys`.
- The stock `postgis/postgis:17-3.5` image has no EPSG:9473 row in
  `spatial_ref_sys`, so the row must be registered before use. The approach
  is pending an open question on story st-c012, and this ADR does not
  decide it.
