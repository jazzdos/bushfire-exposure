-- A day with far more hotspots than the sensor's history suggests a bad load
-- or a duplicated file. For each sensor, this compares the date's hotspot count
-- with the percentile_cont(percentile) of its daily counts on strictly earlier
-- dates. Daily counts start from core.hotspot_slice, so a day with no
-- detections counts as 0. A sensor is judged only when its history has at least
-- min_history_days days.
WITH daily AS (
    SELECT s.sensor, s.utc_date, count(h.hotspot_id) AS hotspots
    FROM core.hotspot_slice s
    LEFT JOIN core.hotspot h
        ON h.sensor = s.sensor AND h.utc_date = s.utc_date
    GROUP BY s.sensor, s.utc_date
),
history AS (
    SELECT sensor,
           percentile_cont(%(percentile)s) WITHIN GROUP (ORDER BY hotspots)
               AS history_percentile,
           count(*) AS history_days
    FROM daily
    WHERE utc_date < %(utc_date)s::date
    GROUP BY sensor
)
SELECT d.sensor, d.utc_date, d.hotspots, h.history_percentile, h.history_days
FROM daily d
JOIN history h USING (sensor)
WHERE d.utc_date = %(utc_date)s::date
  AND h.history_days >= %(min_history_days)s
  AND d.hotspots > h.history_percentile
ORDER BY d.sensor;
