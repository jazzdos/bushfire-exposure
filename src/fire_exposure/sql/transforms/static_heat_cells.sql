-- Candidate static heat-source cells and each cell's chosen 365-day window.
--
-- Rule (design section 6, False positives). A cell is a 1 km square of
-- EPSG:9473, named ix_iy from floor(x / cell size) and floor(y / cell size).
-- Every row of core.hotspot counts: NRT and SP, every sensor, every SP type,
-- every confidence. Rows reduce to distinct (cell, utc_date) pairs, so many
-- detections on one day count once.
--
-- A window starts on a detection day d and covers utc_date in [d, d + window
-- length), a half-open span of window_days days. A window qualifies when it
-- holds at least min_days distinct detection days and those days fall in at
-- least min_months distinct calendar months. Both tests use the same window.
-- A cell is masked when any of its windows qualifies. SP type 2 rows are
-- counted per cell into sp_type2 and the reason text only; the type flag
-- never triggers a mask by itself.
--
-- Returns one row per candidate cell. The chosen window is the first by
-- qualifying, then window_days, then window_months (all descending), then
-- window_start (ascending), so the choice is deterministic. masked says the
-- chosen window qualifies. max_days is the largest distinct-day count over
-- any window. reason carries no timestamps.
--
-- Candidates: with cell_filter NULL, cells with total_days >= min_days, a cheap
-- prefilter because a cell below it can never qualify. With cell_filter set,
-- exactly the named cells that have detections, so a report can show cells
-- below the threshold.
--
-- Parameters: cell_size_m, window_days, min_days, min_months (integers) and
-- cell_filter (text array or NULL). One SELECT with no trailing semicolon: the
-- mask build embeds it as a subquery and the walkthrough query runs it read
-- only against the same history, so both apply one rule.
WITH hit AS (
    SELECT
        floor(ST_X(geom) / %(cell_size_m)s)::integer AS ix,
        floor(ST_Y(geom) / %(cell_size_m)s)::integer AS iy,
        utc_date,
        type
    FROM core.hotspot
),

cell_day AS (
    SELECT
        ix,
        iy,
        utc_date
    FROM hit
    GROUP BY ix, iy, utc_date
),

candidate AS (
    SELECT
        ix,
        iy,
        count(*) AS total_days
    FROM cell_day
    GROUP BY ix, iy
    HAVING
        CASE
            WHEN %(cell_filter)s::text[] IS NULL
                THEN count(*) >= %(min_days)s
            ELSE (ix::text || '_' || iy::text) = ANY(%(cell_filter)s::text[])
        END
),

type2 AS (
    SELECT
        ix,
        iy,
        count(*) AS sp_type2
    FROM hit
    WHERE type = 2
    GROUP BY ix, iy
),

cand_day AS (
    SELECT
        d.ix,
        d.iy,
        d.utc_date
    FROM cell_day AS d
    INNER JOIN candidate AS c ON d.ix = c.ix AND d.iy = c.iy
),

win AS (
    SELECT
        a.ix,
        a.iy,
        a.utc_date AS window_start,
        count(*) AS window_days,
        count(DISTINCT date_trunc('month', b.utc_date::timestamp)) AS window_months
    FROM cand_day AS a
    INNER JOIN cand_day AS b
        ON
            a.ix = b.ix
            AND a.iy = b.iy
            AND b.utc_date >= a.utc_date
            AND b.utc_date < a.utc_date + %(window_days)s
    GROUP BY a.ix, a.iy, a.utc_date
),

ranked AS (
    SELECT
        *,
        max(window_days) OVER (PARTITION BY ix, iy) AS max_days,
        window_days >= %(min_days)s AND window_months >= %(min_months)s AS qualifies
    FROM win
),

chosen AS (
    SELECT DISTINCT ON (ix, iy)
        ix,
        iy,
        max_days,
        window_start,
        window_days,
        window_months,
        qualifies
    FROM ranked
    ORDER BY
        ix, iy, qualifies DESC, window_days DESC, window_months DESC,
        window_start ASC
)

SELECT
    (ch.ix::text || '_' || ch.iy::text) AS cell_id,
    ch.ix,
    ch.iy,
    c.total_days,
    coalesce(t.sp_type2, 0) AS sp_type2,
    ch.max_days,
    ch.window_start,
    ch.window_days,
    ch.window_months,
    ch.qualifies AS masked,
    (
        'days=' || ch.window_days
        || ' months=' || ch.window_months
        || ' window_start=' || to_char(ch.window_start, 'YYYY-MM-DD')
        || ' sp_type2=' || coalesce(t.sp_type2, 0)
    ) AS reason
FROM chosen AS ch
INNER JOIN candidate AS c ON ch.ix = c.ix AND ch.iy = c.iy
LEFT JOIN type2 AS t ON ch.ix = t.ix AND ch.iy = t.iy
