-- OSM buildings per ABS dwelling exposed is a rough measure of OSM coverage. A
-- low ratio means OSM probably misses buildings in the exposed area. A gap is a
-- (poa_code_2021, radius_m, building_version_id) whose ratio in
-- mart.exposure_current is below min_ratio with at least min_dwellings
-- dwellings exposed. A NULL ratio, where no dwellings are exposed, never
-- qualifies.
--
-- The gap is a static property of a Postal Area under one building version, so
-- it is reported once, on the first date it appears. Later dates are not looked
-- at, so a date computed out of order is judged only on earlier dates.
WITH gaps AS (
    SELECT poa_code_2021, radius_m, building_version_id, utc_date,
           buildings_exposed, abs_dwellings_exposed, osm_buildings_per_dwelling
    FROM mart.exposure_current
    WHERE utc_date <= %(utc_date)s::date
      AND osm_buildings_per_dwelling < %(min_ratio)s
      AND abs_dwellings_exposed >= %(min_dwellings)s
),
first_gap AS (
    SELECT poa_code_2021, radius_m, building_version_id,
           min(utc_date) AS first_date
    FROM gaps
    GROUP BY poa_code_2021, radius_m, building_version_id
)
SELECT g.poa_code_2021, g.radius_m, g.buildings_exposed,
       g.abs_dwellings_exposed, g.osm_buildings_per_dwelling
FROM gaps g
JOIN first_gap f
    ON f.poa_code_2021 = g.poa_code_2021
   AND f.radius_m = g.radius_m
   AND f.building_version_id = g.building_version_id
WHERE g.utc_date = %(utc_date)s::date
  AND f.first_date = g.utc_date
ORDER BY g.poa_code_2021, g.radius_m;
