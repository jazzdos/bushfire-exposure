-- Restrict mart.exposure_first_reported and mart.exposure_latest.
--
-- The views of 1801 grouped mart.exposure_history by (utc_date, filter_profile,
-- building_version_id) and returned every profile. After a new building
-- version loaded and a date was recomputed, first_reported showed a second
-- version_no 1 that was not reported on the day, and latest returned one set
-- per building version instead of one per date. Jarrod approved this
-- restriction on 2026-12-11.
--
-- Both views now return filter profile default only, one building version per
-- date.
--
-- mart.exposure_first_reported takes the building version of the header in
-- mart.exposure_history_version with the earliest computed_at for the date,
-- breaking ties by ref.building_version extract_date then version_id
-- ascending, at the lowest version_no of that building version. This is the
-- figure reported on the day.
--
-- mart.exposure_latest takes the newest building version recorded for the
-- date, ordered by extract_date descending then version_id descending as
-- mart.exposure_current orders them, at the highest version_no of that
-- building version.
--
-- The views are dropped and created again because the selected rows change
-- while the column list stays the same.

DROP VIEW mart.exposure_first_reported;
DROP VIEW mart.exposure_latest;

CREATE VIEW mart.exposure_first_reported AS
SELECT h.*
FROM mart.exposure_history h
JOIN (
    SELECT s.utc_date, s.building_version_id, min(s.version_no) AS version_no
    FROM mart.exposure_history_version s
    JOIN (
        SELECT DISTINCT ON (hv.utc_date) hv.utc_date, hv.building_version_id
        FROM mart.exposure_history_version hv
        JOIN ref.building_version v ON v.version_id = hv.building_version_id
        WHERE hv.filter_profile = 'default'
        ORDER BY hv.utc_date, hv.computed_at, v.extract_date, v.version_id
    ) first_key USING (utc_date, building_version_id)
    WHERE s.filter_profile = 'default'
    GROUP BY s.utc_date, s.building_version_id
) k USING (utc_date, building_version_id, version_no)
WHERE h.filter_profile = 'default';

CREATE VIEW mart.exposure_latest AS
SELECT h.*
FROM mart.exposure_history h
JOIN (
    SELECT s.utc_date, s.building_version_id, max(s.version_no) AS version_no
    FROM mart.exposure_history_version s
    JOIN (
        SELECT DISTINCT ON (hv.utc_date) hv.utc_date, hv.building_version_id
        FROM mart.exposure_history_version hv
        JOIN ref.building_version v ON v.version_id = hv.building_version_id
        WHERE hv.filter_profile = 'default'
        ORDER BY hv.utc_date, v.extract_date DESC, v.version_id DESC
    ) newest USING (utc_date, building_version_id)
    WHERE s.filter_profile = 'default'
    GROUP BY s.utc_date, s.building_version_id
) k USING (utc_date, building_version_id, version_no)
WHERE h.filter_profile = 'default';
