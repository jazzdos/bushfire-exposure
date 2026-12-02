# Exposure query join order: mesh blocks after DISTINCT

## Question and decision

st-694b (`docs/research/2026-11-23-exposure-query-plans.md`) found that in `exposure_daily.sql` the `mesh_block` join sat above 1,347,552 building matches on 2021-02-02, for 10,773 distinct buildings. The per-match `mesh_block_pkey` probe took about 5.9 s of the 8.0 s that the `nearby` CTE took. st-845d was filed to switch the building count to the dissolved-buffer form that st-694b measured as faster on that date.

A prototype on 2026-11-23 tested the dissolved form on the dense NRT date 2026-11-17 (4294 passing hotspots). The dissolved form lost there, as set out in the section "Dissolved form rejected for dense dates". The story was parked with that question. On 2026-11-28 the project owner approved option (a): keep the production `ST_DWithin` pair form for `buildings_exposed` and `hotspots`, and move the `mesh_block` join after the DISTINCT step. The other criteria were kept, and the research note was to record the dissolved form as rejected.

AC4 was amended after its result was known. The original AC4 compared the median Execution Time of the whole new SELECT against production on 2021-02-02 and on 2026-11-17. The timings were taken on 2026-11-28 and the whole-statement criterion failed on 2026-11-17 (new 6457.9 ms against production 5648.7 ms). On 2026-12-02 the project owner amended AC4 to judge the changed branch instead: the median over the three warm runs of the single Merge Left Join node that joins `exposed` and `hit`. The reason for the amendment is that the unchanged `abs_exposed` branch has an identical plan in both forms, contains an Incremental Sort that spills about 419 MB to disk, and varies from run to run (4.1 to 5.8 s on 2026-11-17) by more than the whole saving. The whole-statement medians are reported below and are not judged. The spill is covered by the follow-up story st-970e.

Outcome. AC2 passes: the new SQL and the production SQL return identical rows on all 380 dates compared (365 dates of the 2020-21 season and 15 NRT dates), 40,190 rows on each side and 0 differing rows in every column. AC4, as amended, passes: the changed-branch median falls from 12274.5 ms to 4014.5 ms on 2021-02-02 (3.06 times faster) and from 1186.7 ms to 1007.2 ms on 2026-11-17 (1.18 times faster, 15.1 percent shorter). The whole-statement median is lower on 2021-02-02 (4570.2 ms against 12650.2 ms) and higher on 2026-11-17 (6457.9 ms against 5648.7 ms).

## The change

Only `src/fire_exposure/sql/transforms/exposure_daily.sql` changed in SQL. The parameters, `radius`, `passing` (the publish SQL copies it word for word and tests extract it by regex), `passing_set`, `buffer_union`, `abs_exposed`, `counted` and the final SELECT are as before.

`version_building` no longer joins `ref.mesh_block` and carries the mesh block code instead of the Postal Area.

```sql
-- before
version_building AS NOT MATERIALIZED (
    SELECT b.osm_type, b.osm_id, b.geom, m.poa_code_2021
    FROM ref.building b
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = b.mb_code_2021
    WHERE b.version_id = %(building_version_id)s::integer
),
-- after
version_building AS NOT MATERIALIZED (
    SELECT b.osm_type, b.osm_id, b.geom, b.mb_code_2021
    FROM ref.building b
    WHERE b.version_id = %(building_version_id)s::integer
),
```

`nearby` is still MATERIALIZED and holds the same `ST_DWithin` pairs. It carries `mb_code_2021` in place of `poa_code_2021`.

```sql
-- before
nearby AS MATERIALIZED (
    SELECT r.radius_m, vb.osm_type, vb.osm_id, vb.poa_code_2021, p.hotspot_id
    FROM passing_set p
    CROSS JOIN radius r
    JOIN version_building vb ON ST_DWithin(vb.geom, p.geom, r.radius_m)
),
-- after
nearby AS MATERIALIZED (
    SELECT r.radius_m, vb.osm_type, vb.osm_id, vb.mb_code_2021, p.hotspot_id
    FROM passing_set p
    CROSS JOIN radius r
    JOIN version_building vb ON ST_DWithin(vb.geom, p.geom, r.radius_m)
),
```

`exposed` takes DISTINCT over (radius, building, mesh block), then joins `mesh_block` once per distinct building.

```sql
-- before
exposed AS (
    SELECT d.radius_m, d.poa_code_2021, count(*) AS buildings_exposed
    FROM (
        SELECT DISTINCT n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
        FROM nearby n
    ) d
    GROUP BY d.radius_m, d.poa_code_2021
),
-- after
exposed AS (
    SELECT d.radius_m, m.poa_code_2021, count(*) AS buildings_exposed
    FROM (
        SELECT DISTINCT n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
        FROM nearby n
    ) d
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = d.mb_code_2021
    GROUP BY d.radius_m, m.poa_code_2021
),
```

`hit` takes DISTINCT over (radius, mesh block, hotspot), joins `mesh_block`, and counts distinct hotspots per radius and Postal Area.

```sql
-- before
hit AS (
    SELECT n.radius_m, n.poa_code_2021, count(DISTINCT n.hotspot_id) AS hotspots
    FROM nearby n
    GROUP BY n.radius_m, n.poa_code_2021
),
-- after
hit AS (
    SELECT d.radius_m, m.poa_code_2021, count(DISTINCT d.hotspot_id) AS hotspots
    FROM (
        SELECT DISTINCT n.radius_m, n.mb_code_2021, n.hotspot_id
        FROM nearby n
    ) d
    LEFT JOIN ref.mesh_block m ON m.mb_code_2021 = d.mb_code_2021
    GROUP BY d.radius_m, m.poa_code_2021
),
```

The result is exact by construction:

- `ref.building` has the primary key (version_id, osm_type, osm_id), so a building in a version has one `mb_code_2021`.
- `ref.mesh_block` has the primary key `mb_code_2021`, so the Postal Area is a function of the mesh block code. The join adds no rows and drops none (it is a LEFT JOIN on a key).
- Counting distinct (radius, building) after the join, per Postal Area, equals counting distinct (radius, building, Postal Area) before it, because each building has one Postal Area. For `hit`, a distinct (radius, mesh block, hotspot) maps each hotspot to the Postal Area of the mesh block, and `count(DISTINCT hotspot_id)` per (radius, Postal Area) collapses two mesh blocks of one Postal Area that share a hotspot, as before.
- A NULL or missing `mb_code_2021` gives a NULL `poa_code_2021`, as before. The caller still counts it as unassigned.
- `nearby` holds the same pairs, so no buffer approximation enters `buildings_exposed` or `hotspots`.

The header comment in the SQL file explains the join order and cites this note.

## Dissolved form rejected for dense dates

The dissolved-buffer form measured in st-694b (one buffer per radius unioned over the passing hotspots, then intersected with the buildings) was compared with the production pair form on 2026-11-23 for the story's park question. The prototype statements and their outputs were kept in a temporary directory on the workstation that no longer exists, so the figures below are cited as recorded on the board on 2026-11-23 and are not reproducible from this repository.

All runs were read-only `EXPLAIN (ANALYZE, BUFFERS)` on luminosity from 15:40Z to 16:05Z on 2026-11-23, default profile, building version 1. No Dagster run was active and nothing was written.

| Form | 2026-11-17 (4294 passing) | 2021-02-02 (517 passing) |
|---|---|---|
| Production full SELECT | 5562, 5646, 4936 ms (median 5562) | 11613 ms (st-694b) |
| Dissolved lower bound, shared union | 6022, 6185, 6687 ms (about 1.33 s JIT per run) | 5483 ms |
| Dissolved with its own quad_segs-32 union plus pair-based hotspots | 8823 ms | 6621 ms |
| Production pair form, mesh_block joined after DISTINCT | 5654, 4326, 4846, 4441 ms | 3495, 3036 ms |

The lower bound is not exact. It reuses the existing ABS `buffer_union`, applies `ST_Subdivide` 256 and a plain `ST_Intersects`, and computes `hotspots` from pairs. The last row is exact because it uses the same `ST_DWithin` pairs as production.

The dissolved form loses on 2026-11-17 for these reasons:

- The per-radius union of 12,882 buffers costs 1.25 s at quad_segs 8 and 1.84 s at quad_segs 32.
- Production's whole building count on that date costs about 1.16 s (119,212 pairs, 485 ms of probes).
- The ABS step takes 3.9 s and is the same in both forms.
- Exact by design needs a second, shrunk inner union (another 1.25 to 1.84 s) or a recheck of every candidate.
- The `hotspots` column needs a pair enumeration either way.
- The dissolved cost estimate also triggers JIT inlining and optimisation, about 1.3 s.

On 2021-02-02 the pair form with the join after DISTINCT measured 3495 and 3036 ms in the prototype, against 5483 and 6621 ms for the two dissolved forms. On 2026-11-17 it measured 4326 to 5654 ms, against 6022 to 6687 ms for the dissolved lower bound and 8823 ms for the exact dissolved form.

## Exactness

The new SQL and the production SQL enumerate the same `ST_DWithin` pairs, so the argument above covers the counts. Three tests added in this story guard it. They need Colima and `scripts/db-up`.

- `tests/test_exposure_plan.py::test_exposure_plan_joins_mesh_block_outside_nearby` runs `EXPLAIN` of the exposure SQL on the fixture used by the other plan tests. It asserts that the `CTE nearby` subtree reads no `mesh_block` relation and still probes the building GiST index, and that the whole plan does read `mesh_block`. Against the SQL before the change it fails with `assert 'mesh_block' not in {'building_v1', 'mesh_block'}` at `tests/test_exposure_plan.py:85` (1 failed, 4 deselected). The helpers `cte_plan` and `scanned_relations` are in `tests/exposure_plan_helpers.py`.
- `tests/test_exposure.py::test_building_between_inscribed_buffer_and_circle_counts[1000|5000|10000]` places a building at bearing pi/128 from the hotspot and at distance r - 0.05 m. It first asserts that `ST_DWithin` is true and that `ST_Intersects` is false with both `ST_Buffer(h, r)` and `ST_Buffer(h, r, 'quad_segs=32')`. It then asserts that the building is counted (one row with 1 building and 1 hotspot) at r and at every larger radius. This test passes before and after the change. It is the guard that the pair form keeps counting a building that an inscribed buffer would miss.
- `tests/test_exposure.py::test_hotspot_near_two_mesh_blocks_of_one_postal_area_counted_once` places two buildings in two mesh blocks of Postal Area 6001 and one hotspot within reach of both. It expects 2 buildings and 1 hotspot at every radius, so `hit` collapses the two mesh blocks into one Postal Area.

On 2026-11-28 the targeted runs gave 5 passed for `tests/test_exposure_plan.py` and 4 passed for `-k "inscribed or two_mesh_blocks"`. The full suite gave 1140 passed, 1 skipped and 3 deselected, and lint and mypy were clean.

## Equivalence diff on luminosity

### Setup

- Release `d6e082b` on luminosity. The deployed `exposure_daily.sql` has sha256 `5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec`. The new file has sha256 `93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627`. The script exits with code 4 if either differs from these values.
- Building version 1 (`extract_date` 2026-11-21, 388,631 rows), the only loaded version, and the default profile.
- Parameters as `compute_exposure` binds them: `utc_date`, `building_version_id`, `radii` from the config, `viirs_confidence`, `modis_min_confidence_pct`, `sp_excluded_types` and `apply_static_mask` from the default profile.
- One `REPEATABLE READ READ ONLY` transaction per date, with `default_transaction_read_only` on, `statement_timeout` 1200 s and no prepared statements. Per date the passing count, the production SQL and the new SQL run in that transaction, which is rolled back at the end.
- Guard, checked before each date: not between 01:50Z and 04:30Z, no Dagster run in STARTED, STARTING, QUEUED or CANCELING, and no other active client statement on the `exposure` database (six checks 10 s apart). The script exits with code 3 if the guard trips. No guard trip occurred.
- Run window (first and last `started_at`): 2026-12-02T04:34:30Z to 2026-12-02T05:01:36Z. The driver waited for the quiet window to end before it started.
- Server settings, identical in all 20 META lines: PostgreSQL 17.5 (Debian 17.5-1.pgdg110+1, x86_64, gcc 10.2.1), PostGIS 3.5.2, GEOS 3.9.0, `work_mem` 32MB, `shared_buffers` 512MB, `jit` on, `max_parallel_workers_per_gather` 2.

### Date selection

The dates were listed at 2026-12-02T03:39Z. They are every calendar date from 2020-07-01 to 2021-06-30 (365 dates) plus every date in `mart.exposure_current` outside that range (15 NRT dates, 2026-11-17 to 2026-12-01), 380 dates in all. The NRT query was:

```sql
SELECT e.utc_date, bool_or(s.product = 'NRT') AS has_nrt_slice, bool_or(s.product = 'SP') AS has_sp_slice FROM (SELECT DISTINCT utc_date FROM mart.exposure_current) e LEFT JOIN core.hotspot_slice s ON s.utc_date = e.utc_date WHERE e.utc_date NOT BETWEEN DATE '2020-07-01' AND DATE '2021-06-30' GROUP BY e.utc_date ORDER BY 1
```

It returned 2026-11-17, 2026-11-18, 2026-11-19, 2026-11-20, 2026-11-21, 2026-11-22, 2026-11-23, 2026-11-24, 2026-11-25, 2026-11-26, 2026-11-27, 2026-11-28, 2026-11-29, 2026-11-30 and 2026-12-01. No date outside the season lacked an NRT slice. 364 of the 365 season dates are in `mart.exposure_current`; the diff covers all 365. The one date with no rows on either side is 2021-02-07, which has no passing hotspots.

### Method

The script below reads the deployed SQL from the code container, takes the new SQL from the `NEW_SQL_B64` environment variable, and prints one JSON line per date. `identical_lists` is true when the two ordered row lists are equal. `differing_rows` counts (Postal Area, radius) keys whose row differs or exists on one side only. `digest_prod` and `digest_new` are sha256 digests of the row lists.

```python
"""Read-only st-845d diff: production exposure SQL against the new SQL, per date.

Run inside the code container:
    python -I - <building_version_id> <YYYY-MM-DD> [<YYYY-MM-DD> ...]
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
    "new": "93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627",
}
OPTIONS = "-c default_transaction_read_only=on -c statement_timeout=1200000"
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
    version = int(sys.argv[1])
    days = [date.fromisoformat(a) for a in sys.argv[2:]]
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
        for day in days:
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

A resumable driver ran it over `ssh` with the script on stdin, in chunks of 20 dates, appending each JSON line to a local file and skipping dates already done. Nothing was written on luminosity, and the driver stopped on any difference or sha mismatch and waited and retried when the guard tripped.

### Results

| Measure | Value |
|---|---|
| Dates compared | 380 (365 season, 15 NRT), none missing or extra |
| Dates with rows | 379 |
| Rows, production | 40,190 |
| Rows, new | 40,190 |
| Rows with an unassigned (NULL) Postal Area, production | 216 |
| Differing rows | 0 |
| Rows only in production, only in new | 0, 0 |
| Differing `buildings_exposed` | 0 |
| Differing `hotspots` | 0 |
| Differing `abs_dwellings_exposed` | 0 |
| Differing `osm_buildings_per_dwelling` | 0 |
| Dates whose ordered row lists are not identical | 0 |
| Dates whose digests differ | 0 |
| Building versions | 1 |
| Densest date | 2021-04-24 (7552 passing hotspots, 386 rows) |

The statement times in the diff are single runs, one production run then one new run per date, and are not judged. Totals were 864.2 s for production and 725.1 s for new.

Per month:

| month | dates | rows compared | differing rows | prod s | new s |
|---|---|---|---|---|---|
| 2020-07 | 31 | 3341 | 0 | 58.3 | 38.2 |
| 2020-08 | 31 | 2940 | 0 | 33.1 | 29.2 |
| 2020-09 | 30 | 3558 | 0 | 55.8 | 42.6 |
| 2020-10 | 31 | 3501 | 0 | 71.6 | 54.6 |
| 2020-11 | 30 | 2325 | 0 | 67.1 | 52.2 |
| 2020-12 | 31 | 1969 | 0 | 40.6 | 36.5 |
| 2021-01 | 31 | 1918 | 0 | 45.7 | 39.4 |
| 2021-02 | 28 | 1260 | 0 | 45.1 | 25.2 |
| 2021-03 | 31 | 3995 | 0 | 40.9 | 34.8 |
| 2021-04 | 30 | 6568 | 0 | 164.5 | 162.0 |
| 2021-05 | 31 | 4830 | 0 | 118.2 | 119.1 |
| 2021-06 | 30 | 2896 | 0 | 43.6 | 40.5 |
| 2026-11 | 14 | 1021 | 0 | 76.3 | 48.1 |
| 2026-12 | 1 | 68 | 0 | 3.4 | 2.6 |

NRT dates:

| date | passing hotspots | rows | differing rows | prod ms | new ms |
|---|---|---|---|---|---|
| 2026-11-17 | 4294 | 112 | 0 | 4790.4 | 6291.4 |
| 2026-11-18 | 3621 | 57 | 0 | 2996.8 | 2720.8 |
| 2026-11-19 | 3488 | 55 | 0 | 2775.2 | 2998.2 |
| 2026-11-20 | 3558 | 90 | 0 | 4489.0 | 4227.8 |
| 2026-11-21 | 2368 | 38 | 0 | 1478.3 | 1635.1 |
| 2026-11-22 | 2128 | 47 | 0 | 2065.9 | 2149.6 |
| 2026-11-23 | 2624 | 85 | 0 | 3020.3 | 2406.6 |
| 2026-11-24 | 3072 | 60 | 0 | 2441.1 | 2394.6 |
| 2026-11-25 | 2791 | 57 | 0 | 3932.5 | 2997.7 |
| 2026-11-26 | 1781 | 67 | 0 | 2294.6 | 2218.6 |
| 2026-11-27 | 1930 | 176 | 0 | 35631.5 | 8391.8 |
| 2026-11-28 | 2114 | 76 | 0 | 2943.5 | 2811.2 |
| 2026-11-29 | 4472 | 67 | 0 | 3932.0 | 3520.4 |
| 2026-11-30 | 4297 | 34 | 0 | 3476.9 | 3375.6 |
| 2026-12-01 | 2551 | 68 | 0 | 3355.6 | 2567.2 |

On 2026-11-27 the production run took 35,631.5 ms against 8,391.8 ms for the new SQL, with 176 rows. This was one run and the cause was not investigated.

### Informational mart comparison

For each date the production SQL output with an assigned Postal Area was compared with `mart.exposure_daily` for the default profile and version 1. They were equal on 380 of 380 dates, with no unequal date. This comparison is not part of AC2.

## Timings

### Setup

The timings ran on luminosity on 2026-11-28 from 08:11Z to 08:14Z (statement start 08:11:51Z to 08:14:13Z), on release `d6e082b`, building version 1 and the default profile. The script below (reflowed by `ruff format` after the runs, with no change in behaviour) was streamed into the code container with the date and the form as arguments, and the new SQL in `NEW_SQL_B64`. It checks the same guard as the diff, runs `EXPLAIN (ANALYZE, BUFFERS)` of the whole statement and prints the plan followed by a SUMMARY line. For each date and form there was one warm-up run and three counted warm runs, alternating production and new. All 16 runs passed the guard. The sha256 values are those of the diff. The passing hotspot counts were 517 on 2021-02-02 and 4294 on 2026-11-17.

```python
"""Read-only st-845d timing: EXPLAIN (ANALYZE, BUFFERS) of one exposure form."""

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

OPTIONS = "-c default_transaction_read_only=on -c statement_timeout=1200000"
ACTIVE = ["STARTED", "STARTING", "QUEUED", "CANCELING"]
PASSING_CTE = re.compile(r"passing AS NOT MATERIALIZED \(.*?\n\),\n", re.S)


def guard(conn: psycopg.Connection, dagster: psycopg.Connection) -> str | None:
    now = datetime.now(UTC).time()
    if clock(1, 50) <= now < clock(4, 30):
        return f"quiet window at {now:%H:%M}Z"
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


def main() -> int:
    day, form = date.fromisoformat(sys.argv[1]), sys.argv[2]
    texts = {
        "prod": exposure.TRANSFORM_PATH.read_text(),
        "new": base64.b64decode(os.environ["NEW_SQL_B64"]).decode(),
    }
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
        version = exposure.current_building_version(conn)
        params = {
            "utc_date": day,
            "building_version_id": version,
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
        lines = [
            row[0] for row in conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
        ]
    plan = "\n".join(lines)
    print(plan)
    jit = re.search(r"Timing: .*Total ([0-9.]+) ms", plan)
    summary = {
        "date": str(day),
        "form": form,
        "sql_sha256": hashlib.sha256(text.encode()).hexdigest(),
        "building_version": version,
        "passing_hotspots": passing,
        "started_at": started.isoformat(),
        "planning_ms": float(re.search(r"Planning Time: ([0-9.]+) ms", plan)[1]),
        "execution_ms": float(re.search(r"Execution Time: ([0-9.]+) ms", plan)[1]),
        "jit_total_ms": float(jit[1]) if jit else None,
    }
    print("SUMMARY " + json.dumps(summary), flush=True)
    return 0


sys.exit(main())
```

Run it as follows, with the date and `prod` or `new` as the last two arguments. The `docker ps` lookup finds the code container by its compose labels, and its `$(...)` is escaped so that the remote shell runs it:

```sh
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n')
ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2021-02-02 new" < explain.py
```

### Amended AC4

The criterion as amended on 2026-12-02 by the project owner, after the 2026-11-28 results were known: the median over runs 1 to 3 of the changed branch, the single Merge Left Join node that joins `exposed` and `hit`, is lower for the new SQL than for production on both 2021-02-02 and 2026-11-17. The whole-statement Execution Time is reported and is not judged. The original wording compared the whole-statement median and failed on 2026-11-17. The amendment came after that result and the reason is given in the first section. Production SQL on luminosity was re-verified unchanged (release `d6e082b`, sha256 `5bb40abb...`) on 2026-12-02 before the diff, so the timings were not repeated.

The columns are Execution Time of the whole statement, the actual total time of the changed branch node, the actual total time of the `abs_exposed` branch (the node under the final Hash Full Join that aggregates the dwellings), the actual total time of the `nearby` CTE, and the JIT total.

### 2021-02-02 (517 passing hotspots)

| run | form | Execution ms | changed branch ms | abs_exposed branch ms | nearby ms | JIT ms |
|---|---|---|---|---|---|---|
| warm-up | prod | 20175.422 | 19824.145 | 326.135 | 14914.181 | - |
| warm-up | new | 4182.424 | 3227.882 | 405.643 | 1487.403 | - |
| 1 | prod | 12650.206 | 12274.541 | 351.191 | 8011.851 | - |
| 1 | new | 4570.150 | 4014.499 | 287.361 | 1888.318 | - |
| 2 | prod | 12443.642 | 11926.901 | 289.334 | 7914.410 | - |
| 2 | new | 4032.708 | 3613.668 | 402.569 | 1726.910 | - |
| 3 | prod | 13041.871 | 12707.625 | 309.122 | 8506.750 | - |
| 3 | new | 5020.433 | 4697.321 | 308.780 | 1672.672 | - |

Medians of runs 1 to 3:

| form | Execution ms | changed branch ms | abs_exposed branch ms | nearby ms | JIT ms |
|---|---|---|---|---|---|
| prod | 12650.206 | 12274.541 | 309.122 | 8011.851 | - |
| new | 4570.150 | 4014.499 | 308.780 | 1726.910 | - |

Changed-branch median: new 4014.499 ms against production 12274.541 ms, a ratio of 3.058. AC4 passes for this date. Whole-statement median, reported and not judged: new 4570.150 ms against production 12650.206 ms, lower for new (ratio 2.768).

### 2026-11-17 (4294 passing hotspots)

| run | form | Execution ms | changed branch ms | abs_exposed branch ms | nearby ms | JIT ms |
|---|---|---|---|---|---|---|
| warm-up | prod | 6976.837 | 1277.659 | 5640.409 | 970.613 | 71.939 |
| warm-up | new | 13590.841 | 870.371 | 4454.823 | 333.670 | 79.031 |
| 1 | prod | 5317.796 | 1126.048 | 4132.640 | 881.296 | 67.296 |
| 1 | new | 6457.880 | 1007.170 | 5401.141 | 379.102 | 70.257 |
| 2 | prod | 5648.726 | 1260.230 | 4340.219 | 1005.020 | 74.843 |
| 2 | new | 7799.319 | 941.729 | 5759.276 | 345.698 | 72.295 |
| 3 | prod | 7069.866 | 1186.667 | 5827.382 | 922.905 | 103.217 |
| 3 | new | 5551.929 | 1018.627 | 4481.051 | 440.617 | 83.168 |

Medians of runs 1 to 3:

| form | Execution ms | changed branch ms | abs_exposed branch ms | nearby ms | JIT ms |
|---|---|---|---|---|---|
| prod | 5648.726 | 1186.667 | 4340.219 | 922.905 | 74.843 |
| new | 6457.880 | 1007.170 | 5401.141 | 379.102 | 72.295 |

Changed-branch median: new 1007.170 ms against production 1186.667 ms, a ratio of 1.178 and 179.5 ms (15.1 percent) less. The new changed branch is also faster in every one of the three runs (1007.2, 941.7 and 1018.6 ms against 1126.0, 1260.2 and 1186.7 ms). AC4 passes for this date. Whole-statement median, reported and not judged: new 6457.880 ms against production 5648.726 ms, higher for new (ratio 0.875).

Overall, AC4 as amended: PASS.

### Where the time goes

On 2021-02-02 the per-match join was the cost. The `nearby` CTE falls from a median 8011.9 ms to 1726.9 ms, matches are 125 times the distinct buildings (1,347,552 against 10,773), and the joins after DISTINCT touch only 10,773 buildings and 46,818 distinct (radius, mesh block, hotspot) rows.

On 2026-11-17 the gain is small because matches are only 1.4 times the distinct buildings (119,212 against 85,344). The `nearby` median falls from 922.9 ms to 379.1 ms. In the median new plan, `exposed` then spends about 410 ms on 85,344 `mesh_block_pkey` probes after DISTINCT (the Nested Loop Left Join runs from 468 ms to 879 ms), and `hit` adds a hash join of 5,613 rows against a Seq Scan of `mesh_block` (about 17 ms). The net saving on the branch is 179.5 ms.

The rest of the whole-statement time on 2026-11-17 is the `abs_exposed` branch, whose SQL is unchanged and whose plan is identical in both forms. It takes 4.1 to 5.8 s in the counted runs of both forms (4132.6 to 5827.4 ms), 74 to 84 percent of Execution Time. It contains an Incremental Sort with two pre-sorted groups that spills to disk (external merge, peak 419,328 kB). Its spread across runs, 1.7 s in production and 1.3 s in new, is larger than the 179.5 ms saved, so the whole-statement median on this date is decided by `abs_exposed` and not by the changed SQL. JIT is 67 to 103 ms in both forms on 2026-11-17, and the 2021-02-02 plans have no JIT section. Follow-up story st-970e covers the spill.

## Plans

The plans are the changed-branch median runs: 2021-02-02 production run 1, 2021-02-02 new run 1, 2026-11-17 production run 3 and 2026-11-17 new run 1. The SUMMARY line is omitted.

### 2021-02-02, production (run 1)

```
Sort  (cost=30561.32..30561.82 rows=200 width=60) (actual time=12625.923..12625.939 rows=28 loops=1)
  Sort Key: (COALESCE(e.poa_code_2021, m.poa_code_2021)) NULLS FIRST, (COALESCE(e.radius_m, r.radius_m))
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=4205722, temp read=21735 written=21738
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=0.002..0.037 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=0.000..0.001 rows=1 loops=1)
  CTE passing_set
    ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h_1  (cost=0.42..13516.53 rows=1 width=73) (actual time=0.085..11.422 rows=517 loops=1)
          Index Cond: (utc_date = '2021-02-02'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 16
          Buffers: shared hit=1007
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s  (cost=0.14..20.65 rows=1 width=0) (actual time=0.008..0.008 rows=0 loops=518)
                  Index Cond: (geom && h_1.geom)
                  Filter: st_intersects(geom, h_1.geom)
                  Buffers: shared hit=519
  CTE nearby
    ->  Nested Loop Left Join  (cost=5.00..2327.90 rows=1166 width=51) (actual time=0.255..8011.851 rows=1347552 loops=1)
          Buffers: shared hit=4192560
          ->  Nested Loop  (cost=4.71..1927.40 rows=1166 width=58) (actual time=0.190..2122.162 rows=1347552 loops=1)
                Buffers: shared hit=149904
                ->  Nested Loop  (cost=0.00..0.11 rows=3 width=68) (actual time=0.090..13.490 rows=1551 loops=1)
                      Buffers: shared hit=1007
                      ->  CTE Scan on passing_set p  (cost=0.00..0.02 rows=1 width=64) (actual time=0.086..11.877 rows=517 loops=1)
                            Buffers: shared hit=1007
                      ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.001 rows=3 loops=517)
                ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.145..1.260 rows=869 loops=1551)
                      Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r_1.radius_m)::double precision))
                      Rows Removed by Filter: 350
                      Heap Blocks: exact=126722
                      Buffers: shared hit=148897
                      ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.131..0.131 rows=1219 loops=1551)
                            Index Cond: (geom && st_expand(p.geom, (r_1.radius_m)::double precision))
                            Buffers: shared hit=22175
          ->  Index Scan using mesh_block_pkey on mesh_block m_1  (cost=0.29..0.34 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=1347552)
                Index Cond: (mb_code_2021 = b.mb_code_2021)
                Buffers: shared hit=4042656
  ->  Hash Full Join  (cost=13779.31..14709.22 rows=200 width=60) (actual time=12426.952..12625.855 rows=28 loops=1)
        Hash Cond: (r.radius_m = e.radius_m)
        Join Filter: (NOT (m.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
        Rows Removed by Join Filter: 217
        Buffers: shared hit=4205719, temp read=21735 written=21738
        ->  GroupAggregate  (cost=13613.64..14540.55 rows=10 width=17) (actual time=152.383..351.191 rows=27 loops=1)
              Group Key: r.radius_m, m.poa_code_2021
              Filter: (sum(((m.dwellings)::double precision * CASE WHEN st_covers((st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), m.geom) THEN '1'::double precision ELSE (st_area(st_intersection(m.geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), '-1'::double precision)) / st_area(m.geom)) END) ORDER BY m.mb_code_2021) > '0'::double precision)
              Buffers: shared hit=13159
              ->  Incremental Sort  (cost=13613.64..13807.50 rows=29 width=801) (actual time=148.825..317.131 rows=1137 loops=1)
                    Sort Key: r.radius_m, m.poa_code_2021, m.mb_code_2021
                    Presorted Key: r.radius_m
                    Full-sort Groups: 3  Sort Method: quicksort  Average Memory: 610kB  Peak Memory: 610kB
                    Pre-sorted Groups: 2  Sort Method: quicksort  Average Memory: 1552kB  Peak Memory: 1929kB
                    Buffers: shared hit=13060
                    ->  Nested Loop  (cost=13516.92..13806.61 rows=29 width=801) (actual time=62.411..312.427 rows=1137 loops=1)
                          Buffers: shared hit=13060
                          ->  GroupAggregate  (cost=13516.64..13593.94 rows=3 width=36) (actual time=58.295..174.399 rows=3 loops=1)
                                Group Key: r.radius_m
                                Buffers: shared hit=1007
                                ->  Sort  (cost=13516.64..13516.65 rows=3 width=36) (actual time=4.894..5.207 rows=1551 loops=1)
                                      Sort Key: r.radius_m
                                      Sort Method: quicksort  Memory: 133kB
                                      Buffers: shared hit=1007
                                      ->  Nested Loop  (cost=0.42..13516.62 rows=3 width=36) (actual time=0.083..4.672 rows=1551 loops=1)
                                            Buffers: shared hit=1007
                                            ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h  (cost=0.42..13516.53 rows=1 width=32) (actual time=0.080..4.270 rows=517 loops=1)
                                                  Index Cond: (utc_date = '2021-02-02'::date)
                                                  Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                                  Rows Removed by Filter: 16
                                                  Buffers: shared hit=1007
                                                  SubPlan 5
                                                    ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=518)
                                                          Index Cond: (geom && h.geom)
                                                          Filter: st_intersects(geom, h.geom)
                                                          Buffers: shared hit=519
                                            ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.000 rows=3 loops=517)
                          ->  Index Scan using mesh_block_geom_idx on mesh_block m  (cost=0.28..70.88 rows=1 width=765) (actual time=8.423..45.935 rows=379 loops=3)
                                Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                                Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))))
                                Rows Removed by Filter: 7974
                                Buffers: shared hit=12053
        ->  Hash  (cost=163.17..163.17 rows=200 width=52) (actual time=12274.551..12274.555 rows=22 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 10kB
              Buffers: shared hit=4192560, temp read=21735 written=21738
              ->  Merge Left Join  (cost=139.92..163.17 rows=200 width=52) (actual time=11518.132..12274.541 rows=22 loops=1)
                    Merge Cond: (e.radius_m = n_1.radius_m)
                    Join Filter: (NOT (n_1.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
                    Rows Removed by Join Filter: 172
                    Buffers: shared hit=4192560, temp read=21735 written=21738
                    ->  Sort  (cost=57.21..57.71 rows=200 width=44) (actual time=9947.422..9947.427 rows=22 loops=1)
                          Sort Key: e.radius_m
                          Sort Method: quicksort  Memory: 25kB
                          Buffers: shared hit=4192560, temp written=11843
                          ->  Subquery Scan on e  (cost=45.57..49.57 rows=200 width=44) (actual time=9947.403..9947.410 rows=22 loops=1)
                                Buffers: shared hit=4192560, temp written=11843
                                ->  HashAggregate  (cost=45.57..47.57 rows=200 width=44) (actual time=9947.402..9947.407 rows=22 loops=1)
                                      Group Key: n.radius_m, n.poa_code_2021
                                      Batches: 1  Memory Usage: 40kB
                                      Buffers: shared hit=4192560, temp written=11843
                                      ->  HashAggregate  (cost=34.98..38.83 rows=385 width=52) (actual time=9944.160..9945.740 rows=10773 loops=1)
                                            Group Key: n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
                                            Batches: 1  Memory Usage: 1425kB
                                            Buffers: shared hit=4192560, temp written=11843
                                            ->  CTE Scan on nearby n  (cost=0.00..23.32 rows=1166 width=52) (actual time=0.257..9078.125 rows=1347552 loops=1)
                                                  Buffers: shared hit=4192560, temp written=11843
                    ->  Materialize  (cost=82.71..99.18 rows=385 width=44) (actual time=1570.700..2327.055 rows=184 loops=1)
                          Buffers: temp read=21735 written=9895
                          ->  GroupAggregate  (cost=82.71..98.22 rows=385 width=44) (actual time=1570.695..2327.009 rows=22 loops=1)
                                Group Key: n_1.radius_m, n_1.poa_code_2021
                                Buffers: temp read=21735 written=9895
                                ->  Sort  (cost=82.71..85.63 rows=1166 width=68) (actual time=1570.333..2089.710 rows=1347552 loops=1)
                                      Sort Key: n_1.radius_m, n_1.poa_code_2021, n_1.hotspot_id
                                      Sort Method: external merge  Disk: 79128kB
                                      Buffers: temp read=21735 written=9895
                                      ->  CTE Scan on nearby n_1  (cost=0.00..23.32 rows=1166 width=68) (actual time=0.029..206.711 rows=1347552 loops=1)
                                            Buffers: temp read=11844 written=1
Planning:
  Buffers: shared hit=295
Planning Time: 2.373 ms
Execution Time: 12650.206 ms
```

Reading: the `mesh_block_pkey` Index Scan is inside `CTE nearby`, executed once per match (loops=1347552), and the Merge Left Join finishes at 12274.541 ms.

### 2021-02-02, new (run 1)

```
Sort  (cost=35860.58..35861.08 rows=200 width=60) (actual time=4302.158..4302.173 rows=28 loops=1)
  Sort Key: (COALESCE(m_1.poa_code_2021, m.poa_code_2021)) NULLS FIRST, (COALESCE(n.radius_m, r.radius_m))
  Sort Method: quicksort  Memory: 26kB
  Buffers: shared hit=198713, temp read=12996 written=12996
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=0.003..0.013 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=0.000..0.001 rows=1 loops=1)
  CTE passing_set
    ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h_1  (cost=0.42..13516.53 rows=1 width=73) (actual time=0.087..12.726 rows=517 loops=1)
          Index Cond: (utc_date = '2021-02-02'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 16
          Buffers: shared hit=1007
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s  (cost=0.14..20.65 rows=1 width=0) (actual time=0.009..0.009 rows=0 loops=518)
                  Index Cond: (geom && h_1.geom)
                  Filter: st_intersects(geom, h_1.geom)
                  Buffers: shared hit=519
  CTE nearby
    ->  Nested Loop  (cost=4.71..1927.40 rows=1166 width=58) (actual time=0.292..1888.318 rows=1347552 loops=1)
          Buffers: shared hit=149904
          ->  Nested Loop  (cost=0.00..0.11 rows=3 width=68) (actual time=0.094..15.021 rows=1551 loops=1)
                Buffers: shared hit=1007
                ->  CTE Scan on passing_set p  (cost=0.00..0.02 rows=1 width=64) (actual time=0.089..13.250 rows=517 loops=1)
                      Buffers: shared hit=1007
                ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.002 rows=3 loops=517)
          ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.192..1.111 rows=869 loops=1551)
                Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r_1.radius_m)::double precision))
                Rows Removed by Filter: 350
                Heap Blocks: exact=126722
                Buffers: shared hit=148897
                ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.177..0.177 rows=1219 loops=1551)
                      Index Cond: (geom && st_expand(p.geom, (r_1.radius_m)::double precision))
                      Buffers: shared hit=22175
  ->  Hash Full Join  (cost=19479.07..20408.98 rows=200 width=60) (actual time=4143.616..4301.982 rows=28 loops=1)
        Hash Cond: (r.radius_m = n.radius_m)
        Join Filter: (NOT (m.poa_code_2021 IS DISTINCT FROM m_1.poa_code_2021))
        Rows Removed by Join Filter: 217
        Buffers: shared hit=198710, temp read=12996 written=12996
        ->  GroupAggregate  (cost=13613.64..14540.55 rows=10 width=17) (actual time=129.072..287.361 rows=27 loops=1)
              Group Key: r.radius_m, m.poa_code_2021
              Filter: (sum(((m.dwellings)::double precision * CASE WHEN st_covers((st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), m.geom) THEN '1'::double precision ELSE (st_area(st_intersection(m.geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), '-1'::double precision)) / st_area(m.geom)) END) ORDER BY m.mb_code_2021) > '0'::double precision)
              Buffers: shared hit=13159
              ->  Incremental Sort  (cost=13613.64..13807.50 rows=29 width=801) (actual time=125.991..258.593 rows=1137 loops=1)
                    Sort Key: r.radius_m, m.poa_code_2021, m.mb_code_2021
                    Presorted Key: r.radius_m
                    Full-sort Groups: 3  Sort Method: quicksort  Average Memory: 610kB  Peak Memory: 610kB
                    Pre-sorted Groups: 2  Sort Method: quicksort  Average Memory: 1552kB  Peak Memory: 1929kB
                    Buffers: shared hit=13060
                    ->  Nested Loop  (cost=13516.92..13806.61 rows=29 width=801) (actual time=54.080..253.827 rows=1137 loops=1)
                          Buffers: shared hit=13060
                          ->  GroupAggregate  (cost=13516.64..13593.94 rows=3 width=36) (actual time=50.761..136.888 rows=3 loops=1)
                                Group Key: r.radius_m
                                Buffers: shared hit=1007
                                ->  Sort  (cost=13516.64..13516.65 rows=3 width=36) (actual time=4.122..4.365 rows=1551 loops=1)
                                      Sort Key: r.radius_m
                                      Sort Method: quicksort  Memory: 133kB
                                      Buffers: shared hit=1007
                                      ->  Nested Loop  (cost=0.42..13516.62 rows=3 width=36) (actual time=0.080..3.924 rows=1551 loops=1)
                                            Buffers: shared hit=1007
                                            ->  Index Scan using hotspot_sensor_utc_date_idx on hotspot h  (cost=0.42..13516.53 rows=1 width=32) (actual time=0.077..3.563 rows=517 loops=1)
                                                  Index Cond: (utc_date = '2021-02-02'::date)
                                                  Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                                  Rows Removed by Filter: 16
                                                  Buffers: shared hit=1007
                                                  SubPlan 5
                                                    ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.004..0.004 rows=0 loops=518)
                                                          Index Cond: (geom && h.geom)
                                                          Filter: st_intersects(geom, h.geom)
                                                          Buffers: shared hit=519
                                            ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.000 rows=3 loops=517)
                          ->  Index Scan using mesh_block_geom_idx on mesh_block m  (cost=0.28..70.88 rows=1 width=765) (actual time=6.686..38.902 rows=379 loops=3)
                                Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                                Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))))
                                Rows Removed by Filter: 7974
                                Buffers: shared hit=12053
        ->  Hash  (cost=5862.93..5862.93 rows=200 width=25) (actual time=4014.505..4014.511 rows=22 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 10kB
              Buffers: shared hit=185551, temp read=12996 written=12996
              ->  Merge Left Join  (cost=5812.71..5862.93 rows=200 width=25) (actual time=4001.591..4014.499 rows=22 loops=1)
                    Merge Cond: (n.radius_m = n_1.radius_m)
                    Join Filter: (NOT (m_2.poa_code_2021 IS DISTINCT FROM m_1.poa_code_2021))
                    Rows Removed by Join Filter: 172
                    Buffers: shared hit=185551, temp read=12996 written=12996
                    ->  GroupAggregate  (cost=1392.12..1396.12 rows=200 width=17) (actual time=3428.294..3429.846 rows=22 loops=1)
                          Group Key: n.radius_m, m_1.poa_code_2021
                          Buffers: shared hit=182223, temp written=12995
                          ->  Sort  (cost=1392.12..1392.62 rows=200 width=9) (actual time=3428.233..3428.791 rows=10773 loops=1)
                                Sort Key: n.radius_m, m_1.poa_code_2021
                                Sort Method: quicksort  Memory: 721kB
                                Buffers: shared hit=182223, temp written=12995
                                ->  Nested Loop Left Join  (cost=35.27..1384.48 rows=200 width=9) (actual time=3381.731..3425.451 rows=10773 loops=1)
                                      Buffers: shared hit=182223, temp written=12995
                                      ->  HashAggregate  (cost=34.98..36.98 rows=200 width=52) (actual time=3381.682..3384.369 rows=10773 loops=1)
                                            Group Key: n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
                                            Batches: 1  Memory Usage: 1441kB
                                            Buffers: shared hit=149904, temp written=12995
                                            ->  CTE Scan on nearby n  (cost=0.00..23.32 rows=1166 width=52) (actual time=0.305..2741.833 rows=1347552 loops=1)
                                                  Buffers: shared hit=149904, temp written=12995
                                      ->  Index Scan using mesh_block_pkey on mesh_block m_1  (cost=0.29..6.73 rows=1 width=17) (actual time=0.003..0.003 rows=1 loops=10773)
                                            Index Cond: (mb_code_2021 = n.mb_code_2021)
                                            Buffers: shared hit=32319
                    ->  Materialize  (cost=4420.58..4446.82 rows=1166 width=17) (actual time=573.292..584.614 rows=184 loops=1)
                          Buffers: shared hit=3328, temp read=12996 written=1
                          ->  GroupAggregate  (cost=4420.58..4443.90 rows=1166 width=17) (actual time=573.284..584.585 rows=22 loops=1)
                                Group Key: n_1.radius_m, m_2.poa_code_2021
                                Buffers: shared hit=3328, temp read=12996 written=1
                                ->  Sort  (cost=4420.58..4423.50 rows=1166 width=41) (actual time=573.249..577.864 rows=46818 loops=1)
                                      Sort Key: n_1.radius_m, m_2.poa_code_2021, n_1.hotspot_id
                                      Sort Method: quicksort  Memory: 4828kB
                                      Buffers: shared hit=3328, temp read=12996 written=1
                                      ->  Hash Left Join  (cost=4334.81..4361.19 rows=1166 width=41) (actual time=487.475..504.956 rows=46818 loops=1)
                                            Hash Cond: (n_1.mb_code_2021 = m_2.mb_code_2021)
                                            Buffers: shared hit=3328, temp read=12996 written=1
                                            ->  HashAggregate  (cost=32.06..43.72 rows=1166 width=68) (actual time=467.925..477.243 rows=46818 loops=1)
                                                  Group Key: n_1.radius_m, n_1.mb_code_2021, n_1.hotspot_id
                                                  Batches: 1  Memory Usage: 9745kB
                                                  Buffers: temp read=12996 written=1
                                                  ->  CTE Scan on nearby n_1  (cost=0.00..23.32 rows=1166 width=68) (actual time=0.033..122.146 rows=1347552 loops=1)
                                                        Buffers: temp read=12996 written=1
                                            ->  Hash  (cost=3761.22..3761.22 rows=43322 width=17) (actual time=19.366..19.367 rows=43322 loops=1)
                                                  Buckets: 65536  Batches: 1  Memory Usage: 2586kB
                                                  Buffers: shared hit=3328
                                                  ->  Seq Scan on mesh_block m_2  (cost=0.00..3761.22 rows=43322 width=17) (actual time=0.022..10.845 rows=43322 loops=1)
                                                        Buffers: shared hit=3328
Planning:
  Buffers: shared hit=295
Planning Time: 6.107 ms
Execution Time: 4570.150 ms
```

Reading: `CTE nearby` reads no `mesh_block`. `exposed` probes `mesh_block_pkey` 10,773 times (loops=10773) after the HashAggregate, `hit` hash joins a Seq Scan of `mesh_block` against 46,818 distinct rows, and the Merge Left Join finishes at 4014.499 ms.

### 2026-11-17, production (run 3)

```
Sort  (cost=233600.51..233601.01 rows=200 width=60) (actual time=7014.900..7014.922 rows=112 loops=1)
  Sort Key: (COALESCE(e.poa_code_2021, s.poa_code_2021)) NULLS FIRST, (COALESCE(e.radius_m, s.radius_m))
  Sort Method: quicksort  Memory: 31kB
  Buffers: shared hit=462655, temp read=79611 written=79630
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=97.582..97.587 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=97.560..97.561 rows=1 loops=1)
  CTE passing_set
    ->  Bitmap Heap Scan on hotspot h_1  (cost=4689.12..106218.99 rows=8 width=73) (actual time=0.727..33.370 rows=4294 loops=1)
          Recheck Cond: (utc_date = '2026-11-17'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 197
          Heap Blocks: exact=128
          Buffers: shared hit=5018
          ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4689.12 rows=4512 width=0) (actual time=0.633..0.633 rows=4491 loops=1)
                Index Cond: (utc_date = '2026-11-17'::date)
                Buffers: shared hit=470
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=4357)
                  Index Cond: (geom && h_1.geom)
                  Filter: st_intersects(geom, h_1.geom)
                  Buffers: shared hit=4420
  CTE nearby
    ->  Nested Loop Left Join  (cost=5.00..18622.57 rows=9327 width=51) (actual time=6.982..922.905 rows=119212 loops=1)
          Buffers: shared hit=409482
          ->  Nested Loop  (cost=4.71..15418.91 rows=9327 width=58) (actual time=6.937..397.489 rows=119212 loops=1)
                Buffers: shared hit=51879
                ->  Nested Loop  (cost=0.00..0.62 rows=24 width=68) (actual time=0.740..38.969 rows=12882 loops=1)
                      Buffers: shared hit=5018
                      ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.002 rows=3 loops=1)
                      ->  CTE Scan on passing_set p  (cost=0.00..0.16 rows=8 width=64) (actual time=0.245..12.343 rows=4294 loops=3)
                            Buffers: shared hit=5018
                ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.016..0.026 rows=9 loops=12882)
                      Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r_1.radius_m)::double precision))
                      Rows Removed by Filter: 2
                      Heap Blocks: exact=10468
                      Buffers: shared hit=46861
                      ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.014..0.014 rows=12 loops=12882)
                            Index Cond: (geom && st_expand(p.geom, (r_1.radius_m)::double precision))
                            Buffers: shared hit=36393
          ->  Index Scan using mesh_block_pkey on mesh_block m_1  (cost=0.29..0.34 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=119212)
                Index Cond: (mb_code_2021 = b.mb_code_2021)
                Buffers: shared hit=357603
  ->  Hash Full Join  (cost=108627.97..108751.27 rows=200 width=60) (actual time=6990.299..7014.749 rows=112 loops=1)
        Hash Cond: (e.radius_m = s.radius_m)
        Join Filter: (NOT (s.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
        Rows Removed by Join Filter: 3991
        Buffers: shared hit=462652, temp read=79611 written=79630
        ->  Merge Left Join  (cost=1118.64..1238.56 rows=200 width=52) (actual time=1162.549..1186.667 rows=81 loops=1)
              Merge Cond: (e.radius_m = n_1.radius_m)
              Join Filter: (NOT (n_1.poa_code_2021 IS DISTINCT FROM e.poa_code_2021))
              Rows Removed by Join Filter: 3380
              Buffers: shared hit=409482
              ->  Sort  (cost=317.11..317.61 rows=200 width=44) (actual time=1070.685..1070.695 rows=81 loops=1)
                    Sort Key: e.radius_m
                    Sort Method: quicksort  Memory: 28kB
                    Buffers: shared hit=409482
                    ->  Subquery Scan on e  (cost=305.47..309.47 rows=200 width=44) (actual time=1070.646..1070.666 rows=81 loops=1)
                          Buffers: shared hit=409482
                          ->  HashAggregate  (cost=305.47..307.47 rows=200 width=44) (actual time=1070.642..1070.654 rows=81 loops=1)
                                Group Key: n.radius_m, n.poa_code_2021
                                Batches: 1  Memory Usage: 40kB
                                Buffers: shared hit=409482
                                ->  HashAggregate  (cost=279.81..289.14 rows=933 width=52) (actual time=1038.076..1056.028 rows=85344 loops=1)
                                      Group Key: n.radius_m, n.osm_type, n.osm_id, n.poa_code_2021
                                      Batches: 1  Memory Usage: 9233kB
                                      Buffers: shared hit=409482
                                      ->  CTE Scan on nearby n  (cost=0.00..186.54 rows=9327 width=52) (actual time=6.985..967.957 rows=119212 loops=1)
                                            Buffers: shared hit=409482
              ->  Materialize  (cost=801.52..906.46 rows=933 width=44) (actual time=91.782..115.534 rows=3408 loops=1)
                    ->  GroupAggregate  (cost=801.52..904.12 rows=933 width=44) (actual time=91.775..115.345 rows=81 loops=1)
                          Group Key: n_1.radius_m, n_1.poa_code_2021
                          ->  Sort  (cost=801.52..824.84 rows=9327 width=68) (actual time=91.576..97.107 rows=119212 loops=1)
                                Sort Key: n_1.radius_m, n_1.poa_code_2021, n_1.hotspot_id
                                Sort Method: quicksort  Memory: 11455kB
                                ->  CTE Scan on nearby n_1  (cost=0.00..186.54 rows=9327 width=68) (actual time=0.005..12.580 rows=119212 loops=1)
        ->  Hash  (cost=107509.21..107509.21 rows=10 width=17) (actual time=5827.712..5827.718 rows=111 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 15kB
              Buffers: shared hit=53170, temp read=79611 written=79630
              ->  Subquery Scan on s  (cost=106405.34..107509.21 rows=10 width=17) (actual time=2471.763..5827.382 rows=111 loops=1)
                    Buffers: shared hit=53170, temp read=79611 written=79630
                    ->  GroupAggregate  (cost=106405.34..107509.11 rows=10 width=17) (actual time=2471.758..5827.273 rows=111 loops=1)
                          Group Key: r.radius_m, m.poa_code_2021
                          Filter: (sum(((m.dwellings)::double precision * CASE WHEN st_covers((st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), m.geom) THEN '1'::double precision ELSE (st_area(st_intersection(m.geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), '-1'::double precision)) / st_area(m.geom)) END) ORDER BY m.mb_code_2021) > '0'::double precision)
                          Buffers: shared hit=53170, temp read=79611 written=79630
                          ->  Incremental Sort  (cost=106405.34..106776.06 rows=29 width=801) (actual time=2462.369..5105.249 rows=7593 loops=1)
                                Sort Key: r.radius_m, m.poa_code_2021, m.mb_code_2021
                                Presorted Key: r.radius_m
                                Full-sort Groups: 3  Sort Method: quicksort  Average Memory: 17308kB  Peak Memory: 17308kB
                                Pre-sorted Groups: 2  Sort Method: external merge  Average Disk: 318444kB  Peak Disk: 419328kB
                                Buffers: shared hit=50951, temp read=79611 written=79630
                                ->  Nested Loop  (cost=106220.19..106775.16 rows=29 width=801) (actual time=888.515..3860.115 rows=7593 loops=1)
                                      Buffers: shared hit=50951
                                      ->  GroupAggregate  (cost=106219.92..106562.50 rows=3 width=36) (actual time=690.882..2141.526 rows=3 loops=1)
                                            Group Key: r.radius_m
                                            Buffers: shared hit=5018
                                            ->  Sort  (cost=106219.92..106219.98 rows=24 width=36) (actual time=129.464..132.280 rows=12882 loops=1)
                                                  Sort Key: r.radius_m
                                                  Sort Method: quicksort  Memory: 1089kB
                                                  Buffers: shared hit=5018
                                                  ->  Nested Loop  (cost=4689.12..106219.37 rows=24 width=36) (actual time=98.217..127.298 rows=12882 loops=1)
                                                        Buffers: shared hit=5018
                                                        ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=97.585..97.592 rows=3 loops=1)
                                                        ->  Materialize  (cost=4689.12..106219.03 rows=8 width=32) (actual time=0.209..9.456 rows=4294 loops=3)
                                                              Buffers: shared hit=5018
                                                              ->  Bitmap Heap Scan on hotspot h  (cost=4689.12..106218.99 rows=8 width=32) (actual time=0.622..26.839 rows=4294 loops=1)
                                                                    Recheck Cond: (utc_date = '2026-11-17'::date)
                                                                    Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                                                    Rows Removed by Filter: 197
                                                                    Heap Blocks: exact=128
                                                                    Buffers: shared hit=5018
                                                                    ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4689.12 rows=4512 width=0) (actual time=0.549..0.549 rows=4491 loops=1)
                                                                          Index Cond: (utc_date = '2026-11-17'::date)
                                                                          Buffers: shared hit=470
                                                                    SubPlan 5
                                                                      ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_2  (cost=0.14..20.65 rows=1 width=0) (actual time=0.004..0.004 rows=0 loops=4357)
                                                                            Index Cond: (geom && h.geom)
                                                                            Filter: st_intersects(geom, h.geom)
                                                                            Buffers: shared hit=4420
                                      ->  Index Scan using mesh_block_geom_idx on mesh_block m  (cost=0.28..70.88 rows=1 width=765) (actual time=97.020..571.960 rows=2531 loops=3)
                                            Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                                            Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))))
                                            Rows Removed by Filter: 34090
                                            Buffers: shared hit=45933
Planning:
  Buffers: shared hit=295
Planning Time: 2.284 ms
JIT:
  Functions: 101
  Options: Inlining false, Optimization false, Expressions true, Deforming true
  Timing: Generation 5.214 ms (Deform 2.297 ms), Inlining 0.000 ms, Optimization 3.195 ms, Emission 94.808 ms, Total 103.217 ms
Execution Time: 7069.866 ms
```

Reading: the `mesh_block_pkey` Index Scan is inside `CTE nearby`, executed once per match (loops=119212), and the Merge Left Join finishes at 1186.667 ms.

### 2026-11-17, new (run 1)

```
Sort  (cost=240151.96..240154.29 rows=933 width=60) (actual time=6409.088..6409.109 rows=112 loops=1)
  Sort Key: (COALESCE(m.poa_code_2021, s.poa_code_2021)) NULLS FIRST, (COALESCE(n.radius_m, s.radius_m))
  Sort Method: quicksort  Memory: 31kB
  Buffers: shared hit=364379, temp read=79611 written=79630
  CTE radius
    ->  ProjectSet  (cost=0.00..0.03 rows=3 width=4) (actual time=64.488..64.492 rows=3 loops=1)
          ->  Result  (cost=0.00..0.01 rows=1 width=0) (actual time=64.462..64.462 rows=1 loops=1)
  CTE passing_set
    ->  Bitmap Heap Scan on hotspot h_1  (cost=4689.12..106218.99 rows=8 width=73) (actual time=0.825..33.418 rows=4294 loops=1)
          Recheck Cond: (utc_date = '2026-11-17'::date)
          Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 2)))
          Rows Removed by Filter: 197
          Heap Blocks: exact=128
          Buffers: shared hit=5018
          ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4689.12 rows=4512 width=0) (actual time=0.735..0.736 rows=4491 loops=1)
                Index Cond: (utc_date = '2026-11-17'::date)
                Buffers: shared hit=470
          SubPlan 2
            ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_1  (cost=0.14..20.65 rows=1 width=0) (actual time=0.005..0.005 rows=0 loops=4357)
                  Index Cond: (geom && h_1.geom)
                  Filter: st_intersects(geom, h_1.geom)
                  Buffers: shared hit=4420
  CTE nearby
    ->  Nested Loop  (cost=4.71..15418.91 rows=9327 width=58) (actual time=7.429..379.102 rows=119212 loops=1)
          Buffers: shared hit=51879
          ->  Nested Loop  (cost=0.00..0.62 rows=24 width=68) (actual time=0.836..39.514 rows=12882 loops=1)
                Buffers: shared hit=5018
                ->  CTE Scan on radius r_1  (cost=0.00..0.06 rows=3 width=4) (actual time=0.000..0.003 rows=3 loops=1)
                ->  CTE Scan on passing_set p  (cost=0.00..0.16 rows=8 width=64) (actual time=0.277..12.452 rows=4294 loops=3)
                      Buffers: shared hit=5018
          ->  Bitmap Heap Scan on building_v1 b  (cost=4.71..642.04 rows=39 width=200) (actual time=0.017..0.025 rows=9 loops=12882)
                Filter: ((version_id = 1) AND st_dwithin(geom, p.geom, (r_1.radius_m)::double precision))
                Rows Removed by Filter: 2
                Heap Blocks: exact=10468
                Buffers: shared hit=46861
                ->  Bitmap Index Scan on building_v1_geom_idx  (cost=0.00..4.70 rows=39 width=0) (actual time=0.016..0.016 rows=12 loops=12882)
                      Index Cond: (geom && st_expand(p.geom, (r_1.radius_m)::double precision))
                      Buffers: shared hit=36393
  ->  Hash Full Join  (cost=117473.97..118468.01 rows=933 width=60) (actual time=6392.115..6408.938 rows=112 loops=1)
        Hash Cond: (n.radius_m = s.radius_m)
        Join Filter: (NOT (s.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
        Rows Removed by Join Filter: 3991
        Buffers: shared hit=364376, temp read=79611 written=79630
        ->  Merge Left Join  (cost=9964.64..10942.92 rows=933 width=25) (actual time=990.658..1007.170 rows=81 loops=1)
              Merge Cond: (n.radius_m = n_1.radius_m)
              Join Filter: (NOT (m_1.poa_code_2021 IS DISTINCT FROM m.poa_code_2021))
              Rows Removed by Join Filter: 3380
              Buffers: shared hit=311206
              ->  GroupAggregate  (cost=4579.39..4598.05 rows=933 width=17) (actual time=929.149..943.925 rows=81 loops=1)
                    Group Key: n.radius_m, m.poa_code_2021
                    Buffers: shared hit=307878
                    ->  Sort  (cost=4579.39..4581.72 rows=933 width=9) (actual time=928.998..935.434 rows=85344 loops=1)
                          Sort Key: n.radius_m, m.poa_code_2021
                          Sort Method: quicksort  Memory: 5739kB
                          Buffers: shared hit=307878
                          ->  Nested Loop Left Join  (cost=280.10..4533.37 rows=933 width=9) (actual time=468.217..878.720 rows=85344 loops=1)
                                Buffers: shared hit=307878
                                ->  HashAggregate  (cost=279.81..289.14 rows=933 width=52) (actual time=468.184..503.840 rows=85344 loops=1)
                                      Group Key: n.radius_m, n.osm_type, n.osm_id, n.mb_code_2021
                                      Batches: 1  Memory Usage: 9233kB
                                      Buffers: shared hit=51879
                                      ->  CTE Scan on nearby n  (cost=0.00..186.54 rows=9327 width=52) (actual time=7.431..418.059 rows=119212 loops=1)
                                            Buffers: shared hit=51879
                                ->  Index Scan using mesh_block_pkey on mesh_block m  (cost=0.29..4.54 rows=1 width=17) (actual time=0.004..0.004 rows=1 loops=85344)
                                      Index Cond: (mb_code_2021 = n.mb_code_2021)
                                      Buffers: shared hit=255999
              ->  Materialize  (cost=5385.25..5595.10 rows=9327 width=17) (actual time=61.493..62.795 rows=3408 loops=1)
                    Buffers: shared hit=3328
                    ->  GroupAggregate  (cost=5385.25..5571.79 rows=9327 width=17) (actual time=61.489..62.630 rows=81 loops=1)
                          Group Key: n_1.radius_m, m_1.poa_code_2021
                          Buffers: shared hit=3328
                          ->  Sort  (cost=5385.25..5408.56 rows=9327 width=41) (actual time=61.449..61.797 rows=5613 loops=1)
                                Sort Key: n_1.radius_m, m_1.poa_code_2021, n_1.hotspot_id
                                Sort Method: quicksort  Memory: 587kB
                                Buffers: shared hit=3328
                                ->  Hash Left Join  (cost=4559.24..4770.26 rows=9327 width=41) (actual time=54.980..57.338 rows=5613 loops=1)
                                      Hash Cond: (n_1.mb_code_2021 = m_1.mb_code_2021)
                                      Buffers: shared hit=3328
                                      ->  HashAggregate  (cost=256.49..349.76 rows=9327 width=68) (actual time=39.231..40.214 rows=5613 loops=1)
                                            Group Key: n_1.radius_m, n_1.mb_code_2021, n_1.hotspot_id
                                            Batches: 1  Memory Usage: 1425kB
                                            ->  CTE Scan on nearby n_1  (cost=0.00..186.54 rows=9327 width=68) (actual time=0.001..7.656 rows=119212 loops=1)
                                      ->  Hash  (cost=3761.22..3761.22 rows=43322 width=17) (actual time=15.663..15.664 rows=43322 loops=1)
                                            Buckets: 65536  Batches: 1  Memory Usage: 2586kB
                                            Buffers: shared hit=3328
                                            ->  Seq Scan on mesh_block m_1  (cost=0.00..3761.22 rows=43322 width=17) (actual time=0.024..8.718 rows=43322 loops=1)
                                                  Buffers: shared hit=3328
        ->  Hash  (cost=107509.21..107509.21 rows=10 width=17) (actual time=5401.430..5401.435 rows=111 loops=1)
              Buckets: 1024  Batches: 1  Memory Usage: 15kB
              Buffers: shared hit=53170, temp read=79611 written=79630
              ->  Subquery Scan on s  (cost=106405.34..107509.21 rows=10 width=17) (actual time=1777.379..5401.141 rows=111 loops=1)
                    Buffers: shared hit=53170, temp read=79611 written=79630
                    ->  GroupAggregate  (cost=106405.34..107509.11 rows=10 width=17) (actual time=1777.375..5401.015 rows=111 loops=1)
                          Group Key: r.radius_m, m_2.poa_code_2021
                          Filter: (sum(((m_2.dwellings)::double precision * CASE WHEN st_covers((st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), m_2.geom) THEN '1'::double precision ELSE (st_area(st_intersection(m_2.geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision)), '-1'::double precision)) / st_area(m_2.geom)) END) ORDER BY m_2.mb_code_2021) > '0'::double precision)
                          Buffers: shared hit=53170, temp read=79611 written=79630
                          ->  Incremental Sort  (cost=106405.34..106776.06 rows=29 width=801) (actual time=1769.487..4708.450 rows=7593 loops=1)
                                Sort Key: r.radius_m, m_2.poa_code_2021, m_2.mb_code_2021
                                Presorted Key: r.radius_m
                                Full-sort Groups: 3  Sort Method: quicksort  Average Memory: 17308kB  Peak Memory: 17308kB
                                Pre-sorted Groups: 2  Sort Method: external merge  Average Disk: 318444kB  Peak Disk: 419328kB
                                Buffers: shared hit=50951, temp read=79611 written=79630
                                ->  Nested Loop  (cost=106220.19..106775.16 rows=29 width=801) (actual time=729.671..2877.402 rows=7593 loops=1)
                                      Buffers: shared hit=50951
                                      ->  GroupAggregate  (cost=106219.92..106562.50 rows=3 width=36) (actual time=631.106..1666.777 rows=3 loops=1)
                                            Group Key: r.radius_m
                                            Buffers: shared hit=5018
                                            ->  Sort  (cost=106219.92..106219.98 rows=24 width=36) (actual time=94.219..96.330 rows=12882 loops=1)
                                                  Sort Key: r.radius_m
                                                  Sort Method: quicksort  Memory: 1089kB
                                                  Buffers: shared hit=5018
                                                  ->  Nested Loop  (cost=4689.12..106219.37 rows=24 width=36) (actual time=65.284..92.202 rows=12882 loops=1)
                                                        Buffers: shared hit=5018
                                                        ->  CTE Scan on radius r  (cost=0.00..0.06 rows=3 width=4) (actual time=64.492..64.498 rows=3 loops=1)
                                                        ->  Materialize  (cost=4689.12..106219.03 rows=8 width=32) (actual time=0.257..8.828 rows=4294 loops=3)
                                                              Buffers: shared hit=5018
                                                              ->  Bitmap Heap Scan on hotspot h  (cost=4689.12..106218.99 rows=8 width=32) (actual time=0.765..25.045 rows=4294 loops=1)
                                                                    Recheck Cond: (utc_date = '2026-11-17'::date)
                                                                    Filter: (((type IS NULL) OR (type <> ALL ('{1,3}'::smallint[]))) AND (((upper(instrument) = 'VIIRS'::text) AND (lower(btrim(confidence)) = ANY ('{n,h}'::text[]))) OR ((upper(instrument) = 'MODIS'::text) AND (confidence_pct >= '30'::double precision))) AND (NOT EXISTS(SubPlan 5)))
                                                                    Rows Removed by Filter: 197
                                                                    Heap Blocks: exact=128
                                                                    Buffers: shared hit=5018
                                                                    ->  Bitmap Index Scan on hotspot_sensor_utc_date_idx  (cost=0.00..4689.12 rows=4512 width=0) (actual time=0.683..0.684 rows=4491 loops=1)
                                                                          Index Cond: (utc_date = '2026-11-17'::date)
                                                                          Buffers: shared hit=470
                                                                    SubPlan 5
                                                                      ->  Index Scan using static_heat_source_geom_gist on static_heat_source s_2  (cost=0.14..20.65 rows=1 width=0) (actual time=0.004..0.004 rows=0 loops=4357)
                                                                            Index Cond: (geom && h.geom)
                                                                            Filter: st_intersects(geom, h.geom)
                                                                            Buffers: shared hit=4420
                                      ->  Index Scan using mesh_block_geom_idx on mesh_block m_2  (cost=0.28..70.88 rows=1 width=765) (actual time=57.416..402.806 rows=2531 loops=3)
                                            Index Cond: ((geom && (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))) AND (geom IS NOT NULL))
                                            Filter: ((dwellings > 0) AND (st_area(geom) > '0'::double precision) AND st_intersects(geom, (st_unaryunion(st_collect(st_buffer(h.geom, (r.radius_m)::double precision, ''::text)), '-1'::double precision))))
                                            Rows Removed by Filter: 34090
                                            Buffers: shared hit=45933
Planning:
  Buffers: shared hit=295
Planning Time: 2.157 ms
JIT:
  Functions: 108
  Options: Inlining false, Optimization false, Expressions true, Deforming true
  Timing: Generation 5.333 ms (Deform 2.387 ms), Inlining 0.000 ms, Optimization 2.493 ms, Emission 62.431 ms, Total 70.257 ms
Execution Time: 6457.880 ms
```

Reading: `CTE nearby` reads no `mesh_block`. `exposed` probes `mesh_block_pkey` 85,344 times (loops=85344) after the HashAggregate, `hit` hash joins a Seq Scan of `mesh_block` against 5,613 distinct rows, and the Merge Left Join finishes at 1007.170 ms.

## Limits

- One machine (luminosity, a single CPU PostgreSQL), building version 1 and the default profile. Other profiles and later building versions were not run.
- The timings are warm and there is one set per date: one warm-up and three counted runs for each form, 16 runs within about 2.5 minutes. They are not repeated on other days.
- On dense dates the whole-statement time is dominated by `abs_exposed`, whose run-to-run spread is larger than the saving from this change. The changed-branch figures are the comparison that isolates the change. The new warm-up run on 2026-11-17 reports an Execution Time of 13590.8 ms while its top plan node finished at 5325.9 ms. The warm-up runs are not counted and the cause was not investigated.
- The 2026-11-23 prototype statements and outputs were not kept, so the dissolved-form figures rest on the board record of that day.
- The diff covers the dates loaded at diff time (2026-12-02). A date loaded later is not covered, although the argument for exactness does not depend on the data.
- The change reaches luminosity only through a later `deploy/ship.sh` run from main, which is not part of this story. Because the output is identical, a recompute adds no history version: history appends only when the content hash changes. Once the new file is deployed, the diff script exits with code 4, because the deployed sha256 is then the new value.
