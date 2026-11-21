-- The passing hotspots of one UTC date as GeoJSON points in EPSG:4326. No
-- building data is read.
--
-- The passing CTE is copied from sql/transforms/exposure_daily.sql. A test
-- keeps the two filters aligned.
--
-- Parameters (psycopg named placeholders):
--   utc_date                  the UTC date
--   viirs_confidence          text array of VIIRS classes that pass (l, n, h)
--   modis_min_confidence_pct  MODIS passes at or above this percentage
--   sp_excluded_types         smallint array of SP type values that are dropped
--   apply_static_mask         drop hotspots inside ref.static_heat_source cells

WITH passing AS NOT MATERIALIZED (
    SELECT h.hotspot_id, h.acquired_at, h.sensor, h.confidence, h.frp, h.geom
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
SELECT p.hotspot_id, p.acquired_at, p.sensor, p.confidence, p.frp,
       ST_AsGeoJSON(ST_Transform(p.geom, 4326), 6) AS geometry
FROM passing p
ORDER BY p.hotspot_id
