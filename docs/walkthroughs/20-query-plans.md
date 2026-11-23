# 20 Exposure query plans

## What changed

- `docs/research/2026-11-23-exposure-query-plans.md` (new): the comparison of the production buildings-exposed count with a dissolved daily buffer, with the SQL as run, the equivalence diff, the timings and the full `EXPLAIN (ANALYZE, BUFFERS)` text of both forms.
- `docs/walkthroughs/20-query-plans.md` (new): this file.
- No code, SQL, test or migration changed. Luminosity was only read (read-only transactions, statement timeout 600 s).
- Headline figures:
  - Date 2021-02-02: 533 raw hotspots, 517 passing with the static heat-source mask (518 without it).
  - Median warm Execution Time: production counting part 9705.070 ms, dissolved A 1905.273 ms, dissolved B (ST_Subdivide 256) 922.023 ms. The full production SELECT, as a reference, 11613.008 ms.
  - Equivalence for variant B: 0 differing rows of 22 compared rows, 10773 buildings on each side, at quad_segs 32.
  - Winner: the dissolved form, variant B, 10.5 times faster than the production counting part.

## Why

- Design section 6 (Exposure definition, last bullet) sets the rule: two forms are compared with `EXPLAIN ANALYZE` on a real fire day and the faster one by median warm time is kept.
- The winner is dissolved variant B at 922.023 ms against 9705.070 ms for production, a margin of 8783.047 ms. Variant A is also faster, at 1905.273 ms (5.1 times).
- The production form is the st-38b3 form in `src/fire_exposure/sql/transforms/exposure_daily.sql` (MATERIALIZED `passing_set` and `nearby`, DISTINCT over the building GiST matches). It replaced the S16 EXISTS semi-join with `ST_DWithin` before this comparison. The story title still says EXISTS because the CLI cannot retitle a story.
- Only the buildings-exposed counting part is compared. The dissolved form cannot produce distinct hotspots near counted buildings, and the dwellings (ABS) step already uses a dissolved buffer in both forms. The full production SELECT is timed once for reference beside the st-38b3 figures (10.94 s for 2021-02-02 with 518 passing, 5.44 s for 2026-11-17).
- Equivalence: `ST_Buffer` is an inscribed polygon, so `ST_Intersects` against it can miss buildings in the sliver at the circle edge that `ST_DWithin` counts. quad_segs 8 gave 8 differing rows of 22 (the dissolved count lower in all 8), quad_segs 32 gave 0, and the ladder stopped there.
- Follow-up: story st-845d, "Switch the exposure building count to the dissolved-buffer form". It must also keep the `hotspots` column and the ABS dwelling figures, and make the count exact by design or check zero differences on every loaded date (the note's Limits section).

## How to check

The luminosity commands are read-only and need the `luminosity` ssh alias. The two statements and the diff query are in the research note (sections The two forms and Equivalence check). Save each as a local `.sql` file with the literals as in the note.

- Before any run, check that no Dagster run is active, that no exposure statement is active, and that the time is outside 02:10Z to 04:00Z.

```
echo "SELECT status, count(*) FROM runs WHERE status IN ('STARTED','STARTING','QUEUED','CANCELING') GROUP BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At'
echo "SELECT count(*) FROM pg_stat_activity WHERE datname = 'exposure' AND state = 'active' AND pid <> pg_backend_pid()" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

  Expect no rows from the first command and `0` from the second.

- Equivalence diff. Put the production counting statement and dissolved variant B (quad_segs 32) into the `prod` and `dis` CTEs of the diff query in `diff.sql`, then run it. Expect `differing_rows` 0, `compared_rows` 22, `prod_buildings` 10773 and `dis_buildings` 10773.

```
docker -H ssh://luminosity exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=600000' fire-exposure-postgis-1 psql -U postgres exposure -X -v ON_ERROR_STOP=1 < diff.sql
```

- Plans. Prefix each statement file with `EXPLAIN (ANALYZE, BUFFERS)` and run it the same way, three times each, for `production.sql`, `dissolved-a.sql` and `dissolved-b.sql`.

```
docker -H ssh://luminosity exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=600000' fire-exposure-postgis-1 psql -U postgres exposure -X -v ON_ERROR_STOP=1 < production-explain.sql
docker -H ssh://luminosity exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=600000' fire-exposure-postgis-1 psql -U postgres exposure -X -v ON_ERROR_STOP=1 < dissolved-a-explain.sql
docker -H ssh://luminosity exec -i -e 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=600000' fire-exposure-postgis-1 psql -U postgres exposure -X -v ON_ERROR_STOP=1 < dissolved-b-explain.sql
```

  Expect medians near 9705 ms, 1905 ms and 922 ms (to within a few percent on a quiet machine; the figures depend on the machine and cache state). The production plan should show 1,347,552 rows in `CTE nearby` and the dissolved B plan 20 probes of `building_v1_geom_idx`, plus a JIT section of about 600 ms.

- Repo gates, run locally (Colima running and `scripts/db-up` first): `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. `scripts/scan-identity` prints only its existing baseline lines under `stories/`.

## Likely questions

- Why does the dissolved form need a quad_segs choice? `ST_Buffer` approximates the circle with straight segments inside it, so a building in the edge sliver is missed by `ST_Intersects`. quad_segs 8 missed buildings in 8 of 22 rows; 32 matched on this date.
- Why are `hotspots` and dwellings not compared? The dissolved form cannot say which hotspots are near the counted buildings, and the dwellings step is already a dissolved buffer in both forms. Only `buildings_exposed` was compared in the diff.
- Why 2021-02-02? It is the date st-38b3 timed (518 passing there, 517 here after the mask), so the figures sit side by side, and it clears the 200 hotspot minimum.
- Why are the timings warm? Each form ran three times back to back and the plans show shared buffer hits with no reads. The median of the three is the figure compared.
- Why is variant B's time partly JIT? Its plans show about 560 to 600 ms of JIT compile, about 60 percent of its 922 ms. No other form's plans show JIT. It still wins by a wide margin.
- Would the result hold on a dense NRT date? Not measured. 2026-11-17 had 4357 passing hotspots at st-38b3. The production plan's cost follows the matches it enumerates (1,347,552 here for 517 hotspots), so a dense date needs its own run.
- What if the follow-up is needed? It is: st-845d switches the exposure transform to the dissolved form. Before it merges, the construction must be exact by design or show zero differences on every loaded date, and the `hotspots` column and dwelling figures must still be produced.
- Does the full daily SELECT get faster? Not by the 10.5 times figure. That figure is for the counting part. The `hotspots` column reads `nearby` too, so the 1,347,552-row enumeration stays in the full SELECT while hotspots is computed that way. The full SELECT gains only if hotspots is computed without `nearby`. Separately, about 5.9 s of `nearby`'s 8.0 s is the per-match `mesh_block` probe (2108 ms to 8012 ms in the plan), which is a join-order cost on its own.
