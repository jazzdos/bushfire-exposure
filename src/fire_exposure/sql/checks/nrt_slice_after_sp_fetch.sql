-- An SP file replaces NRT data for a sensor-day. If an SP file for the sensor
-- and date was fetched but the slice still holds NRT rows, the SP load has not
-- happened. meta.fetch_log.path is the landed relative path, and an SP file ends
-- in '/<SENSOR>_SP_<date>.csv' under dataset 'firms_<sensor lower>_sp'. The
-- name is matched with right(), not LIKE. One row per slice, using the newest
-- matching SP fetch.
SELECT DISTINCT ON (s.sensor)
       s.sensor,
       s.utc_date,
       s.sha256 AS slice_sha256,
       f.as_of AS sp_as_of
FROM core.hotspot_slice s
CROSS JOIN LATERAL (
    SELECT 'firms_' || lower(s.sensor) || '_sp' AS dataset,
           '/' || s.sensor || '_SP_' || to_char(s.utc_date, 'YYYY-MM-DD')
               || '.csv' AS expected_name
) e
JOIN meta.fetch_log f
    ON f.dataset = e.dataset
   AND right(f.path, length(e.expected_name)) = e.expected_name
WHERE s.product = 'NRT'
  AND s.utc_date = %(utc_date)s::date
ORDER BY s.sensor, f.as_of DESC, f.id DESC;
