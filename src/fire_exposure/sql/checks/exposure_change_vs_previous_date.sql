-- Adapted from accu-tracker/dbt/tests/warn_mass_change_on_one_column.sql at 00f1396
-- A Postal Area's exposed buildings should not jump or collapse from one day to
-- the next. This compares mart.exposure_current for the date with the day
-- before, per (poa_code_2021, radius_m). A key is paired only when it has a row
-- on both dates. A key present on one date only is a fire starting or ending
-- and is not reported. A computed date with no rows is not reported either.
-- A row is returned when the smaller figure is at least min_base, the larger
-- figure is more than min_ratio times the smaller and the absolute change is
-- more than min_abs_change, in either direction.
--
-- The comparison runs only when both dates have a default-profile row in
-- mart.exposure_computed. A date that was never computed has no figure. When
-- either date is not computed, nothing is returned.
WITH both_computed AS (
    SELECT 1 AS ok
    WHERE (SELECT count(DISTINCT utc_date)
           FROM mart.exposure_computed
           WHERE filter_profile = 'default'
             AND utc_date IN (%(utc_date)s::date, %(utc_date)s::date - 1)) = 2
),
current_day AS (
    SELECT poa_code_2021, radius_m, buildings_exposed
    FROM mart.exposure_current
    WHERE utc_date = %(utc_date)s::date
),
previous_day AS (
    SELECT poa_code_2021, radius_m, buildings_exposed
    FROM mart.exposure_current
    WHERE utc_date = %(utc_date)s::date - 1
),
paired AS (
    SELECT c.poa_code_2021, c.radius_m,
           p.buildings_exposed AS previous_buildings_exposed,
           c.buildings_exposed AS buildings_exposed
    FROM current_day c
    JOIN previous_day p
        ON p.poa_code_2021 = c.poa_code_2021 AND p.radius_m = c.radius_m
)
SELECT poa_code_2021, radius_m, previous_buildings_exposed, buildings_exposed
FROM paired
WHERE EXISTS (SELECT 1 FROM both_computed)
  AND least(buildings_exposed, previous_buildings_exposed) >= %(min_base)s
  AND greatest(buildings_exposed, previous_buildings_exposed)
      > %(min_ratio)s * least(buildings_exposed, previous_buildings_exposed)
  AND abs(buildings_exposed - previous_buildings_exposed) > %(min_abs_change)s
ORDER BY poa_code_2021, radius_m;
