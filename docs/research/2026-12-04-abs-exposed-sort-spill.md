# abs_exposed sort spill: sum the mesh block shares from a materialized CTE

## Question and decision

st-845d's timing runs on luminosity on 2026-11-28 (release `d6e082b`, building version 1, default profile) showed that the `abs_exposed` branch of `src/fire_exposure/sql/transforms/exposure_daily.sql` takes 4.1 to 5.8 s per warm run on 2026-11-17 (4294 passing hotspots), 74 to 84 percent of the statement's Execution Time. In every plan the branch is an Incremental Sort with two pre-sorted groups that spills to disk (external merge, peak 419,328 kB), under a GroupAggregate that evaluates `ST_Covers` for each mesh block against the dissolved buffer. Its run-to-run range, 1.7 s in production, was larger than the whole saving of st-845d (see `docs/research/2026-11-28-exposure-join-order.md`). st-970e was filed to remove the spill. Its acceptance criteria:

- AC1: three warm `EXPLAIN (ANALYZE, BUFFERS)` runs on luminosity for 2026-11-17 show no disk spill in the `abs_exposed` branch.
- AC2: the median whole-statement Execution Time of those runs, on 2026-11-17 and on 2021-02-02, is lower than for the release in production at measurement time.
- AC3: a read-only diff on luminosity shows `abs_dwellings_exposed` and `osm_buildings_per_dwelling` identical to production on every date from 2020-07-01 to 2021-06-30 and every NRT date in `mart.exposure_current`.
- AC4: `uv run pytest -q` passes and the walkthrough exists with the four H2 sections.

Decision. The per-mesh-block dwellings share, `dwellings * share inside the union`, is computed once per radius in a new `abs_share` CTE declared `AS MATERIALIZED`. `abs_exposed` then sums those numbers per Postal Area with `sum(dwellings_exposed ORDER BY mb_code_2021)`. The terms, their order and the aggregate are the same as before, so every total is the same to the bit, and the sort that feeds the sum now carries four narrow columns in place of a mesh block geometry and a copy of the dissolved buffer.

Outcome. AC1 passes: none of the three counted new runs on 2026-11-17 has a spill, where production and the st-845d form show a 419,328 kB peak in every counted run. AC2 passes: the median Execution Time is 4077.3 ms against 5455.0 ms for production on 2026-11-17, and 3412.0 ms against 11247.2 ms on 2021-02-02. AC3 passes: 382 dates compared, 40,355 rows on each side, 0 differing rows. AC4 is covered by the gates and the walkthrough `docs/walkthroughs/54-abs-exposed-sort-spill.md`; the two tests that guard the change are under Exactness.

## Cause

An ordered aggregate evaluates its argument after it sorts its input. `abs_exposed` was one aggregate over the join of `buffer_union` and `ref.mesh_block`, written as `sum(m.dwellings * CASE WHEN ST_Covers(u.geom, m.geom) ... END ORDER BY m.mb_code_2021)`. The argument contains `m.geom` and `u.geom`, so the rows that PostgreSQL sorts before the aggregate carry both. `u.geom` is the radius's dissolved buffer, one large geometry that every mesh block row of that radius repeats. The sort therefore holds a mesh block polygon and a copy of the dissolved buffer for each of the 7,593 rows (width 801 in the planner's estimate), and on 2026-11-17 the larger of its two pre-sorted groups needed 419 MB of temporary files.

The local plans on the test fixture show the same shape. `EXPLAIN (VERBOSE)` of the st-845d SQL, in the test database with a hotspot day that gives the sort enough rows, has this Incremental Sort:

```
Incremental Sort, Sort Key: r.radius_m, m.poa_code_2021, m.mb_code_2021
  Output: r.radius_m
  Output: m.poa_code_2021
  Output: m.dwellings
  Output: (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))
  Output: m.geom
  Output: m.mb_code_2021
```

The sort outputs `m.geom` and the `st_unaryunion` expression for every row. With the change, the sort over the same data is:

```
Sort, Sort Key: a.radius_m, a.poa_code_2021, a.mb_code_2021
  Output: a.radius_m
  Output: a.poa_code_2021
  Output: a.dwellings_exposed
  Output: a.mb_code_2021
```

Rows were equal to the base in both runs (6 rows each). The test `test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum` asserts this: no sort keyed on `poa_code_2021` or `mb_code_2021` outputs a geometry column or the union expression, and a sort keyed on `mb_code_2021` still exists, so the test cannot pass by the ordered aggregate disappearing.

## Options weighed

- A materialized share CTE. Chosen. `abs_share AS MATERIALIZED` computes the per-mesh-block numbers once, and the ordered sum reads a CTE whose rows are `(radius_m, poa_code_2021, mb_code_2021, dwellings_exposed)`. The sort has nothing to carry but those four columns. On 2026-11-17 `abs_share` holds 7,593 rows and the sort is a quicksort in 608kB.
- The same CTE not materialized. The planner inlines it and the plan returns to the base shape: on the local fixture the plan was identical to the base plan, with the Incremental Sort keyed `r.radius_m, m.poa_code_2021, m.mb_code_2021` outputting `m.geom` and the union again. MATERIALIZED is what keeps the geometry out of the sort, and the SQL header says so.
- `enable_presorted_aggregate` off. The planner then sorts by `(radius, Postal Area)` and the aggregate sorts within groups itself. On the local fixture the Incremental Sort keyed `r.radius_m, m.poa_code_2021` still outputs `m.geom` and the union, so the geometry is still carried. It is also a session setting that the pipeline would have to set around one statement.
- HashAggregate without `ORDER BY`. This avoids the sort, but float addition is not associative: the sum would follow the order in which the plan delivers rows, which depends on the plan, the data and the parallel settings. The totals would not be bit-identical to production, and history appends a version whenever the content hash changes, so the hashes would churn.
- A `work_mem` raise. The sort needs more than the 419 MB peak to stay in memory, the size grows with the hotspot count, and `shared_buffers` is 512MB on a host that runs other services. `work_mem` is 32MB. No setting is changed by this story.

## The change

Only `src/fire_exposure/sql/transforms/exposure_daily.sql` changed in SQL, as the diff against main (`46802e7`) below. The parameters, `radius`, `passing`, `passing_set`, `buffer_union`, `nearby`, `exposed`, `hit`, `counted` and the final SELECT are unchanged. The `passing` CTE is untouched because the publish SQL copies it word for word.

```diff
@@ -63,6 +63,18 @@
 -- st-845d also timed a dissolved buffer and kept this pair form; see
 -- docs/research/2026-11-28-exposure-join-order.md.
 --
+-- abs_share is MATERIALIZED. It computes each mesh block's exposed dwellings,
+-- dwellings times its share inside the union, once per radius, and
+-- abs_exposed sums those numbers per Postal Area in mb_code_2021 order, so the
+-- float total does not depend on the plan. The aggregate evaluates its argument
+-- after sorting its input rows, so with the share computed inside sum() every
+-- sorted row carried its mesh block geometry and a copy of the radius's
+-- dissolved buffer: on 2026-11-17 (4294 passing hotspots) that sort spilled
+-- about 419 MB to disk. Without MATERIALIZED the planner inlines abs_share and
+-- the geometry returns to the sort. The terms and their order are unchanged,
+-- so every total is the same to the bit. See
+-- docs/research/2026-12-04-abs-exposed-sort-spill.md.
+--
 -- Psycopg parses the whole text, so a percent sign may appear only in a named
 -- placeholder, and comments follow the same rule.
 
@@ -128,23 +140,26 @@ buffer_union AS (
     CROSS JOIN radius r
     GROUP BY r.radius_m
 ),
+abs_share AS MATERIALIZED (
+    SELECT u.radius_m, m.poa_code_2021, m.mb_code_2021,
+           m.dwellings * CASE
+               WHEN ST_Covers(u.geom, m.geom) THEN 1.0
+               ELSE ST_Area(ST_Intersection(m.geom, u.geom))
+                    / ST_Area(m.geom)
+           END AS dwellings_exposed
+    FROM buffer_union u
+    JOIN ref.mesh_block m
+        ON m.geom IS NOT NULL AND ST_Intersects(m.geom, u.geom)
+    WHERE m.dwellings > 0 AND ST_Area(m.geom) > 0
+),
 abs_exposed AS (
     SELECT s.radius_m, s.poa_code_2021, s.abs_dwellings_exposed
     FROM (
-        SELECT u.radius_m, m.poa_code_2021,
-               sum(
-                   m.dwellings * CASE
-                       WHEN ST_Covers(u.geom, m.geom) THEN 1.0
-                       ELSE ST_Area(ST_Intersection(m.geom, u.geom))
-                            / ST_Area(m.geom)
-                   END
-                   ORDER BY m.mb_code_2021
-               )::double precision AS abs_dwellings_exposed
-        FROM buffer_union u
-        JOIN ref.mesh_block m
-            ON m.geom IS NOT NULL AND ST_Intersects(m.geom, u.geom)
-        WHERE m.dwellings > 0 AND ST_Area(m.geom) > 0
-        GROUP BY u.radius_m, m.poa_code_2021
+        SELECT a.radius_m, a.poa_code_2021,
+               sum(a.dwellings_exposed ORDER BY a.mb_code_2021)::double precision
+                   AS abs_dwellings_exposed
+        FROM abs_share a
+        GROUP BY a.radius_m, a.poa_code_2021
     ) s
     WHERE s.abs_dwellings_exposed > 0
 ),
```

## Exactness

The new SQL returns the same value for every term and adds them in the same order.

- Same terms. `abs_share` holds one row per (radius, mesh block): `buffer_union` has one row per radius, the join is on the mesh block, and `ref.mesh_block` has the primary key `mb_code_2021`. Each term is `dwellings * CASE WHEN ST_Covers(u.geom, m.geom) THEN 1.0 ELSE ST_Area(ST_Intersection(m.geom, u.geom)) / ST_Area(m.geom) END`, the same expression with the same filters (`geom IS NOT NULL`, `ST_Intersects`, `dwellings > 0`, `ST_Area(geom) > 0`) as before. The `CASE` resolves to `double precision`, as in the base plan, so `dwellings_exposed` is a `float8`.
- A total order per group. `sum(... ORDER BY a.mb_code_2021)` is evaluated per (radius, Postal Area), and within that group `mb_code_2021` is unique, so the order of the additions is fully determined. It is the order of the base SQL.
- `sum(float8)` is sequential addition: the transition function adds each input to a running float8 in turn, with no pairwise or compensated summation. Same terms in the same order give the same bits.
- `buffer_union`, `passing`, `passing_set`, the `> 0` filter on the sum, the cast to `double precision` and the join to `exposed` and `hit` are unchanged.
- Residual risk. The base SQL evaluated `ST_Covers` and `ST_Intersection` after the sort, in `(radius, Postal Area, mesh block)` order, and the new SQL evaluates them in the order the mesh block index scan returns rows. PostGIS may use a prepared geometry for a repeated argument in one order and an unprepared one in the other. Both are exact predicates and are expected to agree, but this is not proved here and the equivalence diff below is what covers it.

Two tests, both needing Colima and `scripts/db-up`:

- `tests/test_exposure_plan.py::test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum` is the plan test described under Cause. Against the SQL of `46802e7` it fails with `assert ['(st_unaryun...))', 'm.geom'] == []` (1 failed, 5 deselected). With the new SQL it passes.
- `tests/test_exposure_dwellings.py::test_dwellings_sum_follows_mesh_block_code_order` puts twelve mesh blocks of one Postal Area around a hotspot, with dwellings and areas chosen so that adding the twelve shares in `mb_code_2021` order and in the reverse order differ in the last bit (the test asserts that precondition), inserts them in reverse code order, runs the transform, and requires `abs_dwellings_exposed` to equal the code-order sum with `==`. It passes before and after the change, as it should: it guards the order, and the order was already right.

On 2026-12-04 the full suite gave 1146 passed, 1 skipped and 3 deselected, with ruff and mypy clean.

## Equivalence diff on luminosity

### Setup

- Release `c238c9939c5d918ade1321a5d7b5e4afb9b1b157` in production, re-read at 2026-12-04T08:57Z by the luminosity clock. The deployed `exposure_daily.sql` has sha256 `5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec`. The new file has sha256 `d65e3fb3e9d62c395818ae1645e942e30b20d819c50b35d095ee1abd4448a34c`. The script exits with code 4 if either differs from these values, and every record carries both digests. This production release does not contain st-845d, so the diff covers st-845d's join-order change together with this one.
- Building versions: version 1 (extract 2026-11-21, 388,631 rows) and version 2 (extract 2026-12-01, 390,197 rows). Each date uses the version of its newest default-profile row in `mart.exposure_computed`: version 1 for 377 dates and version 2 for 2026-11-29 to 2026-12-03, so the list is passed as `date:version` pairs. Every date had a computed row.
- Parameters as `compute_exposure` binds them, the default profile.
- One `REPEATABLE READ READ ONLY` transaction per date, with `default_transaction_read_only` on, `statement_timeout` 1200 s, `application_name` `st-970e-diff` and no prepared statements. Per date the passing count, the production SQL and the new SQL run in that transaction, which is rolled back at the end. Nothing was written on luminosity.
- Server settings, identical in every META line: PostgreSQL 17.5 (Debian 17.5-1.pgdg110+1, x86_64, gcc 10.2.1), PostGIS 3.5.2, GEOS 3.9.0, `work_mem` 32MB, `shared_buffers` 512MB, `jit` on, `max_parallel_workers_per_gather` 2.
- Guard, checked before each date: not between 01:50Z and 04:30Z, not between 15:20Z and 16:10Z (the backup window), no Dagster run in STARTED, STARTING, QUEUED or CANCELING, and no other active client statement on the `exposure` database (six checks 10 s apart). The script exits with code 3 if the guard trips. No guard trip occurred, no sha mismatch occurred and the driver made no retries.
- Run window (first and last `started_at`): 2026-12-04T08:57:50Z to 2026-12-04T09:21:08Z.

### Date selection

The dates are every calendar date from 2020-07-01 to 2021-06-30 (365 dates) plus every date in `mart.exposure_current` outside that range (17 dates, 2026-11-17 to 2026-12-03, all with an NRT slice), 382 in all. The query, run read-only with `psql`, was:

```sql
WITH dates AS (
  SELECT d::date AS utc_date FROM generate_series(DATE '2020-07-01', DATE '2021-06-30', interval '1 day') d
  UNION
  SELECT DISTINCT utc_date FROM mart.exposure_current WHERE utc_date NOT BETWEEN DATE '2020-07-01' AND DATE '2021-06-30'
), ver AS (
  SELECT DISTINCT ON (c.utc_date) c.utc_date, c.building_version_id
  FROM mart.exposure_computed c JOIN ref.building_version v ON v.version_id = c.building_version_id
  WHERE c.filter_profile = 'default'
  ORDER BY c.utc_date, v.extract_date DESC, v.version_id DESC
), newest AS (
  SELECT version_id FROM ref.building_version WHERE row_count IS NOT NULL ORDER BY extract_date DESC, version_id DESC LIMIT 1
), prods AS (
  SELECT utc_date, array_agg(DISTINCT product ORDER BY product) AS products FROM core.hotspot_slice
  WHERE utc_date IN (SELECT utc_date FROM dates) GROUP BY 1
)
SELECT json_agg(json_build_object('date', d.utc_date, 'version', COALESCE(v.building_version_id, (SELECT version_id FROM newest)),
  'has_computed_row', v.building_version_id IS NOT NULL,
  'in_season', d.utc_date BETWEEN DATE '2020-07-01' AND DATE '2021-06-30',
  'products', COALESCE(p.products, ARRAY[]::text[])) ORDER BY d.utc_date)
FROM dates d LEFT JOIN ver v USING (utc_date) LEFT JOIN prods p USING (utc_date);
```

The result is a JSON list of `{date, version, has_computed_row, in_season, products}` objects, saved as `diff-dates.json`.

### Method

The script below is the st-845d diff script with four changes: it takes `date:version` pairs instead of one version, the expected new sha256 is the one above, the connection options set `application_name`, and the guard also refuses the 15:20Z to 16:10Z window. It reads the deployed SQL from the code container, takes the new SQL from `NEW_SQL_B64`, and prints one JSON line per date. `identical_lists` is true when the two ordered row lists are equal. `differing_rows` counts (Postal Area, radius) keys whose row differs or exists on one side only. `digest_prod` and `digest_new` are sha256 digests of the row lists.

```python
"""Read-only st-970e diff: production exposure SQL against the new SQL, per date.

Run inside the code container:
    python -I - <YYYY-MM-DD>:<building_version_id> [<YYYY-MM-DD>:<id> ...]
with this file on stdin and the new SQL text, base64 encoded, in NEW_SQL_B64.
The production SQL is the deployed exposure_daily.sql. For each date the
passing count, the production SQL and the new SQL run in one REPEATABLE READ
READ ONLY transaction, with the parameters compute_exposure binds, and one JSON
line is printed. Exit 3 when the guard trips, 4 when a SQL text has an
unexpected sha256.
"""

import base64
import hashlib
import json
import os
import re
import sys
import time
from datetime import UTC, date, datetime
from datetime import time as clock
from typing import Any

import psycopg

from fire_exposure import exposure

EXPECTED_SHA256 = {
    "prod": "5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec",
    "new": "d65e3fb3e9d62c395818ae1645e942e30b20d819c50b35d095ee1abd4448a34c",
}
OPTIONS = (
    "-c default_transaction_read_only=on -c statement_timeout=1200000 "
    "-c application_name=st-970e-diff"
)
ACTIVE = ["STARTED", "STARTING", "QUEUED", "CANCELING"]
PASSING_CTE = re.compile(r"passing AS NOT MATERIALIZED \(.*?\n\),\n", re.S)
VALUE_COLUMNS = (
    "buildings_exposed",
    "hotspots",
    "abs_dwellings_exposed",
    "osm_buildings_per_dwelling",
)
MART_SQL = (
    "SELECT poa_code_2021, radius_m, buildings_exposed, hotspots, "
    "abs_dwellings_exposed, osm_buildings_per_dwelling FROM mart.exposure_daily "
    "WHERE utc_date = %s AND filter_profile = %s AND building_version_id = %s "
    "ORDER BY 1, 2"
)


def guard(watch: psycopg.Connection, dagster: psycopg.Connection) -> str | None:
    now = datetime.now(UTC).time()
    if clock(1, 50) <= now < clock(4, 30):
        return f"quiet window at {now:%H:%M}Z"
    if clock(15, 20) <= now < clock(16, 10):
        return f"pg_dump window at {now:%H:%M}Z"
    (runs,) = dagster.execute(
        "SELECT count(*) FROM runs WHERE status = ANY(%s)", (ACTIVE,)
    ).fetchone()
    if runs:
        return f"{runs} active Dagster runs"
    for _ in range(6):
        (others,) = watch.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = 'exposure' "
            "AND state = 'active' AND backend_type = 'client backend' "
            "AND pid <> pg_backend_pid()"
        ).fetchone()
        if not others:
            return None
        time.sleep(10)
    return f"{others} other active statements on exposure"


def compare(prod: list[tuple[Any, ...]], new: list[tuple[Any, ...]]) -> dict[str, Any]:
    p = {(r[0], r[1]): r for r in prod}
    n = {(r[0], r[1]): r for r in new}
    assert len(p) == len(prod) and len(n) == len(new), "duplicate (poa, radius) key"
    both = p.keys() & n.keys()
    differing = sorted(
        (k for k in p.keys() | n.keys() if p.get(k) != n.get(k)), key=repr
    )
    return {
        "rows_prod": len(prod),
        "rows_new": len(new),
        "only_prod": len(p.keys() - n.keys()),
        "only_new": len(n.keys() - p.keys()),
        "differing_rows": len(differing),
        "differing_by_column": {
            c: sum(1 for k in both if p[k][i] != n[k][i])
            for i, c in enumerate(VALUE_COLUMNS, start=2)
        },
        "identical_lists": prod == new,
        "sample": [[list(k), p.get(k), n.get(k)] for k in differing[:20]],
    }


def digest(rows: list[tuple[Any, ...]]) -> str:
    return hashlib.sha256(repr(rows).encode()).hexdigest()


def main() -> int:
    pairs = [
        (date.fromisoformat(a.split(":")[0]), int(a.split(":")[1]))
        for a in sys.argv[1:]
    ]
    texts = {
        "prod": exposure.TRANSFORM_PATH.read_text(),
        "new": base64.b64decode(os.environ["NEW_SQL_B64"]).decode(),
    }
    shas = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in texts.items()}
    if shas != EXPECTED_SHA256:
        print("SHA " + json.dumps(shas), flush=True)
        return 4
    found = PASSING_CTE.search(texts["prod"])
    assert found is not None, "passing CTE not found"
    passing_sql = (
        "WITH " + found.group(0).rstrip(",\n") + "\nSELECT count(*) FROM passing"
    )
    config = exposure.load_config()
    profile = config.profiles[exposure.DEFAULT_PROFILE]
    dsn = os.environ["FIRE_EXPOSURE_DSN"]
    with (
        psycopg.connect(dsn, prepare_threshold=None, options=OPTIONS) as conn,
        psycopg.connect(dsn, autocommit=True, options=OPTIONS) as watch,
        psycopg.connect(
            dsn.rsplit("/", 1)[0] + "/dagster", autocommit=True, options=OPTIONS
        ) as dagster,
    ):
        conn.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        conn.read_only = True
        meta = watch.execute(
            "SELECT version(), postgis_lib_version(), postgis_geos_version(), "
            "current_setting('work_mem'), current_setting('shared_buffers'), "
            "current_setting('jit'), "
            "current_setting('max_parallel_workers_per_gather')"
        ).fetchone()
        print(
            "META "
            + json.dumps({"at": datetime.now(UTC).isoformat(), "settings": meta}),
            flush=True,
        )
        for day, version in pairs:
            reason = guard(watch, dagster)
            if reason:
                print("GUARD " + reason, flush=True)
                return 3
            params = {
                "utc_date": day,
                "building_version_id": version,
                "radii": list(config.radii_m),
                "viirs_confidence": list(profile.viirs_confidence),
                "modis_min_confidence_pct": profile.modis_min_confidence_pct,
                "sp_excluded_types": list(profile.sp_excluded_types),
                "apply_static_mask": profile.apply_static_mask,
            }
            started = datetime.now(UTC)
            try:
                loaded = conn.execute(
                    "SELECT row_count IS NOT NULL FROM ref.building_version "
                    "WHERE version_id = %s",
                    (version,),
                ).fetchone()
                assert loaded is not None and loaded[0], f"version {version} not loaded"
                (passing,) = conn.execute(passing_sql, params).fetchone()
                t0 = time.monotonic()
                prod = conn.execute(texts["prod"], params).fetchall()
                t1 = time.monotonic()
                new = conn.execute(texts["new"], params).fetchall()
                t2 = time.monotonic()
                mart = conn.execute(
                    MART_SQL, (day, exposure.DEFAULT_PROFILE, version)
                ).fetchall()
            finally:
                conn.rollback()
            assigned = [r for r in prod if r[0] is not None]
            record = {
                "date": day.isoformat(),
                "status": "ok",
                "building_version": version,
                "passing_hotspots": passing,
                **compare(prod, new),
                "unassigned_rows_prod": len(prod) - len(assigned),
                "mart_rows": len(mart),
                "mart_equal_prod": assigned == mart,
                "digest_prod": digest(prod),
                "digest_new": digest(new),
                "prod_ms": round((t1 - t0) * 1000, 1),
                "new_ms": round((t2 - t1) * 1000, 1),
                "started_at": started.isoformat(),
                "sql_sha256": shas,
            }
            print(json.dumps(record), flush=True)
    return 0


sys.exit(main())
```

A resumable driver ran it over `ssh` with the script on stdin, in chunks of 20 dates, and appended each JSON line to a local file, skipping dates already done. It stopped on any difference or sha mismatch, and slept and retried when the guard tripped. The `docker ps` lookup in each chunk finds the code container by its compose labels, with the `$(...)` escaped so that the remote shell runs it:

```sh
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n')
ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2026-11-17:1 2026-11-29:2" < diff.py
```

### Results

| Measure | Value |
|---|---|
| Dates listed, compared | 382, 382 |
| Dates compared by group | 365 season, 17 NRT and other |
| Missing, extra dates | 0, 0 |
| Pairs per building version | {1: 377, 2: 5} |
| Dates with rows | 381 |
| Rows, production | 40355 |
| Rows, new | 40355 |
| Rows with NULL Postal Area, production | 217 |
| Differing rows | 0 |
| Rows only in production, only in new | 0, 0 |
| Differing buildings_exposed | 0 |
| Differing hotspots | 0 |
| Differing abs_dwellings_exposed | 0 |
| Differing osm_buildings_per_dwelling | 0 |
| Dates whose lists are not identical | 0 |
| Dates whose digests differ | 0 |
| Densest date | 2021-04-24 (7552 passing hotspots, 386 rows) |
| prod_ms total, new_ms total | 768793.1, 621775.8 |
| Informational: mart equal to production output | 382 of 382 dates |
| Run window (started_at) | 2026-12-04T08:57:50.234047+00:00 to 2026-12-04T09:21:08.706146+00:00 |

The statement times in the diff are single runs, one production run then one new run per date, and are not judged. Mart comparison, informational: the production SQL output with an assigned Postal Area equalled `mart.exposure_daily` for the default profile and the version of the date on 382 of 382 dates.

Per month:

| month | dates | versions | rows compared | differing rows | prod s | new s |
|---|---|---|---|---|---|---|
| 2020-07 | 31 | [1] | 3341 | 0 | 45.2 | 37.8 |
| 2020-08 | 31 | [1] | 2940 | 0 | 31.1 | 28.6 |
| 2020-09 | 30 | [1] | 3558 | 0 | 52.4 | 41.2 |
| 2020-10 | 31 | [1] | 3501 | 0 | 66.2 | 47.3 |
| 2020-11 | 30 | [1] | 2325 | 0 | 58.1 | 46.6 |
| 2020-12 | 31 | [1] | 1969 | 0 | 39.3 | 32.8 |
| 2021-01 | 31 | [1] | 1918 | 0 | 42.8 | 35.2 |
| 2021-02 | 28 | [1] | 1260 | 0 | 43.9 | 24.6 |
| 2021-03 | 31 | [1] | 3995 | 0 | 40.4 | 34.9 |
| 2021-04 | 30 | [1] | 6568 | 0 | 126.4 | 103.1 |
| 2021-05 | 31 | [1] | 4830 | 0 | 119.4 | 99.8 |
| 2021-06 | 30 | [1] | 2896 | 0 | 42.9 | 37.9 |
| 2026-11 | 14 | [1, 2] | 1021 | 0 | 50.2 | 43.1 |
| 2026-12 | 3 | [2] | 233 | 0 | 10.5 | 8.8 |

NRT and other dates:

| date | version | passing hotspots | rows | differing rows | prod ms | new ms |
|---|---|---|---|---|---|---|
| 2026-11-17 | 1 | 4294 | 112 | 0 | 4768.5 | 3892.2 |
| 2026-11-18 | 1 | 3621 | 57 | 0 | 2973.2 | 2863.3 |
| 2026-11-19 | 1 | 3488 | 55 | 0 | 3428.1 | 2899.5 |
| 2026-11-20 | 1 | 3558 | 90 | 0 | 3968.4 | 3220.2 |
| 2026-11-21 | 1 | 2368 | 38 | 0 | 1319.6 | 1247.5 |
| 2026-11-22 | 1 | 2128 | 47 | 0 | 1813.8 | 1947.5 |
| 2026-11-23 | 1 | 2624 | 85 | 0 | 2598.3 | 2657.5 |
| 2026-11-24 | 1 | 3072 | 60 | 0 | 3130.3 | 2580.2 |
| 2026-11-25 | 1 | 2791 | 57 | 0 | 3596.8 | 2739.9 |
| 2026-11-26 | 1 | 1781 | 67 | 0 | 2314.5 | 2234.2 |
| 2026-11-27 | 1 | 1930 | 176 | 0 | 9862.9 | 7920.1 |
| 2026-11-28 | 1 | 2114 | 76 | 0 | 2925.9 | 2622.8 |
| 2026-11-29 | 2 | 4472 | 67 | 0 | 4006.8 | 3247.2 |
| 2026-11-30 | 2 | 4297 | 34 | 0 | 3504.9 | 3061.3 |
| 2026-12-01 | 2 | 2551 | 68 | 0 | 2953.9 | 2742.4 |
| 2026-12-02 | 2 | 2472 | 78 | 0 | 2639.1 | 2637.9 |
| 2026-12-03 | 2 | 2402 | 87 | 0 | 4861.1 | 3394.4 |

AC3: PASS.

## Timings

### Setup

- The release in production at measurement time was `c238c9939c5d918ade1321a5d7b5e4afb9b1b157`, checked before the runs and again after them (`readlink` of the current release and the sha256 of the SQL in the code container, unchanged). The production SQL has sha256 `5bb40abb...`, main (`46802e7`) has `93c14f49...` and the new SQL has `d65e3fb3...`. The harness compared all three on every run and none exited with code 4.
- Forms: `prod` is the deployed SQL, `main` is the SQL of `46802e7` (st-845d without this change), `new` is this change. The criteria judge `new` against `prod`. `main` is informational: it isolates what this change adds on top of st-845d.
- Building version 1 for both dates, as in st-845d, and the default profile. Passing hotspots: 4294 on 2026-11-17 and 517 on 2021-02-02.
- Statement starts from 2026-12-04T08:50:03Z to 2026-12-04T08:52:49Z, 24 runs in all (12 per date, round 0 is a warm-up and is not counted). Each date's set started after a clock check on luminosity against both windows, with at least 15 minutes to the next one. No Dagster run was active (CANCELED 350, FAILURE 6, SUCCESS 452).
- Server settings as for the diff, with `enable_presorted_aggregate` on and `temp_tablespaces` empty. The data disk is the single device `sdb`.
- The script records `/proc/pressure/io` and `/proc/diskstats` for `sdb` before and after each statement, in addition to the plan.

### Script and command

```python
"""Read-only st-970e timing: EXPLAIN (ANALYZE, BUFFERS) of one exposure form.

argv: DATE FORM VERSION DEVICE, with FORM in {prod, main, new}.
"""

import base64
import hashlib
import json
import os
import re
import sys
import time
from datetime import UTC, date, datetime
from datetime import time as clock

import psycopg

from fire_exposure import exposure

OPTIONS = (
    "-c default_transaction_read_only=on -c statement_timeout=1200000 "
    "-c application_name=st-970e-timing"
)
ACTIVE = ["STARTED", "STARTING", "QUEUED", "CANCELING"]
PASSING_CTE = re.compile(r"passing AS NOT MATERIALIZED \(.*?\n\),\n", re.S)
EXPECTED_SHA256 = {
    "prod": "5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec",
    "main": "93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627",
    "new": "d65e3fb3e9d62c395818ae1645e942e30b20d819c50b35d095ee1abd4448a34c",
}


def guard(conn: psycopg.Connection, dagster: psycopg.Connection) -> str | None:
    now = datetime.now(UTC).time()
    if clock(1, 50) <= now < clock(4, 30):
        return f"quiet window at {now:%H:%M}Z"
    if clock(15, 20) <= now < clock(16, 10):
        return f"pg_dump window at {now:%H:%M}Z"
    (runs,) = dagster.execute(
        "SELECT count(*) FROM runs WHERE status = ANY(%s)", (ACTIVE,)
    ).fetchone()
    if runs:
        return f"{runs} active Dagster runs"
    for _ in range(6):
        (others,) = conn.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = 'exposure' "
            "AND state = 'active' AND backend_type = 'client backend' "
            "AND pid <> pg_backend_pid()"
        ).fetchone()
        if not others:
            return None
        time.sleep(10)
    return f"{others} other active statements on exposure"


def read_psi() -> str:
    with open("/proc/pressure/io") as handle:
        return handle.read().strip()


def read_disk(device: str) -> str | None:
    with open("/proc/diskstats") as handle:
        for line in handle:
            if line.split()[2] == device:
                return line.strip()
    return None


def main() -> int:
    day, form = date.fromisoformat(sys.argv[1]), sys.argv[2]
    version_id, device = int(sys.argv[3]), sys.argv[4]
    texts = {
        "prod": exposure.TRANSFORM_PATH.read_text(),
        "main": base64.b64decode(os.environ["MAIN_SQL_B64"]).decode(),
        "new": base64.b64decode(os.environ["NEW_SQL_B64"]).decode(),
    }
    shas = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in texts.items()}
    if shas != EXPECTED_SHA256:
        print("SHA " + json.dumps({"actual": shas, "expected": EXPECTED_SHA256}))
        return 4
    text = texts[form]
    sql = text.rstrip().rstrip(";")
    config = exposure.load_config()
    profile = config.profiles[exposure.DEFAULT_PROFILE]
    dsn = os.environ["FIRE_EXPOSURE_DSN"]
    with (
        psycopg.connect(
            dsn, autocommit=True, prepare_threshold=None, options=OPTIONS
        ) as conn,
        psycopg.connect(
            dsn.rsplit("/", 1)[0] + "/dagster", autocommit=True, options=OPTIONS
        ) as dagster,
    ):
        reason = guard(conn, dagster)
        if reason:
            print("GUARD", reason, flush=True)
            return 3
        row = conn.execute(
            "SELECT row_count IS NOT NULL FROM ref.building_version "
            "WHERE version_id = %s",
            (version_id,),
        ).fetchone()
        assert row is not None and row[0], f"building version {version_id} not loaded"
        params = {
            "utc_date": day,
            "building_version_id": version_id,
            "radii": list(config.radii_m),
            "viirs_confidence": list(profile.viirs_confidence),
            "modis_min_confidence_pct": profile.modis_min_confidence_pct,
            "sp_excluded_types": list(profile.sp_excluded_types),
            "apply_static_mask": profile.apply_static_mask,
        }
        found = PASSING_CTE.search(sql)
        assert found is not None, "passing CTE not found"
        (passing,) = conn.execute(
            "WITH " + found.group(0).rstrip(",\n") + "\nSELECT count(*) FROM passing",
            params,
        ).fetchone()
        started = datetime.now(UTC)
        psi_before = read_psi()
        disk_before = read_disk(device)
        t0 = time.monotonic()
        lines = [
            row[0] for row in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
        ]
        wall_ms = (time.monotonic() - t0) * 1000
        psi_after = read_psi()
        disk_after = read_disk(device)
    plan = "\n".join(lines)
    print(plan)
    jit = re.search(r"Timing: .*Total ([0-9.]+) ms", plan)
    summary = {
        "date": str(day),
        "form": form,
        "sql_sha256": shas[form],
        "building_version": version_id,
        "passing_hotspots": passing,
        "started_at": started.isoformat(),
        "planning_ms": float(re.search(r"Planning Time: ([0-9.]+) ms", plan)[1]),
        "execution_ms": float(re.search(r"Execution Time: ([0-9.]+) ms", plan)[1]),
        "jit_total_ms": float(jit[1]) if jit else None,
        "device": device,
        "wall_ms": wall_ms,
        "psi_before": psi_before,
        "psi_after": psi_after,
        "disk_before": disk_before,
        "disk_after": disk_after,
    }
    print("SUMMARY " + json.dumps(summary), flush=True)
    return 0


sys.exit(main())
```

Run it once per date and form, with the date, `prod`, `main` or `new`, the building version and the device as the last four arguments. The `docker ps` lookup finds the code container by its compose labels, and its `$(...)` is escaped so that the remote shell runs it:

```sh
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n')
MAIN=$(git show 46802e7:src/fire_exposure/sql/transforms/exposure_daily.sql | base64 | tr -d '\n')
ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 -e MAIN_SQL_B64=$MAIN \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2026-11-17 new 1 sdb" < explain.py
```

### Run order

Declared before the runs, per date: round 0 `prod, main, new` (warm-up); round 1 `prod, main, new`; round 2 `main, new, prod`; round 3 `new, prod, main`. The order rotates so that no form always follows the same other form. The counted runs are rounds 1 to 3. `main` is informational and is not part of AC1 or AC2.

Columns: Execution ms of the whole statement; abs branch ms, the actual total time of the `Subquery Scan on s` node that feeds the final Hash Full Join (`-` where the plan has none, as for prod and main on 2021-02-02); abs spill and peak disk kB, from the `Sort Method: external merge` line inside that branch; whole-plan temp, whether any node in the plan reports temp buffers; changed branch ms, the Merge Left Join over `exposed` and `hit`; nearby ms, the `CTE nearby` actual time; abs_share ms, the `CTE abs_share` actual time (only in `new`); JIT ms; IO some share, the host-wide `/proc/pressure/io` `some` stall time over the statement divided by its wall time; MB written, host-wide sectors written to `sdb` over the statement.

### 2026-11-17 (4294 passing hotspots)

| round | form | Execution ms | abs branch ms | abs spill | abs peak disk kB | whole-plan temp | changed branch ms | nearby ms | abs_share ms | JIT ms | IO some share | MB written |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 (warm-up) | prod | 16653.6 | 7220.4 | yes | 419328 | yes | 9384.2 | 9131.2 | - | 78.1 | 0.556 | 353.9 |
| 0 (warm-up) | main | 4918.4 | 3967.8 | yes | 419328 | yes | 905.1 | 324.2 | - | 72.4 | 0.179 | 36.8 |
| 0 (warm-up) | new | 4132.2 | 3193.7 | no | - | no | 928.3 | 339.7 | 3168.9 | 71.2 | 0.185 | 26.6 |
| 1 | prod | 5455.0 | 4114.2 | yes | 419328 | yes | 1296.1 | 1029.2 | - | 64.7 | 0.227 | 55.7 |
| 1 | main | 5580.7 | 4537.2 | yes | 419328 | yes | 987.9 | 364.2 | - | 79.8 | 0.177 | 55.2 |
| 1 | new | 4010.0 | 3101.2 | no | - | no | 898.7 | 319.4 | 3077.6 | 68.4 | 0.148 | 38.2 |
| 2 | main | 4782.7 | 3866.7 | yes | 419328 | yes | 871.7 | 325.4 | - | 69.0 | 0.115 | 64.0 |
| 2 | new | 4077.3 | 3083.6 | no | - | no | 983.1 | 360.2 | 3056.5 | 69.7 | 0.177 | 52.6 |
| 2 | prod | 5490.0 | 4227.0 | yes | 419328 | yes | 1216.5 | 968.4 | - | 73.6 | 0.186 | 95.3 |
| 3 | new | 5103.2 | 3637.3 | no | - | no | 1455.1 | 673.9 | 3525.2 | 75.4 | 0.125 | 24.0 |
| 3 | prod | 5029.1 | 3827.1 | yes | 419328 | yes | 1155.5 | 908.6 | - | 69.6 | 0.114 | 4.6 |
| 3 | main | 4848.8 | 3937.4 | yes | 419328 | yes | 866.3 | 315.4 | - | 70.2 | 0.111 | 8.2 |

Medians of rounds 1 to 3. Each column is its own median; the last column names the round whose Execution Time is the median.

| form | Execution ms | abs branch ms | changed branch ms | nearby ms | abs_share ms | JIT ms | any abs spill | any whole-plan temp | median run |
|---|---|---|---|---|---|---|---|---|---|
| prod | 5455.0 | 4114.2 | 1216.5 | 968.4 | - | 69.6 | yes | yes | round 1 |
| main | 4848.8 | 3937.4 | 871.7 | 325.4 | - | 70.2 | yes | yes | round 3 |
| new | 4077.3 | 3101.2 | 983.1 | 360.2 | 3077.6 | 69.7 | no | no | round 2 |

Informational: new minus prod, median Execution Time, -1377.7 ms. New minus main, -771.5 ms. Main minus prod, -606.2 ms, which is st-845d's saving in this set.

### 2021-02-02 (517 passing hotspots)

| round | form | Execution ms | abs branch ms | abs spill | abs peak disk kB | whole-plan temp | changed branch ms | nearby ms | abs_share ms | JIT ms | IO some share | MB written |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 (warm-up) | prod | 12129.5 | - | no | - | yes | 11468.9 | 8026.3 | - | - | 0.135 | 76.6 |
| 0 (warm-up) | main | 3339.1 | - | no | - | yes | 3046.0 | 1470.7 | - | - | 0.021 | 1.7 |
| 0 (warm-up) | new | 3517.1 | 337.0 | no | - | yes | 3169.0 | 1528.1 | 331.4 | - | 0.010 | 1.5 |
| 1 | prod | 11247.2 | - | no | - | yes | 10941.1 | 7472.5 | - | - | 0.091 | 121.0 |
| 1 | main | 3254.8 | - | no | - | yes | 2966.3 | 1397.8 | - | - | 0.053 | 0.0 |
| 1 | new | 3782.6 | 311.4 | no | - | yes | 3457.0 | 1707.5 | 306.5 | - | 0.022 | 0.5 |
| 2 | main | 3941.5 | - | no | - | yes | 3641.2 | 1762.1 | - | - | 0.014 | 2.1 |
| 2 | new | 3378.8 | 289.8 | no | - | yes | 3076.5 | 1510.4 | 286.4 | - | 0.359 | 70.8 |
| 2 | prod | 10556.1 | - | no | - | yes | 10259.4 | 7092.1 | - | - | 0.017 | 9.2 |
| 3 | new | 3412.0 | 274.5 | no | - | yes | 3124.6 | 1461.9 | 271.0 | - | 0.007 | 0.0 |
| 3 | prod | 11768.5 | - | no | - | yes | 11463.1 | 8127.3 | - | - | 0.046 | 93.9 |
| 3 | main | 3426.6 | - | no | - | yes | 3120.5 | 1474.5 | - | - | 0.051 | 23.9 |

Medians of rounds 1 to 3:

| form | Execution ms | abs branch ms | changed branch ms | nearby ms | abs_share ms | JIT ms | any abs spill | any whole-plan temp | median run |
|---|---|---|---|---|---|---|---|---|---|
| prod | 11247.2 | - | 10941.1 | 7472.5 | - | - | no | yes | round 1 |
| main | 3426.6 | - | 3120.5 | 1474.5 | - | - | no | yes | round 3 |
| new | 3412.0 | 289.8 | 3124.6 | 1510.4 | 286.4 | - | no | yes | round 3 |

Informational: new minus prod, median Execution Time, -7835.2 ms. New minus main, -14.6 ms.

On this date the plans of prod and main have no `Subquery Scan on s` node, so their abs branch is shown as `-`. Whole-plan temp is yes for every form on this date because `CTE nearby` holds 1,347,552 rows in every form and writes them to a temporary file; it is not in the abs subtree. The spill that AC1 tests is the abs branch only.

### Verdicts

- AC1: PASS. No abs spill and no whole-plan temp in the three counted new runs on 2026-11-17. Production and main show the 419,328 kB external merge in every counted run on that date.
- AC2: PASS. 2026-11-17: new 4077.3 ms against prod 5455.0 ms. 2021-02-02: new 3412.0 ms against prod 11247.2 ms.

Caveats on how far this goes. Each median has three runs. On 2026-11-17 the new runs span 4010.0 to 5103.2 ms and the main runs span 4782.7 to 5580.7 ms, so one new run (round 3, 5103.2 ms) is slower than the fastest main run; the new median is 771.5 ms below main's but three runs per form do not separate them with confidence. On the abs branch the new medians (3101.2 ms) are below main's (3937.4 ms) and below prod's (4114.2 ms). The remaining abs branch time in `new` is the geometry work that `abs_share` still does: the union per radius (1402 ms in the median run), the mesh block index scans and `ST_Covers` or `ST_Intersection` per candidate (about 356 ms per loop, three loops). This change removes the spill and the sort cost, not that work. On 2021-02-02 `new` and `main` are the same within 15 ms, as expected for 517 hotspots, where the abs branch takes about 0.3 s in every form.

### Disk load

`iostat -x -d -y sdb 5 1`, one 5 s sample before and one after each date's set (rows for `sdb`; r_await, w_await and f_await in ms):

| sample | r/s | w/s | r_await | w_await | f_await | aqu-sz | %util |
|---|---|---|---|---|---|---|---|
| 2026-11-17 before | 3.00 | 55.40 | 33.00 | 20.55 | 27.62 | 1.66 | 34.14 |
| 2026-11-17 after | 23.40 | 19.60 | 21.22 | 102.76 | 127.70 | 2.77 | 51.60 |
| 2021-02-02 before | 31.40 | 4.20 | 19.37 | 14.81 | 18.25 | 0.70 | 42.56 |
| 2021-02-02 after | 26.00 | 21.00 | 1.83 | 22.53 | 28.62 | 0.60 | 13.08 |

The data disk was busy from other services throughout. `/proc/pressure/io` `some avg10` was about 23 percent before the first run, and over the runs of the 2026-11-17 set it ranged from 12.97 to 52.45 percent, and over the 2021-02-02 set from 3.57 to 18.53 percent. The per-statement IO some share was 0.11 to 0.23 on 2026-11-17 in the counted runs (0.56 in the cold round 0 production run) and 0.007 to 0.36 on 2021-02-02.

Does the load explain the run-to-run spread? Over the three counted runs of each form on 2026-11-17 the Execution Time ranges are 461 ms (prod), 798 ms (main) and 1093 ms (new). The correlation of Execution Time with IO some share over those three runs is +0.91 for prod, +0.99 for main and -0.79 for new. The signs disagree and n is 3, so the runs show no consistent link between stall time and statement time. The spilling statements (prod and main) wrote 4.6 to 95.3 MB to `sdb` during the statement against a 419 MB temporary file, so most of the spill's writes did not reach the disk while the statement ran, and both measures are host-wide and include the other services.

Guard trips: none. Discarded sets: none. No run wrote to stderr.

## Plans

The plans are the median runs by Execution Time of rounds 1 to 3: 2026-11-17 production round 1, 2026-11-17 new round 2 and 2021-02-02 new round 3. The SUMMARY line is omitted.

### 2026-11-17, production (round 1)

```
Sort  (cost=238478.96..238479.46 rows=200 width=60) (actual time=5410.954..5410.972 rows=112 loops=1)
  Sort Key: (COALESCE(e.poa_code_2021, s.poa_code_2021)) NULLS FIRST, (COALESCE(e.radius_m, s.radius_m))
  Sort Method: quicksort  Memory: 31kB
  Buffers: shared hit=462701, temp read=79611 written=79630
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=59.275..59.279 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=59.251..59.252 rows=1 loops=1)
  CTE passing_set
    ->  Bitmap Heap Scan on hotspot h_1  (cost=4942.57..108658.21 rows=8 width=73) (actual time=0.847..34.630 rows=4294 loops=1)
          Recheck Cond: (utc_date = '2026-11-17'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 197
          Heap Blocks: exact=128
          Buffers: shared hit=5041
          ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4942.56 rows=4602 width=0) (actual time=0.724..0.725 rows=4491 loops=1)
                Index Cond: (utc_date = '2026-11-17'::date)
                Buffers: shared hit=493
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=4357)
                  Index Cond: (geom && h_1.geom)
                  Filter: st_intersects(geom, h_1.geom)
                  Buffers: shared hit=4420
  CTE nearby
    ->  Nested Loop Left Join  (cost=5.00..18622.57 rows=9327 width=51) (actual time=7.466..1029.174 rows=119212 loops=1)
          Buffers: shared hit=409505
          ->  Nested Loop  (cost=4.71..15418.91 rows=9327 width=58) (actual time=7.434..440.271 rows=119212 loops=1)
                Buffers: shared hit=51902
                ->  Nested Loop  (cost=0.00..0.62 rows=24 width=68) (actual time=0.862..41.492 rows=12882 loops=1)
                      Buffers: shared hit=5041
                      ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.002 rows=3 loops=1)
                      ->  CTE Scan on passing_set p  (cost=0.00..0.16 rows=8 width=64) (actual time=0.286..12.975 rows=4294 loops=3)
                            Buffers: shared hit=5041
                ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.017..0.029 rows=9 loops=12882)
                      Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r_1.radius_m)::double precision))
                      Rows Removed by Filter: 2
                      Heap Blocks: exact=10468
                      Buffers: shared hit=46861
                      ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.016..0.016 rows=12 loops=12882)
                            Index Cond: (geom && st_expand(p.geom, (r_1.radius_m)::double precision))
                            Buffers: shared hit=36393
          ->  Index Scan using mesh_block_pkey on mesh_block m_1  (cost=0.29..0.34 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=119212)
                Index Cond: (mb_code_2021 = b.mb_code_2021)
                Buffers: shared hit=357603
  ->  Hash Full Join  (cost=111067.20..111190.50 rows=200 width=60) (actual time=5389.700..5410.825 rows=112 loops=1)
        Hash Cond: (e.radius_m = s.radius_m)
        Join Filter: (NOT (s.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
        Rows Removed by Join Filter: 3991
        Buffers: shared hit=462698, temp read=79611 written=79630
        ->  Merge Left Join  (cost=1118.64..1238.56 rows=200 width=52) (actual time=1275.227..1296.070 rows=81 loops=1)
              Merge Cond: (e.radius_m = n_1.radius_m)
              Join Filter: (NOT (n_1.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
              Rows Removed by Join Filter: 3380
              Buffers: shared hit=409505
              ->  Sort  (cost=317.11..317.61 rows=200 width=44) (actual time=1191.735..1191.743 rows=81 loops=1)
                    Sort Key: e.radius_m
                    Sort Method: quicksort  Memory: 28kB
                    Buffers: shared hit=409505
                    ->  Subquery Scan on e  (cost=305.47..309.47 rows=200 width=44) (actual time=1191.698..1191.716 rows=81 loops=1)
                          Buffers: shared hit=409505
                          ->  HashAggregate  (cost=305.47..307.47 rows=200 width=44) (actual time=1191.694..1191.706 rows=81 loops=1)
                                Group Key: n.radius_m, n.poa_code_2021
                                Batches: 1  Memory Usage: 40kB
                                Buffers: shared hit=409505
                                ->  HashAggregate  (cost=279.81..289.14 rows=933 width=52) (actual time=1162.341..1178.585 rows=85344 loops=1)
                                      Group Key: n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
                                      Batches: 1  Memory Usage: 9233kB
                                      Buffers: shared hit=409505
                                      ->  CTE Scan on nearby n  (cost=0.00..186.54 rows=9327 width=52) (actual time=7.468..1081.462 rows=119212 loops=1)
                                            Buffers: shared hit=409505
              ->  Materialize  (cost=801.52..906.46 rows=933 width=44) (actual time=83.431..103.965 rows=3408 loops=1)
                    ->  GroupAggregate  (cost=801.52..904.12 rows=933 width=44) (actual time=83.426..103.803 rows=81 loops=1)
                          Group Key: n_1.radius_m, n_1.poa_code_2021
                          ->  Sort  (cost=801.52..824.84 rows=9327 width=68) (actual time=83.277..88.314 rows=119212 loops=1)
                                Sort Key: n_1.radius_m, n_1.poa_code_2021, n_1.hotspot_id
                                Sort Method: quicksort  Memory: 11455kB
                                ->  CTE Scan on nearby n_1  (cost=0.00..186.54 rows=9327 width=68) (actual time=0.005..12.902 rows=119212 loops=1)
        ->  Hash  (cost=109948.44..109948.44 rows=10 width=17) (actual time=4114.443..4114.448 rows=111 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 15kB
              Buffers: shared hit=53193, temp read=79611 written=79630
              ->  Subquery Scan on s  (cost=108844.57..109948.44 rows=10 width=17) (actual time=1619.813..4114.185 rows=111 loops=1)
                    Buffers: shared hit=53193, temp read=79611 written=79630
                    ->  GroupAggregate  (cost=108844.57..109948.34 rows=10 width=17) (actual time=1619.809..4114.069 rows=111 loops=1)
                          Group Key: r.radius_m, m.poa_code_2021
                          Filter: (sum(((m.dwellings)::double precision * CASE WHEN st_covers((st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), m.geom) THEN '1'::double precision ELSE (st_area(st_intersection(m.geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), '-1'::double precision)) / st_area(m.geom)) END) ORDER BY m.mb_code_2021) > '0'::double precision)
                          Buffers: shared hit=53193, temp read=79611 written=79630
                          ->  Incremental Sort  (cost=108844.57..109215.29 rows=29 width=801) (actual time=1613.321..3499.600 rows=7593 loops=1)
                                Sort Key: r.radius_m, m.poa_code_2021, m.mb_code_2021
                                Presorted Key: r.radius_m
                                Full-sort Groups: 3  Sort Method: quicksort  Average Memory: 17308kB  Peak Memory: 17308kB
                                Pre-sorted Groups: 2  Sort Method: external merge  Average Disk: 318444kB  Peak Disk: 419328kB
                                Buffers: shared hit=50974, temp read=79611 written=79630
                                ->  Nested Loop  (cost=108659.42..109214.39 rows=29 width=801) (actual time=756.162..2577.018 rows=7593 loops=1)
                                      Buffers: shared hit=50974
                                      ->  GroupAggregate  (cost=108659.14..109001.73 rows=3 width=36) (actual time=643.605..1478.063 rows=3 loops=1)
                                            Group Key: r.radius_m
                                            Buffers: shared hit=5041
                                            ->  Sort  (cost=108659.14..108659.20 rows=24 width=36) (actual time=88.842..90.507 rows=12882 loops=1)
                                                  Sort Key: r.radius_m
                                                  Sort Method: quicksort  Memory: 1089kB
                                                  Buffers: shared hit=5041
                                                  ->  Nested Loop  (cost=4942.57..108658.59 rows=24 width=36) (actual time=59.968..87.046 rows=12882 loops=1)
                                                        Buffers: shared hit=5041
                                                        ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=59.278..59.284 rows=3 loops=1)
                                                        ->  Materialize  (cost=4942.57..108658.25 rows=8 width=32) (actual time=0.229..8.859 rows=4294 loops=3)
                                                              Buffers: shared hit=5041
                                                              ->  Bitmap Heap Scan on hotspot h  (cost=4942.57..108658.21 rows=8 width=32) (actual time=0.680..24.992 rows=4294 loops=1)
                                                                    Recheck Cond: (utc_date = '2026-11-17'::date)
                                                                    Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                                                    Rows Removed by Filter: 197
                                                                    Heap Blocks: exact=128
                                                                    Buffers: shared hit=5041
                                                                    ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4942.56 rows=4602 width=0) (actual time=0.606..0.606 rows=4491 loops=1)
                                                                          Index Cond: (utc_date = '2026-11-17'::date)
                                                                          Buffers: shared hit=493
                                                                    SubPlan 5
                                                                      ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_2  (cost=0.14..20.65 rows=1 width=0) (actual time=0.004..0.004 rows=0 loops=4357)
                                                                            Index Cond: (geom && h.geom)
                                                                            Filter: st_intersects(geom, h.geom)
                                                                            Buffers: shared hit=4420
                                      ->  Index Scan using mesh_block_geom_idx on mesh_block m  (cost=0.28..70.88 rows=1 width=765) (actual time=57.490..365.675 rows=2531 loops=3)
                                            Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                                            Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))))
                                            Rows Removed by Filter: 34090
                                            Buffers: shared hit=45933
Planning:
  Buffers: shared hit=306
Planning Time: 2.079 ms
JIT:
  Functions: 101
  Options: Inlining false, Optimization false, Expressions true, Deforming true
  Timing: Generation 5.074 ms (Deform 2.258 ms), Inlining 0.000 ms, Optimization 2.452 ms, Emission 57.168 ms, Total 64.695 ms
Execution Time: 5454.993 ms
```

Reading: the Incremental Sort under the abs GroupAggregate sorts 7,593 rows keyed `r.radius_m, m.poa_code_2021, m.mb_code_2021` (width 801), its two pre-sorted groups use an external merge with a peak of 419328 kB (temp read=79611 written=79630), and the abs branch ends at 4114.185 ms.

### 2026-11-17, new (round 2)

```
Sort  (cost=245030.87..245033.21 rows=933 width=60) (actual time=4067.239..4067.261 rows=112 loops=1)
  Sort Key: (COALESCE(m.poa_code_2021, s.poa_code_2021)) NULLS FIRST, (COALESCE(n.radius_m, s.radius_m))
  Sort Method: quicksort  Memory: 31kB
  Buffers: shared hit=364425
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=63.859..63.863 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=63.835..63.835 rows=1 loops=1)
  CTE passing_set
    ->  Bitmap Heap Scan on hotspot h  (cost=4942.57..108658.21 rows=8 width=73) (actual time=0.843..30.243 rows=4294 loops=1)
          Recheck Cond: (utc_date = '2026-11-17'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 197
          Heap Blocks: exact=128
          Buffers: shared hit=5041
          ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4942.56 rows=4602 width=0) (actual time=0.759..0.759 rows=4491 loops=1)
                Index Cond: (utc_date = '2026-11-17'::date)
                Buffers: shared hit=493
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=4357)
                  Index Cond: (geom && h.geom)
                  Filter: st_intersects(geom, h.geom)
                  Buffers: shared hit=4420
  CTE nearby
    ->  Nested Loop  (cost=4.71..15418.91 rows=9327 width=58) (actual time=8.447..360.216 rows=119212 loops=1)
          Buffers: shared hit=51902
          ->  Nested Loop  (cost=0.00..0.62 rows=24 width=68) (actual time=0.850..36.304 rows=12882 loops=1)
                Buffers: shared hit=5041
                ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.003 rows=3 loops=1)
                ->  CTE Scan on passing_set p  (cost=0.00..0.16 rows=8 width=64) (actual time=0.282..11.300 rows=4294 loops=3)
                      Buffers: shared hit=5041
          ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.016..0.023 rows=9 loops=12882)
                Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r.radius_m)::double precision))
                Rows Removed by Filter: 2
                Heap Blocks: exact=10468
                Buffers: shared hit=46861
                ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.015..0.015 rows=12 loops=12882)
                      Index Cond: (geom && st_expand(p.geom, (r.radius_m)::double precision))
                      Buffers: shared hit=36393
  CTE abs_share
    ->  Nested Loop  (cost=108659.42..109946.86 rows=29 width=29) (actual time=706.427..3056.476 rows=7593 loops=1)
          Buffers: shared hit=53193
          ->  GroupAggregate  (cost=108659.14..109001.73 rows=3 width=36) (actual time=600.700..1402.030 rows=3 loops=1)
                Group Key: r_1.radius_m
                Buffers: shared hit=5041
                ->  Sort  (cost=108659.14..108659.20 rows=24 width=36) (actual time=97.031..98.688 rows=12882 loops=1)
                      Sort Key: r_1.radius_m
                      Sort Method: quicksort  Memory: 1089kB
                      Buffers: shared hit=5041
                      ->  Nested Loop  (cost=4942.57..108658.59 rows=24 width=36) (actual time=64.562..95.149 rows=12882 loops=1)
                            Buffers: shared hit=5041
                            ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=63.862..63.868 rows=3 loops=1)
                            ->  Materialize  (cost=4942.57..108658.25 rows=8 width=32) (actual time=0.232..10.023 rows=4294 loops=3)
                                  Buffers: shared hit=5041
                                  ->  Bitmap Heap Scan on hotspot h_1  (cost=4942.57..108658.21 rows=8 width=32) (actual time=0.693..28.472 rows=4294 loops=1)
                                        Recheck Cond: (utc_date = '2026-11-17'::date)
                                        Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                        Rows Removed by Filter: 197
                                        Heap Blocks: exact=128
                                        Buffers: shared hit=5041
                                        ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4942.56 rows=4602 width=0) (actual time=0.622..0.622 rows=4491 loops=1)
                                              Index Cond: (utc_date = '2026-11-17'::date)
                                              Buffers: shared hit=493
                                        SubPlan 5
                                          ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_2  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=4357)
                                                Index Cond: (geom && h_1.geom)
                                                Filter: st_intersects(geom, h_1.geom)
                                                Buffers: shared hit=4420
          ->  Index Scan using mesh_block_geom_idx on mesh_block m_2  (cost=0.28..70.88 rows=1 width=765) (actual time=54.195..355.777 rows=2531 loops=3)
                Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h_1.geom, (r_1.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h_1.geom, (r_1.radius_m)::double precision, ''::text)), '-1'::double precision))))
                Rows Removed by Filter: 34090
                Buffers: shared hit=45933
  ->  Hash Full Join  (cost=9966.80..10960.84 rows=933 width=60) (actual time=4050.303..4067.095 rows=112 loops=1)
        Hash Cond: (n.radius_m = s.radius_m)
        Join Filter: (NOT (s.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
        Rows Removed by Join Filter: 3991
        Buffers: shared hit=364422
        ->  Merge Left Join  (cost=9964.64..10942.92 rows=933 width=25) (actual time=966.653..983.130 rows=81 loops=1)
              Merge Cond: (n.radius_m = n_1.radius_m)
              Join Filter: (NOT (m_1.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
              Rows Removed by Join Filter: 3380
              Buffers: shared hit=311229
              ->  GroupAggregate  (cost=4579.39..4598.05 rows=933 width=17) (actual time=908.121..922.806 rows=81 loops=1)
                    Group Key: n.radius_m, m.poa_code_2021
                    Buffers: shared hit=307901
                    ->  Sort  (cost=4579.39..4581.72 rows=933 width=9) (actual time=907.988..914.591 rows=85344 loops=1)
                          Sort Key: n.radius_m, m.poa_code_2021
                          Sort Method: quicksort  Memory: 5739kB
                          Buffers: shared hit=307901
                          ->  Nested Loop Left Join  (cost=280.10..4533.37 rows=933 width=9) (actual time=456.649..860.092 rows=85344 loops=1)
                                Buffers: shared hit=307901
                                ->  HashAggregate  (cost=279.81..289.14 rows=933 width=52) (actual time=456.621..490.252 rows=85344 loops=1)
                                      Group Key: n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
                                      Batches: 1  Memory Usage: 9233kB
                                      Buffers: shared hit=51902
                                      ->  CTE Scan on nearby n  (cost=0.00..186.54 rows=9327 width=52) (actual time=8.449..404.983 rows=119212 loops=1)
                                            Buffers: shared hit=51902
                                ->  Index Scan using mesh_block_pkey on mesh_block m  (cost=0.29..4.54 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=85344)
                                      Index Cond: (mb_code_2021 = n.mb_code_2021)
                                      Buffers: shared hit=255999
              ->  Materialize  (cost=5385.25..5595.10 rows=9327 width=17) (actual time=58.517..59.954 rows=3408 loops=1)
                    Buffers: shared hit=3328
                    ->  GroupAggregate  (cost=5385.25..5571.79 rows=9327 width=17) (actual time=58.513..59.794 rows=81 loops=1)
                          Group Key: n_1.radius_m, m_1.poa_code_2021
                          Buffers: shared hit=3328
                          ->  Sort  (cost=5385.25..5408.56 rows=9327 width=41) (actual time=58.486..58.913 rows=5613 loops=1)
                                Sort Key: n_1.radius_m, m_1.poa_code_2021, n_1.hotspot_id
                                Sort Method: quicksort  Memory: 587kB
                                Buffers: shared hit=3328
                                ->  Hash Left Join  (cost=4559.24..4770.26 rows=9327 width=41) (actual time=52.995..54.998 rows=5613 loops=1)
                                      Hash Cond: (n_1.mb_code_2021 = m_1.mb_code_2021)
                                      Buffers: shared hit=3328
                                      ->  HashAggregate  (cost=256.49..349.76 rows=9327 width=68) (actual time=38.891..39.733 rows=5613 loops=1)
                                            Group Key: n_1.radius_m, n_1.mb_code_2021, n_1.hotspot_id
                                            Batches: 1  Memory Usage: 1425kB
                                            ->  CTE Scan on nearby n_1  (cost=0.00..186.54 rows=9327 width=68) (actual time=0.018..7.697 rows=119212 loops=1)
                                      ->  Hash  (cost=3761.22..3761.22 rows=43322 width=17) (actual time=14.026..14.027 rows=43322 loops=1)
                                            Buckets: 65536  Batches: 1  Memory Usage: 2586kB
                                            Buffers: shared hit=3328
                                            ->  Seq Scan on mesh_block m_1  (cost=0.00..3761.22 rows=43322 width=17) (actual time=0.021..7.966 rows=43322 loops=1)
                                                  Buffers: shared hit=3328
        ->  Hash  (cost=2.04..2.04 rows=10 width=44) (actual time=3083.624..3083.625 rows=111 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 15kB
              Buffers: shared hit=53193
              ->  Subquery Scan on s  (cost=1.28..2.04 rows=10 width=44) (actual time=3082.123..3083.595 rows=111 loops=1)
                    Buffers: shared hit=53193
                    ->  GroupAggregate  (cost=1.28..1.94 rows=10 width=44) (actual time=3082.119..3083.578 rows=111 loops=1)
                          Group Key: a.radius_m, a.poa_code_2021
                          Filter: (sum(a.dwellings_exposed ORDER BY a.mb_code_2021) > '0'::double precision)
                          Buffers: shared hit=53193
                          ->  Sort  (cost=1.28..1.36 rows=29 width=76) (actual time=3082.077..3082.570 rows=7593 loops=1)
                                Sort Key: a.radius_m, a.poa_code_2021, a.mb_code_2021
                                Sort Method: quicksort  Memory: 608kB
                                Buffers: shared hit=53193
                                ->  CTE Scan on abs_share a  (cost=0.00..0.58 rows=29 width=76) (actual time=706.452..3063.277 rows=7593 loops=1)
                                      Buffers: shared hit=53193
Planning:
  Buffers: shared hit=306
Planning Time: 2.286 ms
JIT:
  Functions: 110
  Options: Inlining false, Optimization false, Expressions true, Deforming true
  Timing: Generation 5.456 ms (Deform 2.435 ms), Inlining 0.000 ms, Optimization 2.698 ms, Emission 61.496 ms, Total 69.651 ms
Execution Time: 4077.258 ms
```

Reading: `CTE abs_share` holds the 7,593 rows and finishes at 3056.476 ms, the Sort keyed `a.radius_m, a.poa_code_2021, a.mb_code_2021` is a quicksort in 608kB, the plan has no temp buffers, and the abs branch ends at 3083.595 ms.

### 2021-02-02, new (round 3)

```
Sort  (cost=37153.81..37154.31 rows=200 width=60) (actual time=3399.245..3399.261 rows=28 loops=1)
  Sort Key: (COALESCE(m.poa_code_2021, s.poa_code_2021)) NULLS FIRST, (COALESCE(n.radius_m, s.radius_m))
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=198759, temp read=12996 written=12996
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=0.002..0.004 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=0.000..0.001 rows=1 loops=1)
  CTE passing_set
    ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h  (cost=0.42..14163.86 rows=1 width=73) (actual time=0.091..8.179 rows=517 loops=1)
          Index Cond: (utc_date = '2021-02-02'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 16
          Buffers: shared hit=1030
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.006..0.006 rows=0 loops=518)
                  Index Cond: (geom && h.geom)
                  Filter: st_intersects(geom, h.geom)
                  Buffers: shared hit=519
  CTE nearby
    ->  Nested Loop  (cost=4.71..1927.40 rows=1166 width=58) (actual time=0.219..1461.901 rows=1347552 loops=1)
          Buffers: shared hit=149927
          ->  Nested Loop  (cost=0.00..0.11 rows=3 width=68) (actual time=0.096..9.622 rows=1551 loops=1)
                Buffers: shared hit=1030
                ->  CTE Scan on passing_set p  (cost=0.00..0.02 rows=1 width=64) (actual time=0.093..8.546 rows=517 loops=1)
                      Buffers: shared hit=1030
                ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.001 rows=3 loops=517)
          ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.132..0.861 rows=869 loops=1551)
                Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r.radius_m)::double precision))
                Rows Removed by Filter: 350
                Heap Blocks: exact=126722
                Buffers: shared hit=148897
                ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.121..0.121 rows=1219 loops=1551)
                      Index Cond: (geom && st_expand(p.geom, (r.radius_m)::double precision))
                      Buffers: shared hit=22175
  CTE abs_share
    ->  Nested Loop  (cost=14164.25..15186.41 rows=29 width=29) (actual time=53.061..271.043 rows=1137 loops=1)
          Buffers: shared hit=13182
          ->  GroupAggregate  (cost=14163.97..14241.28 rows=3 width=36) (actual time=49.171..130.809 rows=3 loops=1)
                Group Key: r_1.radius_m
                Buffers: shared hit=1030
                ->  Sort  (cost=14163.97..14163.98 rows=3 width=36) (actual time=4.381..4.593 rows=1551 loops=1)
                      Sort Key: r_1.radius_m
                      Sort Method: quicksort  Memory: 133kB
                      Buffers: shared hit=1030
                      ->  Nested Loop  (cost=0.42..14163.95 rows=3 width=36) (actual time=0.079..4.101 rows=1551 loops=1)
                            Buffers: shared hit=1030
                            ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h_1  (cost=0.42..14163.86 rows=1 width=32) (actual time=0.074..3.724 rows=517 loops=1)
                                  Index Cond: (utc_date = '2021-02-02'::date)
                                  Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                  Rows Removed by Filter: 16
                                  Buffers: shared hit=1030
                                  SubPlan 5
                                    ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_2  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=518)
                                          Index Cond: (geom && h_1.geom)
                                          Filter: st_intersects(geom, h_1.geom)
                                          Buffers: shared hit=519
                            ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.000 rows=3 loops=517)
          ->  Index Scan using mesh_block_geom_idx on mesh_block m_2  (cost=0.28..70.88 rows=1 width=765) (actual time=6.761..38.056 rows=379 loops=3)
                Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h_1.geom, (r_1.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h_1.geom, (r_1.radius_m)::double precision, ''::text)), '-1'::double precision))))
                Rows Removed by Filter: 7974
                Buffers: shared hit=12053
  ->  Hash Full Join  (cost=5814.87..5868.47 rows=200 width=60) (actual time=3388.690..3399.211 rows=28 loops=1)
        Hash Cond: (n.radius_m = s.radius_m)
        Join Filter: (NOT (s.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
        Rows Removed by Join Filter: 217
        Buffers: shared hit=198756, temp read=12996 written=12996
        ->  Merge Left Join  (cost=5812.71..5862.93 rows=200 width=25) (actual time=3114.149..3124.636 rows=22 loops=1)
              Merge Cond: (n.radius_m = n_1.radius_m)
              Join Filter: (NOT (m_1.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
              Rows Removed by Join Filter: 172
              Buffers: shared hit=185574, temp read=12996 written=12996
              ->  GroupAggregate  (cost=1392.12..1396.12 rows=200 width=17) (actual time=2489.284..2490.745 rows=22 loops=1)
                    Group Key: n.radius_m, m.poa_code_2021
                    Buffers: shared hit=182246, temp written=12995
                    ->  Sort  (cost=1392.12..1392.62 rows=200 width=9) (actual time=2489.222..2489.762 rows=10773 loops=1)
                          Sort Key: n.radius_m, m.poa_code_2021
                          Sort Method: quicksort  Memory: 721kB
                          Buffers: shared hit=182246, temp written=12995
                          ->  Nested Loop Left Join  (cost=35.27..1384.48 rows=200 width=9) (actual time=2439.025..2486.148 rows=10773 loops=1)
                                Buffers: shared hit=182246, temp written=12995
                                ->  HashAggregate  (cost=34.98..36.98 rows=200 width=52) (actual time=2438.991..2441.647 rows=10773 loops=1)
                                      Group Key: n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
                                      Batches: 1  Memory Usage: 1441kB
                                      Buffers: shared hit=149927, temp written=12995
                                      ->  CTE Scan on nearby n  (cost=0.00..23.32 rows=1166 width=52) (actual time=0.221..1961.752 rows=1347552 loops=1)
                                            Buffers: shared hit=149927, temp written=12995
                                ->  Index Scan using mesh_block_pkey on mesh_block m  (cost=0.29..6.73 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=10773)
                                      Index Cond: (mb_code_2021 = n.mb_code_2021)
                                      Buffers: shared hit=32319
              ->  Materialize  (cost=4420.58..4446.82 rows=1166 width=17) (actual time=624.859..633.852 rows=184 loops=1)
                    Buffers: shared hit=3328, temp read=12996 written=1
                    ->  GroupAggregate  (cost=4420.58..4443.90 rows=1166 width=17) (actual time=624.855..633.825 rows=22 loops=1)
                          Group Key: n_1.radius_m, m_1.poa_code_2021
                          Buffers: shared hit=3328, temp read=12996 written=1
                          ->  Sort  (cost=4420.58..4423.50 rows=1166 width=41) (actual time=624.827..627.574 rows=46818 loops=1)
                                Sort Key: n_1.radius_m, m_1.poa_code_2021, n_1.hotspot_id
                                Sort Method: quicksort  Memory: 4828kB
                                Buffers: shared hit=3328, temp read=12996 written=1
                                ->  Hash Left Join  (cost=4334.81..4361.19 rows=1166 width=41) (actual time=542.550..560.097 rows=46818 loops=1)
                                      Hash Cond: (n_1.mb_code_2021 = m_1.mb_code_2021)
                                      Buffers: shared hit=3328, temp read=12996 written=1
                                      ->  HashAggregate  (cost=32.06..43.72 rows=1166 width=68) (actual time=524.812..533.899 rows=46818 loops=1)
                                            Group Key: n_1.radius_m, n_1.mb_code_2021, n_1.hotspot_id
                                            Batches: 1  Memory Usage: 9745kB
                                            Buffers: temp read=12996 written=1
                                            ->  CTE Scan on nearby n_1  (cost=0.00..23.32 rows=1166 width=68) (actual time=0.025..129.096 rows=1347552 loops=1)
                                                  Buffers: temp read=12996 written=1
                                      ->  Hash  (cost=3761.22..3761.22 rows=43322 width=17) (actual time=17.635..17.636 rows=43322 loops=1)
                                            Buckets: 65536  Batches: 1  Memory Usage: 2586kB
                                            Buffers: shared hit=3328
                                            ->  Seq Scan on mesh_block m_1  (cost=0.00..3761.22 rows=43322 width=17) (actual time=0.021..9.598 rows=43322 loops=1)
                                                  Buffers: shared hit=3328
        ->  Hash  (cost=2.04..2.04 rows=10 width=44) (actual time=274.525..274.526 rows=27 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 10kB
              Buffers: shared hit=13182
              ->  Subquery Scan on s  (cost=1.28..2.04 rows=10 width=44) (actual time=274.325..274.517 rows=27 loops=1)
                    Buffers: shared hit=13182
                    ->  GroupAggregate  (cost=1.28..1.94 rows=10 width=44) (actual time=274.323..274.512 rows=27 loops=1)
                          Group Key: a.radius_m, a.poa_code_2021
                          Filter: (sum(a.dwellings_exposed ORDER BY a.mb_code_2021) > '0'::double precision)
                          Buffers: shared hit=13182
                          ->  Sort  (cost=1.28..1.36 rows=29 width=76) (actual time=274.305..274.352 rows=1137 loops=1)
                                Sort Key: a.radius_m, a.poa_code_2021, a.mb_code_2021
                                Sort Method: quicksort  Memory: 111kB
                                Buffers: shared hit=13182
                                ->  CTE Scan on abs_share a  (cost=0.00..0.58 rows=29 width=76) (actual time=53.065..271.872 rows=1137 loops=1)
                                      Buffers: shared hit=13182
Planning:
  Buffers: shared hit=306
Planning Time: 2.188 ms
Execution Time: 3412.037 ms
```

Reading: `CTE abs_share` holds 1,137 rows and finishes at 271.872 ms, its sort is a quicksort in 111kB, and the abs branch ends at 274.517 ms; the temp buffers in this plan belong to `CTE nearby`, which writes its 1,347,552 rows to a temporary file in every form.

## Limits

- One machine, luminosity, and one set of twelve runs per date. Three counted runs per form give medians, not confidence intervals.
- The disk is a shared rotational device that other services use. The 1.7 s spread of the abs branch in production on 2026-11-17 in the st-845d runs was not reproduced in this set (0.40 s over the three counted production runs, 3827.1 to 4227.0 ms), and the host-wide IO measures do not explain the spread that remains.
- The dates were loaded and compared at diff time only. Rows loaded later, or a new building version, are not covered.
- The comparison is with the release in production, which lacks st-845d. The `main` form isolates this change from st-845d for timings, but the diff compares only `prod` and `new`.
- The change reaches luminosity only through a later `deploy/ship.sh` run from main, which this story does not do. Once it is deployed, the deployed sha256 changes and `diff.py` exits with code 4.
