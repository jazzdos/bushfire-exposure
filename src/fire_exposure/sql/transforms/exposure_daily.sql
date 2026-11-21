-- Buildings exposed to active fire, per Postal Area and radius, for one UTC date.
--
-- A building is exposed at radius r when any part of its footprint lies within
-- r metres, in EPSG:9473, of a passing hotspot of the UTC date. Each building
-- is counted once, by an EXISTS semi-join over the passing hotspots, never by
-- (building, hotspot) pairs. hotspots is the number of distinct passing
-- hotspots within r of at least one building counted in that row.
--
-- The result has one row per (poa_code_2021, radius_m) with at least one
-- exposed building. A NULL poa_code_2021 means the building has no Postal
-- Area: its mb_code_2021 is NULL or missing from ref.mesh_block. The caller
-- counts those rows as unassigned in meta.run.counts and never writes them.
--
-- Parameters (psycopg named placeholders):
--   utc_date                  the UTC date
--   building_version_id       the ref.building version
--   radii                     integer array of radii in metres
--   viirs_confidence          text array of VIIRS classes that pass (l, n, h)
--   modis_min_confidence_pct  MODIS passes at or above this percentage
--   sp_excluded_types         smallint array of SP type values that are dropped
--   apply_static_mask         drop hotspots inside ref.static_heat_source cells
--
-- passing and version_building are NOT MATERIALIZED. Each reference is inlined
-- so the planner can use the GiST index on core.hotspot and on the building
-- partition; a materialized CTE has no index.
--
-- Psycopg parses the whole text, so a percent sign may appear only in a named
-- placeholder, and comments follow the same rule. S20 may replace this form.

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
),
version_building AS NOT MATERIALIZED (
    SELECT b.osm_type, b.osm_id, b.geom, m.poa_code_2021
    FROM ref.building b
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = b.mb_code_2021
    WHERE b.version_id = %(building_version_id)s::integer
),
exposed AS (
    SELECT r.radius_m, vb.poa_code_2021, count(*) AS buildings_exposed
    FROM version_building vb
    CROSS JOIN radius r
    WHERE EXISTS (
        SELECT 1 FROM passing p
        WHERE ST_DWithin(vb.geom, p.geom, r.radius_m)
    )
    GROUP BY r.radius_m, vb.poa_code_2021
),
hit AS (
    SELECT r.radius_m, vb.poa_code_2021, count(DISTINCT p.hotspot_id) AS hotspots
    FROM passing p
    CROSS JOIN radius r
    JOIN version_building vb ON ST_DWithin(vb.geom, p.geom, r.radius_m)
    GROUP BY r.radius_m, vb.poa_code_2021
)
SELECT e.poa_code_2021, e.radius_m, e.buildings_exposed::integer AS buildings_exposed,
       COALESCE(h.hotspots, 0)::integer AS hotspots
FROM exposed e
LEFT JOIN hit h
    ON h.radius_m = e.radius_m
   AND h.poa_code_2021 IS NOT DISTINCT FROM e.poa_code_2021
ORDER BY e.poa_code_2021 NULLS FIRST, e.radius_m
