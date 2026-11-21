-- A geometry column outside EPSG:9473 breaks distance and area maths (ADR
-- 0003). Returns one row per such column in the project schemas. The check does
-- not depend on the date, so utc_date is unused.
SELECT f_table_schema AS table_schema,
       f_table_name AS table_name,
       f_geometry_column AS column_name,
       srid
FROM geometry_columns
WHERE f_table_schema IN ('meta', 'core', 'ref', 'mart')
  AND srid <> 9473
ORDER BY 1, 2, 3;
