-- meta.verify records the weekly comparison of FIRMS VIIRS detections with
-- Digital Earth Australia (DEA) detections: one row per (window, sensor) per
-- verification run.
--
-- The table is append only. A re-check of a window adds a new row and never
-- updates or deletes an old one, so a 'missed' row (DEA could not be reached)
-- stays on record after a later run fills the gap. The newest row for a
-- window and sensor wins; meta.verify_latest returns exactly those rows.
--
-- The window is half open: [window_start, window_end) in UTC dates, seven
-- days long, so consecutive windows share no day.
--
-- outcome is 'pass' or 'advisory' when the comparison ran, or 'missed' when it
-- did not, in which case all four figures are NULL. match_rate is NULL only
-- when firms_count is 0.

CREATE TABLE meta.verify (
    verify_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES meta.run (run_id),
    window_start date NOT NULL,
    window_end date NOT NULL,
    sensor text NOT NULL CHECK (sensor <> ''),
    firms_count integer,
    dea_count integer,
    matched integer,
    match_rate double precision,
    outcome text NOT NULL CHECK (outcome IN ('pass', 'advisory', 'missed')),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT verify_window_check CHECK (window_end = window_start + 7),
    CONSTRAINT verify_missed_check CHECK (
        (outcome = 'missed')
        = (firms_count IS NULL AND dea_count IS NULL
           AND matched IS NULL AND match_rate IS NULL)
    ),
    CONSTRAINT verify_counts_check CHECK (
        outcome = 'missed'
        OR (firms_count >= 0 AND dea_count >= 0
            AND matched BETWEEN 0 AND firms_count)
    ),
    CONSTRAINT verify_rate_check CHECK (
        outcome = 'missed'
        OR (firms_count = 0 AND match_rate IS NULL)
        OR (firms_count > 0
            AND match_rate IS NOT NULL
            AND abs(match_rate - matched::double precision / firms_count) < 1e-9)
    )
);

CREATE INDEX verify_window_sensor_idx
    ON meta.verify (window_start, window_end, sensor, verify_id DESC);

CREATE VIEW meta.verify_latest AS
SELECT DISTINCT ON (window_start, window_end, sensor)
    verify_id, run_id, window_start, window_end, sensor, firms_count,
    dea_count, matched, match_rate, outcome, recorded_at
FROM meta.verify
ORDER BY window_start, window_end, sensor, verify_id DESC;
