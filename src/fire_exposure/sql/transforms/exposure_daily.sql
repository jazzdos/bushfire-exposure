-- Buildings exposed to active fire, per Postal Area and radius, for one UTC date.
--
-- A building is exposed at radius r when any part of its footprint lies within
-- r metres, in EPSG:9473, of a passing hotspot of the UTC date. nearby holds
-- each (radius, building, hotspot) where the building lies within the radius
-- of the hotspot, with the building's mesh block code. exposed counts each
-- building once per radius, by DISTINCT over nearby, never once per (building,
-- hotspot) pair. hotspots is the number of distinct passing hotspots within r
-- of at least one building counted in that row.
--
-- ABS check: abs_dwellings_exposed is the sum over mesh blocks of dwellings
-- times the share of the mesh block's area inside the union of the passing
-- hotspots' buffers at radius r, in EPSG:9473. It assumes dwellings are spread
-- evenly within a mesh block. The union keeps overlapping buffers from counting
-- a block twice. A mesh block with a NULL geometry contributes nothing.
-- ST_Buffer approximates each circle with a polygon, so shares are close to,
-- not exactly, the ideal circle. osm_buildings_per_dwelling is
-- buildings_exposed / abs_dwellings_exposed, NULL when the denominator is 0.
--
-- The result has one row per (poa_code_2021, radius_m) with at least one
-- exposed building or some exposed dwellings. hotspots is 0 for a dwelling-only
-- row, which has buildings_exposed 0. A NULL poa_code_2021 means the building
-- has no Postal Area: its mb_code_2021 is NULL or missing from ref.mesh_block.
-- The caller counts those rows as unassigned in meta.run.counts and never
-- writes them.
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
-- passing and version_building are NOT MATERIALIZED, so each reference is
-- inlined. buffer_union therefore scans the date's hotspots in its own plan,
-- which keeps the order of the buffers it unions, and so the dwellings
-- figures, independent of how nearby is planned. The publish SQL copies
-- passing word for word.
--
-- passing_set is MATERIALIZED. A materialized CTE has no index, so nearby can
-- only be planned outward from the passing hotspots: a nested loop that probes
-- the building partition's GiST index once per passing hotspot and radius.
-- The planner estimates about 1 passing row whatever the statistics, because
-- the instrument and confidence expressions get default selectivity, and that
-- underestimate only makes the probe look cheaper. With the buildings on the
-- outside, as in an EXISTS per building, the same underestimate chose a
-- nested loop over every building with an unindexed ST_DWithin. The cost grows
-- with the date's passing hotspots and the buildings near them, not with the
-- size of the building table or the number of dates loaded. nearby is
-- MATERIALIZED so that exposed and hit read one computed set.
--
-- The Postal Area comes from ref.mesh_block, joined only after a DISTINCT
-- step, never inside nearby. exposed joins it once per distinct (radius,
-- building) and hit once per distinct (radius, mesh block, hotspot), instead
-- of once per match: on 2021-02-02 nearby held 1,347,552 matches for 10,773
-- distinct buildings, and the per-match join took about 5.9 s of the 8.0 s
-- that nearby took. A building has one mb_code_2021 and mb_code_2021 is the
-- key of ref.mesh_block, so each building's Postal Area, and every count, is
-- the same as with the join inside nearby. A building whose mb_code_2021 is
-- NULL or missing from ref.mesh_block still gets a NULL poa_code_2021.
-- st-845d also timed a dissolved buffer and kept this pair form; see
-- docs/research/2026-11-28-exposure-join-order.md.
--
-- abs_share is MATERIALIZED. It computes each mesh block's exposed dwellings,
-- dwellings times its share inside the union, once per radius, and
-- abs_exposed sums those numbers per Postal Area in mb_code_2021 order, so the
-- float total does not depend on the plan. The aggregate evaluates its argument
-- after sorting its input rows, so with the share computed inside sum() every
-- sorted row carried its mesh block geometry and a copy of the radius's
-- dissolved buffer: on 2026-11-17 (4294 passing hotspots) that sort spilled
-- about 419 MB to disk. Without MATERIALIZED the planner inlines abs_share and
-- the geometry returns to the sort. The terms and their order are unchanged,
-- so every total is the same to the bit. See
-- docs/research/2026-12-04-abs-exposed-sort-spill.md.
--
-- Psycopg parses the whole text, so a percent sign may appear only in a named
-- placeholder, and comments follow the same rule.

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
    SELECT b.osm_type, b.osm_id, b.geom, b.mb_code_2021
    FROM ref.building b
    WHERE b.version_id = %(building_version_id)s::integer
),
passing_set AS MATERIALIZED (
    SELECT p.hotspot_id, p.geom
    FROM passing p
),
nearby AS MATERIALIZED (
    SELECT r.radius_m, vb.osm_type, vb.osm_id, vb.mb_code_2021, p.hotspot_id
    FROM passing_set p
    CROSS JOIN radius r
    JOIN version_building vb ON ST_DWithin(vb.geom, p.geom, r.radius_m)
),
exposed AS (
    SELECT d.radius_m, m.poa_code_2021, count(*) AS buildings_exposed
    FROM (
        SELECT DISTINCT n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
        FROM nearby n
    ) d
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = d.mb_code_2021
    GROUP BY d.radius_m, m.poa_code_2021
),
hit AS (
    SELECT d.radius_m, m.poa_code_2021, count(DISTINCT d.hotspot_id) AS hotspots
    FROM (
        SELECT DISTINCT n.radius_m, n.mb_code_2021, n.hotspot_id
        FROM nearby n
    ) d
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = d.mb_code_2021
    GROUP BY d.radius_m, m.poa_code_2021
),
buffer_union AS (
    SELECT r.radius_m,
           ST_UnaryUnion(ST_Collect(ST_Buffer(p.geom, r.radius_m))) AS geom
    FROM passing p
    CROSS JOIN radius r
    GROUP BY r.radius_m
),
abs_share AS MATERIALIZED (
    SELECT u.radius_m, m.poa_code_2021, m.mb_code_2021,
           m.dwellings * CASE
               WHEN ST_Covers(u.geom, m.geom) THEN 1.0
               ELSE ST_Area(ST_Intersection(m.geom, u.geom))
                    / ST_Area(m.geom)
           END AS dwellings_exposed
    FROM buffer_union u
    JOIN ref.mesh_block m
        ON m.geom IS NOT NULL AND ST_Intersects(m.geom, u.geom)
    WHERE m.dwellings > 0 AND ST_Area(m.geom) > 0
),
abs_exposed AS (
    SELECT s.radius_m, s.poa_code_2021, s.abs_dwellings_exposed
    FROM (
        SELECT a.radius_m, a.poa_code_2021,
               sum(a.dwellings_exposed ORDER BY a.mb_code_2021)::double precision
                   AS abs_dwellings_exposed
        FROM abs_share a
        GROUP BY a.radius_m, a.poa_code_2021
    ) s
    WHERE s.abs_dwellings_exposed > 0
),
counted AS (
    SELECT e.poa_code_2021, e.radius_m, e.buildings_exposed,
           COALESCE(h.hotspots, 0) AS hotspots
    FROM exposed e
    LEFT JOIN hit h
        ON h.radius_m = e.radius_m
       AND h.poa_code_2021 IS NOT DISTINCT FROM e.poa_code_2021
)
SELECT COALESCE(c.poa_code_2021, a.poa_code_2021) AS poa_code_2021,
       COALESCE(c.radius_m, a.radius_m) AS radius_m,
       COALESCE(c.buildings_exposed, 0)::integer AS buildings_exposed,
       COALESCE(c.hotspots, 0)::integer AS hotspots,
       COALESCE(a.abs_dwellings_exposed, 0)::double precision
           AS abs_dwellings_exposed,
       CASE WHEN a.abs_dwellings_exposed > 0
            THEN COALESCE(c.buildings_exposed, 0)::double precision
                 / a.abs_dwellings_exposed
       END AS osm_buildings_per_dwelling
FROM counted c
FULL OUTER JOIN abs_exposed a
    ON a.radius_m = c.radius_m
   AND a.poa_code_2021 IS NOT DISTINCT FROM c.poa_code_2021
ORDER BY 1 NULLS FIRST, 2
