# Exposure query plans: production form against a dissolved buffer

Superseded for the production decision by `docs/research/2026-11-28-exposure-join-order.md` (st-845d). The dissolved form was rejected for dense dates, and production keeps the pair form with the mesh_block join moved after DISTINCT. The measurements below are unchanged.

## Question and decision rule

Two forms of the buildings-exposed count are compared with `EXPLAIN (ANALYZE, BUFFERS)` on a real fire day. The faster form by median warm time is kept (design section 6, Exposure definition, last bullet).

The production form is the st-38b3 form in `src/fire_exposure/sql/transforms/exposure_daily.sql`: `passing_set` and `nearby` are MATERIALIZED CTEs, and `exposed` takes DISTINCT over the building GiST matches. It replaced the S16 EXISTS semi-join with `ST_DWithin` before this comparison. The story title (st-694b) still says EXISTS because the CLI cannot retitle a story.

The challenger is a dissolved daily buffer: one buffer geometry per radius, unioned over the passing hotspots, intersected with the buildings.

## Setup

- Date: 2021-02-02 (UTC), the date st-38b3 timed, so the figures can be set side by side.
- Hotspots: 533 raw WA hotspots, 518 passing without the static heat-source mask and 517 passing with it. The mask removed 1 hotspot (`ref.static_heat_source` holds 60 rows). The instrument, confidence and type filters removed 15. Both passing counts clear the 200 minimum.
- Parameters as bound, matching the default profile in `profiles.toml` and the values `exposure.py` passes:
  - radii `ARRAY[1000,5000,10000]`
  - `viirs_confidence` `ARRAY['n','h']`
  - `modis_min_confidence_pct` 30
  - `sp_excluded_types` `ARRAY[1,3]`
  - `apply_static_mask` true
  - `utc_date` `'2021-02-02'`
  - `building_version_id` 1
- Building version 1, `extract_date` 2026-11-21, 388631 rows (`current_building_version` returns 1).
- Software: PostgreSQL 17.5, PostGIS 3.5.2 (GEOS 3.9.0, PROJ 7.2.1).
- Settings: `shared_buffers` 512MB, `work_mem` 32MB, `max_parallel_workers_per_gather` 2, `effective_cache_size` 4GB.
- Run times: the timed runs and plan captures ran on 2026-11-23 between 13:38Z and 13:42Z, outside the 02:10Z to 04:00Z block that holds the daily tick. The variant B diff ran at 14:09:50Z to 14:10:01Z.
- Checks before and after the timed runs, repeated after the last run: the Dagster `runs` table had 0 runs in STARTED, STARTING, QUEUED or CANCELING, and `pg_stat_activity` on `exposure` had 0 active statements. The same Dagster check preceded the variant B diff.
- All calls were read-only: a read-only default transaction (`default_transaction_read_only=on`) and a statement timeout of 600 s. They ran by `psql` inside the postgis container, over `docker -H ssh://luminosity`. Nothing was written to luminosity or to the repo, and the repo SQL file was not edited. The statements were generated with the parameters above as literals.

## What was compared

The comparison covers the buildings-exposed counting part of each form, which ends in `poa_code_2021, radius_m, buildings_exposed`. Two parts of the transform are left out:

- The `hotspots` column. The dissolved form unions the buffers, so it cannot say how many distinct hotspots lie near the counted buildings. Only the production form can produce it.
- The shared dwellings (ABS) step. It already uses a dissolved buffer (`buffer_union`) in both forms, so it would cost the same on either side.

Only `buildings_exposed` is compared in the equivalence diff. The full production SELECT is timed once as a reference, beside the st-38b3 figures.

## The two forms

### Production counting part

`passing` is the date's hotspots after the filter profile and the static mask. `passing_set` copies it into a MATERIALIZED CTE, which has no index, so the only indexed path is a nested loop that probes the building GiST index once per passing hotspot and radius. `nearby` holds one row per (radius, building, hotspot) match, including the join to `mesh_block` for the Postal Area. `exposed` takes DISTINCT (radius, building, Postal Area) over `nearby` and counts per radius and Postal Area.

```sql
WITH radius AS (
    SELECT unnest(ARRAY[1000,5000,10000]::integer[]) AS radius_m
),
passing AS NOT MATERIALIZED (
    SELECT h.hotspot_id, h.geom
    FROM core.hotspot h
    WHERE h.utc_date = '2021-02-02'::date
      AND (
          (upper(h.instrument) = 'VIIRS'
           AND lower(btrim(h.confidence)) = ANY (ARRAY['n','h']::text[]))
          OR (upper(h.instrument) = 'MODIS'
              AND h.confidence_pct >= 30::double precision)
      )
      AND (h.type IS NULL OR h.type <> ALL (ARRAY[1,3]::smallint[]))
      AND NOT (
          true::boolean
          AND EXISTS (
              SELECT 1 FROM ref.static_heat_source s
              WHERE ST_Intersects(s.geom, h.geom)
          )
      )
),
version_building AS NOT MATERIALIZED (
    SELECT b.osm_type, b.osm_id, b.geom, m.poa_code_2021
    FROM ref.building b
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = b.mb_code_2021
    WHERE b.version_id = 1::integer
),
passing_set AS MATERIALIZED (
    SELECT p.hotspot_id, p.geom
    FROM passing p
),
nearby AS MATERIALIZED (
    SELECT r.radius_m, vb.osm_type, vb.osm_id, vb.poa_code_2021, p.hotspot_id
    FROM passing_set p
    CROSS JOIN radius r
    JOIN version_building vb ON ST_DWithin(vb.geom, p.geom, r.radius_m)
),
exposed AS (
    SELECT d.radius_m, d.poa_code_2021, count(*) AS buildings_exposed
    FROM (
        SELECT DISTINCT n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
        FROM nearby n
    ) d
    GROUP BY d.radius_m, d.poa_code_2021
)
SELECT poa_code_2021, radius_m, buildings_exposed FROM exposed ORDER BY 1 NULLS FIRST, 2
```

### Dissolved form

Each radius gets one geometry: the buffers of all passing hotspots at that radius are collected and unioned (`ST_UnaryUnion(ST_Collect(ST_Buffer(...)))`). Buildings are then matched to that geometry with `ST_Intersects`, deduplicated by DISTINCT (radius, building, Postal Area) and counted. The `radius`, `passing` and `version_building` CTEs are the same as above. Two variants were run:

- Variant A joins the buildings to the dissolved geometry directly.
- Variant B first cuts the dissolved geometry into pieces with `ST_Subdivide(geom, 256)` (at most 256 vertices per piece) so that each GiST probe tests a small polygon.

Variant B as run:

```sql
WITH radius AS ( ...as above... ),
passing AS NOT MATERIALIZED ( ...as above... ),
version_building AS NOT MATERIALIZED ( ...as above... ),
dissolved AS MATERIALIZED (
    SELECT r.radius_m,
           ST_UnaryUnion(ST_Collect(ST_Buffer(p.geom, r.radius_m, 'quad_segs=32'))) AS geom
    FROM passing p CROSS JOIN radius r
    GROUP BY r.radius_m
),
subdivided AS MATERIALIZED (SELECT radius_m, ST_Subdivide(geom, 256) AS geom FROM dissolved),
exposed AS (
    SELECT d.radius_m, d.poa_code_2021, count(*) AS buildings_exposed
    FROM (
        SELECT DISTINCT u.radius_m, vb.osm_type, vb.osm_id, vb.poa_code_2021
        FROM subdivided u JOIN version_building vb ON ST_Intersects(vb.geom, u.geom)
    ) d
    GROUP BY 1, 2
)
SELECT poa_code_2021, radius_m, buildings_exposed FROM exposed ORDER BY 1 NULLS FIRST, 2
```

Variant A differs in two places only. It has no `subdivided` CTE, and its `exposed` CTE reads `FROM dissolved u JOIN version_building vb ON ST_Intersects(vb.geom, u.geom)`.

### The equivalence trap and the quad_segs ladder

`ST_Buffer` returns an inscribed polygon: a circle approximated by straight segments, with every vertex on the circle. A building in the sliver between a segment and the true circle is within `ST_DWithin` distance of the hotspot but outside the buffer polygon, so `ST_Intersects` against the buffer can count fewer buildings than `ST_DWithin`. More segments per quarter circle (`quad_segs`) shrink the sliver. The ladder was run on variant A, stopping at the first setting with no differing rows:

| quad_segs | differing rows | compared rows | wall time |
|---|---|---|---|
| 8 | 8 | 22 | 13 s |
| 32 | 0 | 22 | 11 s |

The dissolved count was lower than the production count in all 8 differing rows at quad_segs 8:

| radius_m | poa_code_2021 | production | dissolved |
|---|---|---|---|
| 10000 | 6056 | 2653 | 2621 |
| 10000 | 6055 | 897 | 890 |
| 10000 | 6081 | 82 | 76 |
| 5000 | 6056 | 775 | 771 |
| 1000 | 6069 | 362 | 360 |
| 10000 | 6260 | 108 | 107 |
| 5000 | 6069 | 1767 | 1766 |
| 5000 | 6055 | 38 | 37 |

quad_segs 32 gave zero differing rows, so the planned 128 and 256 steps were not run. quad_segs 32 is the setting used for every timing below.

## Equivalence check

The diff joins both forms' per Postal Area and radius counts with a full outer join and counts the rows where the counts are distinct, treating a missing row as 0. `<production counting statement>` and `<dissolved B statement>` stand for the two statements above, unchanged.

```sql
WITH prod AS (
    <production counting statement>
),
dis AS (
    <dissolved B statement>
)
SELECT count(*) FILTER (WHERE COALESCE(p.buildings_exposed,0) IS DISTINCT FROM COALESCE(d.buildings_exposed,0)) AS differing_rows,
       count(*) AS compared_rows,
       sum(p.buildings_exposed) AS prod_buildings,
       sum(d.buildings_exposed) AS dis_buildings
FROM prod p FULL OUTER JOIN dis d
  ON p.radius_m = d.radius_m
 AND p.poa_code_2021 IS NOT DISTINCT FROM d.poa_code_2021;
```

Result for variant B (ST_Subdivide 256, quad_segs 32): differing_rows 0, compared_rows 22, prod_buildings 10773, dis_buildings 10773.

The ladder above used the same diff with variant A as `dis` and without the two `sum` columns. Variant B was diffed once, with the result above. Only `buildings_exposed` was compared; hotspots and dwellings were not.

## Timings

Execution times in ms, three runs each, with `EXPLAIN (ANALYZE, BUFFERS)` captured on every run. The median is the middle value of the three.

| Form | Run 1 | Run 2 | Run 3 | Median | Planning time (3 runs) |
|---|---|---|---|---|---|
| Production counting part | 9705.070 | 9712.738 | 9297.899 | 9705.070 | 10.759, 11.162, 11.676 |
| Dissolved A (no subdivide, quad_segs 32) | 2016.770 | 1905.273 | 1816.783 | 1905.273 | 11.032, 11.699, 10.871 |
| Dissolved B (ST_Subdivide 256, quad_segs 32) | 922.023 | 986.572 | 911.426 | 922.023 | 10.952, 10.802, 10.813 |
| Production full SELECT (reference only) | 13618.522 | 11576.681 | 11613.008 | 11613.008 | 12.936, 11.475, 11.893 |

References from st-38b3 (walkthrough 45), full production SELECT: 10.94 s for 2021-02-02 with 518 passing hotspots, and 5.44 s for 2026-11-17. The full SELECT here took 11.61 s median with 517 passing hotspots. Its first run, 13.6 s, was an outlier.

Median ratios against the production counting part: variant B is 10.5 times faster (9705.070 ms against 922.023 ms), variant A is 5.1 times faster (9705.070 ms against 1905.273 ms). Variant B is 2.1 times faster than variant A.

## Plans

### Production counting part (run 1, the median run)

```
 Sort  (cost=15350.37..15350.87 rows=200 width=44) (actual time=9693.168..9693.172 rows=22 loops=1)
   Sort Key: exposed.poa_code_2021 NULLS FIRST, exposed.radius_m
   Sort Method: quicksort  Memory: 25kB
   Buffers: shared hit=4192550, temp written=11843
   CTE passing_set
     ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h  (cost=0.42..12965.29 rows=1 width=73) (actual time=0.153..10.860 rows=517 loops=1)
           Index Cond: (utc_date = '2021-02-02'::date)
           Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 1)))
           Rows Removed by Filter: 16
           Buffers: shared hit=991
           SubPlan 1
             ->  Index Scan using static_heat_source_geom_gist on static_heat_source s  (cost=0.14..20.65 rows=1 width=0) (actual time=0.008..0.008 rows=0 loops=518)
                   Index Cond: (geom && h.geom)
                   Filter: st_intersects(geom, h.geom)
                   Buffers: shared hit=519
   CTE nearby
     ->  Nested Loop Left Join  (cost=5.00..2327.87 rows=1166 width=51) (actual time=0.315..8012.504 rows=1347552 loops=1)
           Buffers: shared hit=4192544
           ->  Nested Loop  (cost=4.71..1927.37 rows=1166 width=58) (actual time=0.283..2108.149 rows=1347552 loops=1)
                 Buffers: shared hit=149888
                 ->  Nested Loop  (cost=0.00..0.08 rows=3 width=68) (actual time=0.161..14.355 rows=1551 loops=1)
                       Buffers: shared hit=991
                       ->  CTE Scan on passing_set p  (cost=0.00..0.02 rows=1 width=64) (actual time=0.157..11.314 rows=517 loops=1)
                             Buffers: shared hit=991
                       ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=0.002..0.004 rows=3 loops=517)
                             ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=0.000..0.000 rows=1 loops=517)
                 ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.144..1.239 rows=869 loops=1551)
                       Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, ((unnest('{1000,5000,10000}'::integer[])))::double precision))
                       Rows Removed by Filter: 350
                       Heap Blocks: exact=126722
                       Buffers: shared hit=148897
                       ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.131..0.131 rows=1219 loops=1551)
                             Index Cond: (geom && st_expand(p.geom, ((unnest('{1000,5000,10000}'::integer[])))::double precision))
                             Buffers: shared hit=22175
           ->  Index Scan using mesh_block_pkey on mesh_block m  (cost=0.29..0.34 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=1347552)
                 Index Cond: (mb_code_2021 = b.mb_code_2021)
                 Buffers: shared hit=4042656
   ->  Subquery Scan on exposed  (cost=45.57..49.57 rows=200 width=44) (actual time=9693.118..9693.124 rows=22 loops=1)
         Buffers: shared hit=4192544, temp written=11843
         ->  HashAggregate  (cost=45.57..47.57 rows=200 width=44) (actual time=9693.117..9693.121 rows=22 loops=1)
               Group Key: n.radius_m, n.poa_code_2021
               Batches: 1  Memory Usage: 40kB
               Buffers: shared hit=4192544, temp written=11843
               ->  HashAggregate  (cost=34.98..38.83 rows=385 width=52) (actual time=9689.891..9691.455 rows=10773 loops=1)
                     Group Key: n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
                     Batches: 1  Memory Usage: 1425kB
                     Buffers: shared hit=4192544, temp written=11843
                     ->  CTE Scan on nearby n  (cost=0.00..23.32 rows=1166 width=52) (actual time=0.317..8839.870 rows=1347552 loops=1)
                           Buffers: shared hit=4192544, temp written=11843
 Planning:
   Buffers: shared hit=565
 Planning Time: 10.759 ms
 Execution Time: 9705.070 ms
```

Reading the plan: the `nearby` CTE accounts for 8012 ms of the 9693 ms at the top. Its Bitmap Index Scan on `building_v1_geom_idx` runs 1551 times (517 hotspots by 3 radii), and the Bitmap Heap Scan returns 869 rows per loop, 1,347,552 matches in total. Each match then does an Index Scan on `mesh_block_pkey` (loops=1347552, 4,042,656 buffer hits), and the two DISTINCT and GROUP BY levels collapse the 1,347,552 rows to 10,773 buildings and then 22 groups. The planner estimated 1166 rows for `nearby` and 1 row for `passing_set`, against 1,347,552 and 517 actual. All buffer accesses are shared hits with no reads, and `temp written=11843` shows `nearby` spilling to temporary storage.

### Dissolved variant B (run 1, the median run)

```
 Sort  (cost=1680122.70..1680222.70 rows=40000 width=17) (actual time=891.167..891.176 rows=22 loops=1)
   Sort Key: exposed.poa_code_2021 NULLS FIRST, exposed.radius_m
   Sort Method: quicksort  Memory: 25kB
   Buffers: shared hit=8891
   CTE dissolved
     ->  GroupAggregate  (cost=12965.38..13042.68 rows=3 width=36) (actual time=666.484..802.857 rows=3 loops=1)
           Group Key: (unnest('{1000,5000,10000}'::integer[]))
           Buffers: shared hit=1015
           ->  Sort  (cost=12965.38..12965.39 rows=3 width=36) (actual time=598.835..599.106 rows=1551 loops=1)
                 Sort Key: (unnest('{1000,5000,10000}'::integer[]))
                 Sort Method: quicksort  Memory: 133kB
                 Buffers: shared hit=1015
                 ->  Nested Loop  (cost=0.42..12965.36 rows=3 width=36) (actual time=594.451..598.613 rows=1551 loops=1)
                       Buffers: shared hit=1015
                       ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h  (cost=0.42..12965.29 rows=1 width=32) (actual time=594.437..598.115 rows=517 loops=1)
                             Index Cond: (utc_date = '2021-02-02'::date)
                             Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 1)))
                             Rows Removed by Filter: 16
                             Buffers: shared hit=1015
                             SubPlan 1
                               ->  Index Scan using static_heat_source_geom_gist on static_heat_source s  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=518)
                                     Index Cond: (geom && h.geom)
                                     Filter: st_intersects(geom, h.geom)
                                     Buffers: shared hit=543
                       ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=0.000..0.001 rows=3 loops=517)
                             ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=0.000..0.000 rows=1 loops=517)
   CTE subdivided
     ->  ProjectSet  (cost=0.00..52.58 rows=3000 width=36) (actual time=669.734..806.924 rows=20 loops=1)
           Buffers: shared hit=1015
           ->  CTE Scan on dissolved  (cost=0.00..0.06 rows=3 width=36) (actual time=666.494..802.893 rows=3 loops=1)
                 Buffers: shared hit=1015
   ->  Subquery Scan on exposed  (cost=1663169.90..1663969.90 rows=40000 width=17) (actual time=890.910..891.083 rows=22 loops=1)
         Buffers: shared hit=8885
         ->  HashAggregate  (cost=1663169.90..1663569.90 rows=40000 width=17) (actual time=890.906..891.075 rows=22 loops=1)
               Group Key: u.radius_m, m.poa_code_2021
               Batches: 1  Memory Usage: 1561kB
               Buffers: shared hit=8885
               ->  HashAggregate  (cost=1617445.04..1642766.78 rows=1165893 width=19) (actual time=886.559..889.410 rows=10773 loops=1)
                     Group Key: u.radius_m, b.osm_type, b.osm_id, m.poa_code_2021
                     Planned Partitions: 4  Batches: 1  Memory Usage: 13329kB
                     Buffers: shared hit=8885
                     ->  Hash Left Join  (cost=4303.03..1527817.01 rows=1165893 width=19) (actual time=687.457..880.066 rows=10773 loops=1)
                           Hash Cond: (b.mb_code_2021 = m.mb_code_2021)
                           Buffers: shared hit=8885
                           ->  Nested Loop  (cost=0.28..1520453.50 rows=1165893 width=26) (actual time=670.126..859.338 rows=10773 loops=1)
                                 Buffers: shared hit=5557
                                 ->  CTE Scan on subdivided u  (cost=0.00..60.00 rows=3000 width=36) (actual time=669.739..807.004 rows=20 loops=1)
                                       Buffers: shared hit=1015
                                 ->  Index Scan using building_v1_geom_idx on building_v1 b  (cost=0.28..506.41 rows=39 width=200) (actual time=0.095..2.566 rows=539 loops=20)
                                       Index Cond: (geom && u.geom)
                                       Filter: ((version_id = 1) AND st_intersects(geom, u.geom))
                                       Rows Removed by Filter: 165
                                       Buffers: shared hit=4542
                           ->  Hash  (cost=3761.22..3761.22 rows=43322 width=17) (actual time=17.065..17.066 rows=43322 loops=1)
                                 Buckets: 65536  Batches: 1  Memory Usage: 2586kB
                                 Buffers: shared hit=3328
                                 ->  Seq Scan on mesh_block m  (cost=0.00..3761.22 rows=43322 width=17) (actual time=0.025..9.768 rows=43322 loops=1)
                                       Buffers: shared hit=3328
 Planning:
   Buffers: shared hit=564
 Planning Time: 10.952 ms
 JIT:
   Functions: 53
   Options: Inlining true, Optimization true, Expressions true, Deforming true
   Timing: Generation 2.711 ms (Deform 1.179 ms), Inlining 93.215 ms, Optimization 296.888 ms, Emission 204.214 ms, Total 597.029 ms
 Execution Time: 922.023 ms
```

Reading the plan: the 3 dissolved geometries are built from the 1551 hotspot and radius rows (the GroupAggregate finishes at 802.857 ms) and `ST_Subdivide` turns them into 20 pieces. The building GiST index is probed 20 times (539 rows per probe, 165 more rows removed by the `st_intersects` filter), giving 10,773 rows, the same count the production plan reaches after DISTINCT, against 1,347,552 for the production `nearby`. `mesh_block` is read once with a Seq Scan (43,322 rows) and hash joined instead of probed per match. The planner estimated 3000 rows for `subdivided` and 1,165,893 for the building join, against 20 and 10,773 actual, and the whole plan used 8891 shared buffer hits with no reads. The JIT section reports 597.029 ms in total, and the hotspot Index Scan shows its first row at 594.437 ms.

The production plan also shows where the `nearby` time goes. The building join alone finishes at 2108 ms, and the per-match `mesh_block_pkey` probe takes the node to 8012 ms, so about 5.9 s of the 8.0 s is the mesh_block join placed above 1,347,552 matches. That is a join-order cost in its own right, separate from the building enumeration.

## Decision

The dissolved form wins, in variant B (ST_Subdivide 256, quad_segs 32). Its median warm time is 922.023 ms against 9705.070 ms for the production counting part, 10.5 times faster, a margin far above any small threshold. Variant A at 1905.273 ms is 5.1 times faster than production. The equivalence diff for variant B shows 0 differing rows of 22 compared rows, with 10,773 buildings on each side.

Follow-up story st-845d, "Switch the exposure building count to the dissolved-buffer form", switches the exposure transform to the dissolved form. This note changes no code.

st-845d did not switch to the dissolved form; the decision and its figures are in `docs/research/2026-11-28-exposure-join-order.md`.

## Limits

- One date (2021-02-02, 517 passing hotspots), one machine (luminosity, a single CPU PostgreSQL), one building version (version 1). The cost of each form depends on hotspot density and on the buildings near the hotspots, so the margin on a dense NRT date (2026-11-17 had 4357 passing hotspots at st-38b3) was not measured.
- Equality at quad_segs 32 is shown for one date. An inscribed buffer can still miss a building at the circle edge on another date. The switch in st-845d therefore needs a construction that is exact by design (for example an enlarged buffer prefilter plus an `ST_DWithin` recheck) or zero differences on every loaded date.
- The dissolved form gives only `buildings_exposed`. The switched SQL must still produce the `hotspots` column and the ABS dwelling figures.
- Variant B's plans show about 560 to 600 ms of JIT compile, about 60 percent of its execution time (597.029 ms of 922.023 ms in run 1). No other form's plans have a JIT section.
- The 10.5 times gain is for the counting part only and does not carry over to the full daily SELECT as it stands. The `hotspots` column is computed as `count(DISTINCT hotspot_id)` over `nearby`, so while hotspots is computed that way the 1,347,552-row enumeration stays in the full SELECT. The gain reaches the full SELECT only if hotspots is computed without `nearby`. Placing the mesh_block join after the dissolved or DISTINCT step, instead of per match, would remove about 5.9 s of the production `nearby` time on its own.
- Timings are warm: the three runs of each form ran back to back, and the plans show shared buffer hits only.
