# bushfire-exposure

A daily pipeline that counts buildings in Western Australia exposed to active
fire, by postcode and distance band, and keeps the history of what was reported
each day and what the final figures became. The counts are published as a
static map and per-postcode files.

## What and why

Each day the pipeline reads NASA FIRMS satellite hotspots and counts the
OpenStreetMap buildings within 1, 5 and 10 km of them (the default bands, set
in config), per ABS Postal Area. It keeps two answers: what was reported on
the day, and what the figures became once final data arrived. The history is
append-only, so reported and final figures can be compared.

This is a portfolio repo for insurance and climate-risk exposure work. It shows
PostGIS schema design, spatial joins at scale, scheduling, and loads that can
be re-run without creating duplicates.

The counts are satellite hotspots near OpenStreetMap buildings. They are not
fire warnings. For current incidents and warnings see
[Emergency WA](https://www.emergency.wa.gov.au/).

The public site is at <https://dezbazxl8aqhc.cloudfront.net/>, with a status
page at <https://dezbazxl8aqhc.cloudfront.net/status.html>.

## Data sources and licences

| Source | Licence | Attribution | Use |
| --- | --- | --- | --- |
| NASA FIRMS hotspots (VIIRS NOAA-20, NOAA-21 and S-NPP history, and MODIS; NRT and SP) | NASA open data | `NASA FIRMS (LANCE/EOSDIS)` | Hotspot positions per day |
| OpenStreetMap buildings, from the Geofabrik Australia extract | ODbL | `© OpenStreetMap contributors` | Building footprints that are counted |
| ABS ASGS Edition 3 Mesh Blocks and Postal Areas 2021, Census 2021 Mesh Block counts, Mesh Block to Postal Area allocation | CC BY 4.0 | Attribute the Australian Bureau of Statistics | Postal Areas, dwelling counts and the building to Postal Area link |
| DEA Hotspots (Geoscience Australia) | CC BY 4.0 | `© Commonwealth of Australia (Geoscience Australia), Digital Earth Australia Hotspots` | Weekly cross-check of FIRMS only, not republished |

The code is MIT (see [LICENSE](LICENSE)). The published data is per-postcode
aggregates only, under ODbL, and building-level rows stay internal (see
[ADR 0004](docs/decisions/0004-publish-per-postcode-aggregates-only.md) and
[data/SOURCES.md](data/SOURCES.md), which records each dataset's URL, licence
and checksum). The FIRMS MAP_KEY is a personal key and is never committed.

## Architecture

```mermaid
flowchart LR
    subgraph sources["Sources"]
        FIRMS["NASA FIRMS"]
        ABS["ABS"]
        OSM["OpenStreetMap"]
    end
    subgraph dagster["Dagster"]
        direction LR
        trig["daily schedule, sensors, checks, alerts"]
        landing["landing: raw files and fetch log (meta)"]
        subgraph pg["PostGIS, database exposure"]
            core["core: hotspots"]
            ref["ref: buildings, mesh blocks, Postal Areas, static heat mask"]
            mart["mart: exposure_daily, exposure_history"]
        end
    end
    site["site: static MapLibre page, per-postcode CSV and GeoJSON on S3 behind CloudFront"]
    FIRMS --> landing
    ABS --> landing
    OSM --> landing
    landing --> core
    landing --> ref
    core --> mart
    ref --> mart
    mart --> site
    trig -.-> landing
```

- The unit of work is a plain Python CLI. Dagster is a thin layer over it that
  adds the schedule, sensors, checks and alerts
  ([ADR 0001](docs/decisions/0001-dagster-oss-over-airflow.md)).
- Transforms are plain SQL files run by the CLI, with no dbt
  ([ADR 0002](docs/decisions/0002-postgis-plain-sql-no-dbt.md)).
- One database, `exposure`, on a single host holds the schemas `meta`, `core`,
  `ref` and `mart`.
- A hotspot load replaces one sensor-day slice at a time in one transaction, so
  a re-run with the same raw bytes does not duplicate rows.
- The mart date is replaced in one transaction. `mart.exposure_history` is
  append-only and keeps every version of a date's figures, so the reported
  figure and the final figure are both kept.

## Exposure method and limits

A building is exposed at radius R on a UTC day if its footprint is within R
metres of at least one passing hotspot from that day. A hotspot passes when it
meets the filter profile in
[src/fire_exposure/profiles.toml](src/fire_exposure/profiles.toml) (VIIRS
nominal or high confidence, MODIS at 30 percent or more, SP types 1 and 3
dropped) and is not inside a cell of the static heat-source mask, which removes
fixed sources such as gas flares and refineries. Each building is counted once
per radius, however many hotspots are near it. Counts are per Postal Area. For
the same area the pipeline also reports the ABS dwellings exposed (each Mesh
Block's dwellings weighted by the share of its area inside the buffer) and the
ratio of OSM buildings to ABS dwellings. The SQL is
[src/fire_exposure/sql/transforms/exposure_daily.sql](src/fire_exposure/sql/transforms/exposure_daily.sql).
The full method is in [docs/method.md](docs/method.md).

Limits:

- Distance CRS. Everything is stored and joined in EPSG:9473 (GDA2020
  Australian Albers, metres; see
  [ADR 0003](docs/decisions/0003-epsg-9473-for-storage-and-distance.md)). The
  scale error is 0.9% at Perth and up to 1.4% at the northern edge of WA, about
  140 m at 10 km, which is below the 375 m VIIRS pixel. A test checks
  `ST_DWithin` in EPSG:9473 against `geography` with a 1.5% tolerance.
- The sensor mix changes over time. VIIRS S-NPP delivery stopped on 2026-11-02,
  and `src/fire_exposure/areas.toml` requests it only until that date. VIIRS
  NOAA-20, VIIRS NOAA-21 and MODIS have no date limit in that file. NOAA-21 SP
  data starts on 2023-03-01. The 2020-21 season and current days are therefore
  not counted by the same sensors, and counts across the two periods are not
  like for like.
- The radius includes geolocation error. A VIIRS pixel is 375 m and a MODIS
  pixel is 1 km across, so a hotspot point is not the fire's exact position.
- Postal Areas approximate postcodes. ABS Postal Areas are built from Mesh
  Blocks, not from Australia Post's postcode boundaries, so a count for a
  Postal Area can differ from the count for the postcode with the same number.
- OSM coverage in rural WA is uneven. Building counts there are lower bounds,
  and a building that is not mapped is not counted.
- The ratio of OSM buildings to ABS dwellings is not a completeness measure.
  Buildings and dwellings are different things: outbuildings and sheds count
  as buildings, and one building can hold several dwellings.
- Past seasons use current buildings. The 2020-21 figures use the current OSM
  extract (versioned in `ref.building`), not the buildings that stood then.
- Hotspots are not fire warnings. They also include stubble, prescribed and
  industrial burns, and cloud or smoke can hide a fire. Data are loaded once a
  day, so the newest figure is about a day old.

## Run it locally

This needs Colima on Apple Silicon macOS (`scripts/db-up` starts it with the vz
VM type and Rosetta), uv and Python 3.12. On another system, run the
`docker run` command from `scripts/db-up` by hand to start the test database.
It needs no network access beyond the first `uv sync` and no FIRMS key: the demo runs the
committed Wooroloo golden fixture, `tests/fixtures/golden_wooroloo` (31 January
to 6 February 2021, with ABS and OSM data clipped to a box around Wooroloo).
Its licences are in
[tests/fixtures/golden_wooroloo/NOTICE.md](tests/fixtures/golden_wooroloo/NOTICE.md)
and the file list is in
[manifest.json](tests/fixtures/golden_wooroloo/manifest.json).

```bash
uv sync
scripts/db-up
uv run fire-exposure demo
```

`scripts/db-up` starts a disposable PostGIS on loopback port 55432. Its data is
on tmpfs and is discarded when the container is removed. `fire-exposure demo`
drops and recreates a database named `demo`, migrates it, loads the fixture,
runs the pipeline for each day, and prints the exposed Postal Areas with the
columns date, postal area, radius, buildings exposed and hotspots. The output
begins like this:

```text
date        postal area  radius  buildings exposed  hotspots
2021-02-01  6082     5000 m    4 buildings  149 hotspots
2021-02-01  6082    10000 m   36 buildings  720 hotspots
...
database demo on 127.0.0.1:55432
```

### Live data (optional)

Live runs need a FIRMS MAP_KEY (free from NASA FIRMS), a PostGIS to point at,
and for the reference loads a machine with room for the Australia OSM extract,
which is about 1 GB. The ABS files are smaller. Run downloads over 500 MB on a
host with the space, after the byte estimate. Export the key as
`FIRMS_MAP_KEY` in the shell. Never commit it or write it to a file in the
repo. The commands take `--dsn`, or read `FIRE_EXPOSURE_DSN`.

```bash
export FIRE_EXPOSURE_DSN=<dsn>
export FIRMS_MAP_KEY=<your key>

uv run fire-exposure migrate
uv run fire-exposure ref fetch-abs
uv run fire-exposure ref load-abs
uv run fire-exposure ref fetch-osm --yes
uv run fire-exposure ref load-osm
uv run fire-exposure hotspots --date YYYY-MM-DD
uv run fire-exposure ref build-heat-mask   # optional, after hotspots are loaded
uv run fire-exposure exposure --date YYYY-MM-DD
```

`hotspots` fetches then loads one UTC day. The same two steps are available
separately as `fetch --date YYYY-MM-DD` and `load --date YYYY-MM-DD`. The
`ref fetch-abs` and `ref fetch-osm` commands print a byte estimate first and
refuse a download above the size threshold unless `--yes` is given. The daily
schedule, the deployment and the backups are described in
[docs/architecture.md](docs/architecture.md), the procedures are in
[docs/runbooks/](docs/runbooks/), and none is needed to run locally.

The repo gates are:

```bash
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/identity-scan.sh --branch
```

`scripts/identity-scan.sh --branch` is stricter than `scripts/scan-identity`: it also flags loopback and any-address literals added since the merge base with main.

## Query plan

The exposure count was compared with `EXPLAIN (ANALYZE, BUFFERS)` on a real
fire day, 2021-02-02, with 517 passing hotspots, building version 1 (388631
rows), PostgreSQL 17.5 and PostGIS 3.5.2. The excerpt below is from the
production form. The `nearby` CTE probes the building GiST index once per
passing hotspot and radius and returns 1,347,552 matches for 10,773 distinct
buildings, and it accounts for most of the run time.

```text
 Sort  (cost=15350.37..15350.87 rows=200 width=44) (actual time=9693.168..9693.172 rows=22 loops=1)
...
   CTE nearby
     ->  Nested Loop Left Join  (cost=5.00..2327.87 rows=1166 width=51) (actual time=0.315..8012.504 rows=1347552 loops=1)
           Buffers: shared hit=4192544
           ->  Nested Loop  (cost=4.71..1927.37 rows=1166 width=58) (actual time=0.283..2108.149 rows=1347552 loops=1)
                 Buffers: shared hit=149888
...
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
...
 Planning Time: 10.759 ms
 Execution Time: 9705.070 ms
```

Median warm execution time over three runs, from
[the plan comparison note](docs/research/2026-11-23-exposure-query-plans.md):

| Form | Median Execution Time |
| --- | --- |
| Production counting part | 9705.070 ms |
| Dissolved buffer, variant A (no subdivide) | 1905.273 ms |
| Dissolved buffer, variant B (`ST_Subdivide` 256) | 922.023 ms |

The dissolved form was faster on that date but was later rejected for dense
dates, where it lost to the pair form. Production keeps the `ST_DWithin` pair
form and moves the `mesh_block` join after the DISTINCT step (st-845d). The
changed branch is 3.06 times faster on 2021-02-02 and 1.18 times faster on
2026-11-17. On dense dates the whole-statement time is dominated by the ABS
dwellings branch. Story st-970e removed the sort spill there by computing the
dwellings numbers in a materialized CTE before the ordered sum; see
[walkthrough 54](docs/walkthroughs/54-abs-exposed-sort-spill.md) and
[the sort-spill note](docs/research/2026-12-04-abs-exposed-sort-spill.md). See
also [the join-order note](docs/research/2026-11-28-exposure-join-order.md).

## Map

![Screenshot of the live map, UTC day 2026-12-06](docs/images/live-site.png)

The screenshot was taken from the [live site](https://dezbazxl8aqhc.cloudfront.net/)
on 2026-12-08, and the live page updates daily. The page shows one UTC day, the
buildings exposed per Postal Area, and buttons to choose the distance from a
hotspot (1 km, 5 km or 10 km). Attribution: NASA FIRMS, OpenStreetMap
contributors and the Australian Bureau of Statistics.

## Operations

[docs/architecture.md](docs/architecture.md) describes what the repo runs now.
[docs/runbooks/](docs/runbooks/) holds the procedures for shipping, rollback,
restores, failed partitions, moving the data directory, key rotation and
alerts. [docs/ops-log.md](docs/ops-log.md) is the dated record of what was done
on the deployment.

## Decisions

- [ADR 0001](docs/decisions/0001-dagster-oss-over-airflow.md): Dagster OSS over
  Airflow, as a thin layer over a plain Python CLI.
- [ADR 0002](docs/decisions/0002-postgis-plain-sql-no-dbt.md): PostGIS with
  plain SQL, no dbt.
- [ADR 0003](docs/decisions/0003-epsg-9473-for-storage-and-distance.md):
  EPSG:9473 for storage and distance.
- [ADR 0004](docs/decisions/0004-publish-per-postcode-aggregates-only.md):
  publish per-postcode aggregates only, under ODbL.
- [ADR 0005](docs/decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md):
  pair-form exposure query over the dissolved-buffer form.
- [ADR 0006](docs/decisions/0006-same-id-hotspot-conflict-rule.md): same-id
  hotspot conflicts resolved by confidence, then FRP, then first seen.
- [ADR 0007](docs/decisions/0007-postgis-data-on-ssd-path-from-host-config.md):
  PostGIS data on the SSD, with its path read from untracked host config.
- [ADR 0008](docs/decisions/0008-dagster-webserver-binds-tailnet-only.md): the
  Dagster webserver binds to the tailnet address only.
- [ADR 0009](docs/decisions/0009-off-site-copy-scope-and-no-read-credential.md):
  the off-site copy covers raw FIRMS files and the newest dump, never deletes,
  and has no read credential.

The original plan is the
[2026-11-20 design doc](docs/plans/2026-11-20-bushfire-exposure-design.md) and
the current state is in [docs/architecture.md](docs/architecture.md).
The story-by-story notes are in `docs/walkthroughs/`.

## Licence

The code is MIT (see [LICENSE](LICENSE)). The published data is ODbL, as
decided in [ADR 0004](docs/decisions/0004-publish-per-postcode-aggregates-only.md).
