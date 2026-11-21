-- The newest DEA verify window, one row per sensor.
SELECT window_start, window_end, sensor, firms_count, dea_count, matched,
       match_rate, outcome
FROM meta.verify_latest
WHERE (window_end, window_start) = (
    SELECT window_end, window_start
    FROM meta.verify_latest
    ORDER BY window_end DESC, window_start DESC
    LIMIT 1
)
ORDER BY sensor
