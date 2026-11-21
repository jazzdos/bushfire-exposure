-- One row per radius: the number of passing hotspots and the union of their
-- buffers as simplified GeoJSON in EPSG:4326. A radius with no passing hotspot
-- still gives a row, with hotspots 0 and a NULL geometry.
--
-- The passing CTE is copied from sql/transforms/exposure_daily.sql. A test
-- keeps the two filters aligned.
--
-- Parameters (psycopg named placeholders):
--   utc_date                  the UTC date
--   radii                     integer array of radii in metres
--   tolerance_m               simplification tolerance in metres
--   viirs_confidence          text array of VIIRS classes that pass (l, n, h)
--   modis_min_confidence_pct  MODIS passes at or above this percentage
--   sp_excluded_types         smallint array of SP type values that are dropped
--   apply_static_mask         drop hotspots inside ref.static_heat_source cells

WITH radius AS (
    SELECT unnest(%(radii)s::integer[]) AS radius_m
),
passing AS NOT MATERIALIZED (
    SELECT h.hotspot_id, h.geom
    FROM core.hotspot h
    WHERE h.utc_date = %(utc_date)s::date
      AND (
          (upper(h.instrument) = 'VIIRS'
           AND lower(btrim(h.confidence)) = ANY (%(viirs_confidence)s::text[]))
          OR (upper(h.instrument) = 'MODIS'
              AND h.confidence_pct >= %(modis_min_confidence_pct)s::double precision)
      )
      AND (h.type IS NULL OR h.type <> ALL (%(sp_excluded_types)s::smallint[]))
      AND NOT (
          %(apply_static_mask)s::boolean
          AND EXISTS (
              SELECT 1 FROM ref.static_heat_source s
              WHERE ST_Intersects(s.geom, h.geom)
          )
      )
)
SELECT r.radius_m,
       count(p.hotspot_id) AS hotspots,
       ST_AsGeoJSON(
           ST_Transform(
               ST_SimplifyPreserveTopology(
                   ST_UnaryUnion(ST_Collect(ST_Buffer(p.geom, r.radius_m))),
                   %(tolerance_m)s::double precision),
               4326),
           6) AS geometry
FROM radius r
LEFT JOIN passing p ON true
GROUP BY r.radius_m
ORDER BY r.radius_m
