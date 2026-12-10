# Bushfire exposure monitor: design

> This is the original plan of 2026-11-20. The current state of the repo is described in [docs/architecture.md](../architecture.md).

Status: approved section by section on 2026-11-20 (kit:brainstorming). Repo `bushfire-exposure`, codename `fire-exposure`, profile `research-code`.

## 1. Purpose

A daily pipeline that counts the buildings exposed to active fire in WA, by postcode and distance band, and keeps the history of what was reported each day and what the final figures became. It is a standalone, public portfolio repo for insurance and climate-risk exposure work. It is the first project to give evidence for geospatial-framework competency C-14 (PostGIS schema design), and it shows spatial joins at scale, scheduling, and loads that can be re-run without creating duplicates.

## 2. Decisions

| Decision | Choice | Reason |
| --- | --- | --- |
| Relation to env-health | Standalone repo; copy patterns, import nothing | A reviewer must be able to clone and run it; env-health is private and larger |
| Build mode | Claude builds each story with kit:build-flow, then walks Jarrod through it | Jarrod must be able to defend every piece in interview; notes in `docs/walkthroughs/` |
| Coverage | WA first; area in config; nothing WA-specific in the schema | Local to Perth employers; national is a later config change |
| Exposure layer | OSM buildings, checked against ABS 2021 mesh-block dwellings; ABS Postal Areas for postcodes | Matches the original idea; the ABS check reports where OSM is thin |
| Scheduler | Dagster OSS, thin layer over a plain Python CLI | Lighter than Airflow on a shared host; one partition per day and backfills are its core model (section 12) |
| Transform approach | PostGIS with numbered SQL files and migrations, run by Python; no dbt | Fewest layers; strongest PostGIS evidence; accu-tracker already shows dbt |
| Publishing | Public repo plus a daily static map and per-postcode CSV and GeoJSON on S3 behind CloudFront | Portfolio value; reuses accu-tracker Terraform |
| Test database on lux | Colima from Homebrew, installed at the start of M0 | MIT licence; command-line install; explicit CPU, memory and disk caps |
| Code licence | MIT; published data under ODbL | Matches sibling repos; OSM share-alike |

## 3. Scope

### v1 is done when

1. A Dagster daily partition on luminosity loads WA FIRMS NRT hotspots from the sensors active on that date (VIIRS NOAA-20 and NOAA-21, and MODIS; VIIRS S-NPP delivery ended on 2026-11-02) and re-pulls the previous 4 days to catch late NRT rows. A weekly catch-up re-requests each date whose sensor now has SP data, so SP replaces NRT (section 5).
2. Re-running any partition leaves identical tables, asserted by a test.
3. Each daily snapshot row is (date, postcode, radius, building version, filter profile) with OSM buildings exposed, ABS dwellings in the same area, and the ratio of OSM buildings per ABS dwelling.
4. The 2020-21 WA season, including Wooroloo (February 2021), is backfilled from the FIRMS SP archive through Dagster backfill.
5. A public static map and per-postcode CSV and GeoJSON are refreshed daily, with ODbL, FIRMS and ABS attribution.
6. A weekly job compares FIRMS against DEA Hotspots and flags drift.
7. The README covers what, why and how to run, with source licences, an architecture diagram and an `EXPLAIN ANALYZE` of the main join.

### Not in v1

- National coverage (later milestone, by config change).
- Fire spread modelling, risk scores or premiums.
- Alerts more often than daily.
- Airflow or dbt.
- Machine-learning false-positive filtering; v1 masks known industrial heat sources only.

## 4. Architecture

### Runtime on luminosity

One Docker Compose project at `deploy/compose.yaml`, named `fire-exposure` (top-level `name:` and `-p fire-exposure` on every call, so it never touches other stacks on luminosity; no `--remove-orphans`, no `docker system` or `docker volume prune`). The PostGIS image is pinned by digest; the pipeline image is built on luminosity per release and tagged with the git SHA, from `~/projects/fire-exposure/releases/<sha>`:

- `postgis`: official PostGIS image with two databases, `exposure` (pipeline) and `dagster` (Dagster run, event and schedule storage). Its data directory is a bind mount from the host path in `FIRE_EXPOSURE_PG_DATA`, a required value with no default kept in the untracked `~/.config/fire-exposure/host.env` on luminosity and loaded by the systemd unit and `deploy/ship.sh` (st-1950, 2026-12-05). Before st-1950 the path was fixed at `/mnt/data/fire-exposure/pg`.
- `dagster-webserver`, `dagster-daemon` and `code`: built from one image with `uv.lock`. Only the webserver publishes a port, `3000` on the address in `FIRE_EXPOSURE_BIND_ADDR`, which is luminosity's tailnet address (set outside tracked files by Jarrod at H2 on 2026-11-22), behind luminosity's existing UFW and DOCKER-USER rules; PostGIS publishes none and is reached with `docker exec`. Dagster OSS has no login, so it is never public. No container mounts the Docker socket.
- Memory and CPU caps: postgis 2 GB and 1.0 CPU (`shared_buffers` 512 MB), code 4 GB and 1.5 CPU, webserver and daemon 512 MB and 0.5 CPU each. S25 checks peak use against them.
- Dagster uses the default run launcher with a `QueuedRunCoordinator`: at most 2 concurrent runs, and 1 per `dagster/partition` tag.
- A systemd user unit starts the stack through `op run --env-file .env.tpl`, with `Restart=on-failure` and `RestartSec=30` (a user unit cannot wait for the system `network-online.target`).
- Bind address note (2026-12-04): the webserver binds the tailnet address, as set at H2 on 2026-11-22. This replaces the LAN address chosen in st-20e4, and Jarrod confirmed on 2026-12-04 that it stays. Boot race: if tailscaled is late at boot the first `up` cannot bind and fails, and `Restart=on-failure` with `RestartSec=30` retries every 30 s until tailscaled is up. While Tailscale is down, `luminosity.local` cannot reach the UI, because the port is not published on the LAN address.
- The FIRMS MAP_KEY, database password, uploader keys and tailnet bind address are `op://` references to the `luminosity` vault, read by the headless service account (STANDARDS section 8).

### Python package `src/fire_exposure/`

| Module | Job | Based on |
| --- | --- | --- |
| `sources/firms.py` | Area API CSV; NRT or SP per sensor-day from `/api/data_availability` (fetched at most once per UTC day); sensor date ranges from config; at most 5 days per call; CSV header check; retry on 429, 5xx and timeouts; key removed from logs | `~/Documents/env-health/dataplatform/adapters/firms.py` patterns; constants and parsing from `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/firms.py` and `detect/schema.py` |
| `sources/osm.py` | Geofabrik Australia extract, clipped to the configured area, building filter with `osmium`, load with `ogr2ogr`; monthly | `~/Documents/ZZ. Archive/Bushfire/scripts/20_exposure_assets.py` caveats |
| `sources/abs.py` | ASGS 2021 mesh blocks and Postal Areas; Census 2021 dwelling and person counts per mesh block; mesh block to Postal Area allocation | `~/Documents/env-health/dataplatform/adapters/abs_meshblock.py` |
| `sources/dea.py` | DEA Hotspots WFS for the weekly check | `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/dea_hotspots.py` |
| `landing.py` | Raw files to `~/data/fire-exposure/raw/<dataset>/<as_of>/` with sha256; fetch log; `data/SOURCES.md` upsert | `~/Documents/accu-tracker/src/accu_tracker/ingest.py`, `fetchlog.py`, `sources.py`; geoframe `store_snapshot` |
| `db.py`, `sql/migrations/`, `sql/transforms/` | Numbered migrations with a `schema_migrations` table; parameterised transform SQL; one transaction per partition | env-health `replace_slice` lesson |
| `cli/` | Typer app; one module per command (`hotspots`, `ref`, `exposure`, `check`, `publish`, `verify-dea`, `sp-catchup`, `demo`, ...), each with `register(app)`, discovered with `pkgutil` so parallel stories never edit one shared file | swan-wetland-change CLI |
| `orchestration/` | Dagster daily-partitioned assets: FIRMS raw, hotspots, exposure, site; building and ABS layers as versioned assets; daily schedule at an off-minute; weekly verify job | new |

geoframe is a private repo, so a public repo cannot install it in CI. The few helpers needed (CRS checks, `store_snapshot`, `repair_polygons`) are copied in with a provenance note naming the source commit.

### Publishing

A `publish` asset writes a static MapLibre page, per-postcode CSV and GeoJSON, and a status page to S3 behind CloudFront. Terraform is adapted from `~/Documents/accu-tracker/infra/` (OIDC deploy role, US$5 budget); the uploader credential follows accu-tracker's scoped credential pattern on luminosity. Only per-postcode aggregates, hotspots and buffers are published; building-level rows stay internal.

## 5. Data model and re-runnable loads

### Tables in database `exposure`

| Table | Grain and key | Write rule |
| --- | --- | --- |
| `meta.run` | One row per run (`run_id`): partition date, kind (daily, backfill, verify), status, failed step, counts, git SHA, `uv.lock` sha256, PostGIS and PROJ versions | Insert at start, update at end |
| `meta.fetch_log` | One row per raw file: dataset, `as_of` (`YYYYMMDDTHHMMSSZ`), URL with key removed, sha256, bytes. A load reads the newest row per (sensor, date) | Append only |
| `meta.verify` | One row per weekly check: window, sensor, match rate, outcome | Append only |
| `core.hotspot_slice` | (sensor, UTC date): product (NRT or SP), FIRMS `version`, source sha256, row count, `run_id` | Upsert |
| `core.hotspot` | `hotspot_id` = sha1 of lon and lat (5 dp), minute, instrument, satellite; raw columns kept; confidence mapped to percent; FRP; scan and track; `type` (SP only); geometry | Whole (sensor, date) slice replaced in one transaction, then `ANALYZE core.hotspot` in its own statement so the planner has statistics for the new date before the exposure step |
| `ref.building_version` | One row per OSM extract: extract date, sha256, row count | Insert |
| `ref.building` | (osm_type, osm_id), list-partitioned by `version_id`; geometry; assigned `mb_code_2021` | Monthly refresh; old versions kept |
| `ref.mesh_block` | `mb_code_2021`: geometry, dwellings, persons, Postal Area code | Once per ASGS edition |
| `ref.postal_area` | `poa_code_2021`: geometry | Once per ASGS edition |
| `ref.static_heat_source` | Masked cells built from detection frequency in `core.hotspot` | Rebuilt after each backfill |
| `mart.exposure_daily` | (date, poa_code, radius_m, building_version_id, filter_profile): buildings exposed, hotspot count, ABS dwellings exposed, OSM buildings per ABS dwelling | Current best answer; the date is replaced in one transaction |
| `mart.exposure_current` | View: per date, profile `default` and the newest building version computed for that date. The site, checks and README examples read this, so each date has one answer | View |
| `mart.exposure_history` | Same columns plus `run_id`, `computed_at`, content hash, keyed per (date, filter profile, building version) | Append only (triggers refuse UPDATE, DELETE and TRUNCATE), and only when the content hash differs from the latest version for that key |

### Re-run rules

1. A Dagster partition owns exactly one UTC date. The daily schedule requests the last 5 partitions, which catches late NRT rows. That is 3 sensors × 5 days = 15 FIRMS calls, costing about 30 transactions a day (VIIRS 2 and MODIS 1 per WA day, plus 5 for one cached `data_availability` call), against a limit of 5000 transactions per 10 minutes. SP arrives 2 to 5 months later as a separate `*_SP` source, which the 5-day re-pull never reaches, so a weekly `sp_catchup` schedule requests every date where a sensor's SP range in `data_availability` now covers an NRT slice.
2. SP replaces NRT for a whole sensor-day. NRT never overwrites SP. FIRMS never replaces NRT in place; the pipeline requests the `*_SP` source itself. This fixes the archived Bushfire `keep="first"` bug, where SP rows could never replace NRT rows.
3. An empty fetch is accepted only when the CSV header is valid, and never replaces a non-empty slice without `--allow-empty`. A day with no fires is a valid result.
4. Re-running with the same raw bytes gives byte-identical `core` and `mart` rows and no new `exposure_history` row. NRT to SP replacement creates a new history version, so both "what was reported on the day" and "the final answer" are kept.
5. Partitions use UTC dates; the map shows AWST. National coverage does not change any key.
6. `pg_advisory_xact_lock` on the partition date, plus a Dagster run-concurrency limit, stops two runs writing the same date.

## 6. Spatial method

### CRS

- Every layer is stored and joined in EPSG:9473 (GDA2020 Australian Albers, metres), with a GiST index on each geometry. This is the geospatial-framework default, matches the ABS source datum (EPSG:7844) and covers Australia without zone changes.
- FIRMS and OSM arrive in EPSG:4326 and are reprojected on load; the transformation used is logged.
- The first migration asserts that SRID 9473 exists in `spatial_ref_sys`.
- A test compares a sample of `ST_DWithin` results in EPSG:9473 against `geography` on the spheroid. The EPSG:9473 scale error, computed with pyproj on 2026-11-20, is 0.9% at Perth, 1.24% at 27°S and 1.40% at 13.5°S (the northern edge of WA), so at most about 140 m at 10 km, below the VIIRS pixel size of 375 m at nadir. The test tolerance is 1.5%. The README states this.

### Exposure definition

- A building is exposed at radius r on date d if any part of its footprint is within r of a hotspot from d that passes the filter profile. OSM buildings mapped as nodes count as points.
- Radii come from config, defaulting to 1, 5 and 10 km. The README states that the radius includes geolocation error.
- Counts are of distinct buildings, not of building and hotspot pairs (practices P-251 and P-293). Each building is counted once per radius, by DISTINCT over the matches that each passing hotspot finds through the building GiST index (st-38b3 replaced the S16 EXISTS semi-join, whose plan scanned every building). A test asserts one row per building.
- Two query forms are compared with `EXPLAIN ANALYZE` on a real fire day: the production form (DISTINCT over the building-GiST matches, st-38b3), and a dissolved daily buffer intersected with buildings. The faster form by median warm time is kept and the comparison is written up in `docs/research/`.

### Postcodes

Each building gets its mesh block once at load time from `ST_PointOnSurface`. The ABS allocation then gives its Postal Area, so there is no second spatial join. ABS Postal Areas approximate Australia Post postcodes and the README says so.

### ABS check

For each postcode and radius the snapshot carries OSM buildings exposed, ABS 2021 dwellings exposed (each mesh block weighted by the share of its area inside the buffer, which assumes dwellings are spread evenly) and the ratio of OSM buildings per ABS dwelling. The ratio is flagged below a threshold set from WA-wide history. It is labelled a ratio, not completeness, because OSM buildings include sheds and commercial buildings.

### False positives

- SP rows: drop `type` 1 (active volcano) and 3 (offshore or water); keep 0 (presumed vegetation fire) and 2 (other static land source). The MODIS user guide says type 2 includes detections in urban land-cover pixels, which are exposure cases, and VIIRS SP files before the May 2025 reprocessing labelled some type 2 detections as 0, so `type` is not a reliable static-source flag on its own.
- NRT rows have no `type`, so `ref.static_heat_source` is built from detection frequency in `core.hotspot`, NRT and SP alike: 1 km cells with detections on at least 16 distinct UTC days in any 365-day window, spread over at least 3 calendar months so one long fire does not mask itself (initial thresholds, tuned after the 2020-21 backfill). SP type 2 counts are recorded as a reason, never as a trigger. This covers Pilbara gas flares, alumina refineries and the Collie power stations, and applies the same way to NRT and SP rows. The thresholds are in `profiles.toml` under `[heat_mask]`, and both are judged on the same window.
- `core` keeps every detection. Filters apply when the mart is built, under a named filter profile. v1 ships one profile, `default`: nominal and high confidence, SP types 1 and 3 dropped, mask applied.
- `filter_profile` is part of the mart key, so different filter settings never overwrite each other (env-health lesson on incomplete slice keys).

## 7. Errors, checks, alerting and operations

### Fetch errors

- FIRMS answers a bad MAP_KEY with HTTP 400 (area API) or 401 (`data_availability`) and the plain-text body `Invalid MAP_KEY.`; a DAY_RANGE outside 1 to 5 or an unknown source gives 400 with `Invalid day range. Expects [1..5].` or `Invalid source.` (observed 2026-11-20). The rate-limit response was not observed, so the client classifies by body text on any status, and the CSV header check still runs on every 200 body. These become `FirmsAuthError` (no retry), `FirmsRateLimited` and `FirmsRequestError`.
- 429, 5xx and timeouts retry with exponential backoff and an injectable `sleep` (swan-wetland-change `raster/retry.py`). Other 4xx fail at once.
- A body is rejected as truncated when its parsed rows do not equal its data lines. A body with no trailing newline is accepted only when its last row has the header's field count and a non-empty last field; live FIRMS area CSV bodies carry no trailing newline.

### Partial runs

- Each partition write is one transaction, so a failure rolls back and leaves the previous rows.
- `meta.run` records the failed step name (accu-tracker `monthly.py` pattern).
- A run left unfinished is marked `abandoned` by the next run (swan-wetland-change recovery pattern).

### Data checks

Dagster asset checks backed by SQL, visible in the UI.

- Blocking: header or schema mismatch, wrong SRID, buildings exposed greater than buildings in the postcode.
- Enforced by the schema rather than checked: one mart row per key (primary key) and non-negative counts (`CHECK`). The slice loader refuses an SP to NRT downgrade.
- Advisory: large change against the previous day in `mart.exposure_current` (accu-tracker `warn_*` test), daily hotspot count above the 99th percentile of history, ratio of OSM buildings per ABS dwelling below a threshold reset from WA history after the backfill, an NRT slice left in place after an SP fetch for that sensor-day.

### Weekly check against DEA Hotspots

For the last 7 days, FIRMS VIIRS detections are matched to DEA detections from the same sensor within 1 km and 30 minutes. The match rate goes to `meta.verify` and the site status page. The blocking and advisory split follows swan-wetland-change ADRs 0008 and 0012. Exit codes do not: `check` exits 3 on a blocking failure and 4 when only advisories fail, on purpose, so the sensor and the weekly job can tell the cases apart. Matching uses DEA product `AFIMG` (VIIRS 375 m) and maps FIRMS satellites `N20` and `N21` to DEA `NOAA 20` and `NOAA 21`. DEA's WFS still served detections from June 2025 on 2026-11-20, so a week that cannot be fetched is recorded as `missed`, not skipped silently, and re-checked on later runs for up to 8 weeks.

### Alerting and logs

- A Dagster run-failure sensor posts to Discord; the systemd unit's `OnFailure=` does the same.
- Each successful daily run sends an Uptime Kuma push heartbeat with a 36-hour threshold (accu-tracker pattern). Dropped on 2026-11-22: Kuma is not used for fire-exposure, so no heartbeat is sent (story st-d6af removes the code); the Discord failure alerts remain. The freshness check remains but runs only inside a daily run and is non-blocking, so it is visible only in the Dagster UI: no alert fires when no run starts or the data goes stale. A follow-up story could add a sensor on freshness failures or a systemd-timer freshness probe that posts to Discord.
- A freshness check covers the age of the newest hotspot.
- Logs go to `~/logs/fire-exposure/`, rotated, with the MAP_KEY removed (dataplatform `core/http.py` pattern).

### Backups

FIRMS NRT rows cannot be fetched again once SP replaces them, so raw NRT files and `mart.exposure_history` are in the irreplaceable tier. A nightly `pg_dump` of the `meta`, `core` and `mart` schemas goes to `/mnt/data/fire-exposure/curated/`, and a quarterly timer restores the newest dump into a scratch database and compares row counts. A weekly job copies the newest dump and new raw NRT files to a private, versioned S3 backup bucket, through an uploader that can put and list but not delete. The `ref` schema is rebuilt from extracts and their manifests.

### Records

`docs/ops-log.md` records changes on luminosity. The compose stack, units and S3 buckets each update `inventory/luminosity.md` and `inventory/projects.md` in the standards repo (STANDARDS section 11). Workers never commit to the standards repo: each story writes a `git format-patch` file to `docs/handoffs/`, with a CHANGELOG line for any STANDARDS.md change, and Jarrod applies it. The ops-log is public once the repo is, so it records counts and results, never addresses or listings.

## 8. Testing and toolchain

### Toolchain

- Python 3.12, uv with `uv.lock`, hatchling, Typer.
- ruff (`E,F,I,B,UP`), mypy strict on `src`, and on `scripts` from the first Python file there (S29), pytest with `-m 'not live'`.
- psycopg 3 with `COPY` for bulk loads; no ORM. shapely and pyproj for loading and the test cross-check only.
- dagster, dagster-postgres and dagster-webserver, each with an upper version bound (accu-tracker duckdb 2.0 lesson).
- `osmium-tool` and GDAL come from the Docker image, not from pip.
- Gates: `ruff check`, `ruff format --check`, `mypy src scripts`, `pytest -q`.

### Tests

- Unit: FIRMS parsing against fixtures cut from real files (an archived VIIRS SP area-API pull, a NOAA-20 NRT pull, MODIS SP rows from the archived `data/reference/firms_waroona_2016.csv`; the archived `firms_waroona_sample.csv` is synthetic and is not used), the observed 400 and 401 error bodies, truncated bodies, confidence map, `hotspot_id` stability, NRT or SP routing against a fake `data_availability`, retry with a fake `sleep`, key removal from logs.
- Database (marker `db`), against a real PostGIS reached through `FIRE_EXPOSURE_TEST_DSN`: migrations from empty; transforms on tiny synthetic geometries with hand-counted expected results; the shapely STRtree code adapted from accu-tracker `offsets.py` cross-checks a larger random sample; EPSG:9473 against `geography`.
- Re-runs: running a partition twice gives identical table checksums; SP replaces NRT; NRT cannot overwrite SP; an empty fetch never wipes a slice; a crash mid-transaction leaves the previous rows; history grows only on changed content.
- Golden run: a small Wooroloo (February 2021) clip of FIRMS SP, OSM and ABS data committed as a fixture with an ODbL notice; byte-identical output checked with `pytest-regressions`.
- Dagster: `materialize()` with stub resources; a definitions-load test.
- Live (marker `live`, not in CI): real FIRMS calls.
- CI: swan-wetland-change `.github/workflows/test.yml` (SHA-pinned actions, `uv sync --locked`) with a PostGIS service container.

### Test database on lux

Colima from Homebrew, started with explicit caps (`colima start --cpu 2 --memory 4 --disk 10`). lux is an M2 with 16 GB RAM and had 14 GiB free on the system disk on 2026-11-20, so the disk cap matters. A `db-up` command starts the local PostGIS container; CI points the same DSN variable at its service container.

## 9. Milestones

Each story ends with a walkthrough; key points go in `docs/walkthroughs/`.

| Milestone | Delivers |
| --- | --- |
| M0 | Colima install on lux; root triad and CLAUDE.md header; uv project; CI; migration runner; standards-repo commit adding the `fire-exposure` codename row and inventory row |
| M1 | FIRMS fetch to `core.hotspot` with sensor-day slice replacement, CLI only |
| M2 | ABS mesh blocks, Postal Areas and dwellings; OSM buildings with a byte estimate and `--yes`, downloaded on luminosity |
| M3 | Exposure mart, history and checks; `EXPLAIN ANALYZE` write-up |
| M4 | Dagster and deployment on luminosity: compose, systemd, `op run`, schedules, alerts, `pg_dump`, ops-log and inventory |
| M5 | Backfill of the 2020-21 season; static heat-source mask from SP history |
| M6 | S3 and CloudFront Terraform; MapLibre page with attribution; weekly DEA check |
| M7 | Going public: gitleaks history scan, README with diagram and screenshots, visibility flip on Jarrod's ask |
| Later | National coverage by config change |

## 10. Reuse map

| Source | Reuse | Do not reuse |
| --- | --- | --- |
| `~/Documents/env-health/dataplatform` | `adapters/firms.py` patterns (NRT/SP routing, at most 5 days per call, header check, rate-limit notes, immutable raw landing); `core/http.py` key removal; `scripts/nightly-firms.sh` 4-day overlap; `backfill.py` refusal to load an empty frame; `bin/timer_guard.sh` if a systemd fallback is ever needed | The modules themselves (polars, boto3 and `core/*` coupling); the assumption that FIRMS errors arrive as HTTP 200; DuckLake storage; mesh blocks as points without polygons or postcodes |
| `~/Documents/ZZ. Archive/Bushfire` | FIRMS constants, confidence map, `acq_time` parse, `area_url`, `hotspot_id` key; tests `test_detect_schema.py`, `test_detect_dedupe.py`, `test_poll.py`; real rows from `data/reference/firms_waroona_2016.csv` and the SP area-API pulls in `data/raw/firms/chunks/` as fixture sources; Overpass building script caveats; MapLibre page layout from `warning/webmap.py` | `keep="first"` merge; 500 m greedy dedupe (undercounts exposure); hard-coded EPSG:7850; `iterrows` loops; the global `SENSOR_PIXEL_M` mutation; the day-range ceiling of 10 (FIRMS lowered it to 5 in late 2025); the synthetic `tests/fixtures/firms_waroona_sample.csv` |
| `~/Documents/accu-tracker` | `ingest.py` fetch and `store_snapshot`; `fetchlog.py` and `sources.py`; `budget.py` size estimate with `--yes`; `monthly.py` step-named errors and build marker; `offsets.py` STRtree code as a test cross-check; `boundaries.py` flagged geometry repair; `infra/` S3, CloudFront, OIDC and budget Terraform; `site/` deploy workflow; `.gitignore` | DuckDB snapshot reset; drop-and-replay history (too slow at PostGIS scale); conda environment; private geoframe deploy key |
| `~/Documents/swan-wetland-change` | `.github/workflows/test.yml`, `alert.yml`; `infra/` OIDC Terraform; `src/wetland_change/runtime.py` provenance; `raster/retry.py`; `scripts/fetch_aoi.py` validate-before-write; `data/SOURCES.md` format; run manifest, ledger and crash recovery patterns; `tests/test_golden_run.py` style | GitHub Actions as the host (cannot keep a persistent PostGIS); domain ADRs 0002 and 0005 |
| `~/Documents/geospatial-framework` | `geoframe.crs` checks, `geoframe.data.store_snapshot`, `geoframe.geometry.repair_polygons` (copied with provenance); practices P-091, P-177, P-225, P-251, P-293, P-116, P-032; skills `geospatial:crs-guard` and `geospatial:reproducibility-audit`; `data/SOURCES.md` ABS row as a pattern | Template conda environment; raster-heavy dependencies; `import geoframe` (pulls in the DEA stack) |
| `~/Documents/meta-geospatial` | Practice registry entries P-222, P-223, P-254, P-255 (PostGIS), P-330 (rates, not raw counts), P-204 (wildfire provenance) | Nothing specific to scheduling exists there |

## 11. Constraints and risks

- Codename `bushfire` belongs to sw-wa-bushfire-pipeline (STANDARDS section 4); this project uses `fire-exposure` and cites provenance for anything copied from the archived repo.
- Prefect announced its acquisition of Dagster Labs on 2026-07-13. The OSS project continues under its existing licence. The thin orchestration layer keeps a later switch to Airflow to one module and a compose file.
- OSM building coverage is patchy in rural WA, which is where most fires are. The ABS ratio makes this visible; it does not fix it. Overture buildings are the fallback if the ratio is poor.
- Licences must be confirmed and recorded in `data/SOURCES.md` before first use: FIRMS (NASA open data, attribution "NASA FIRMS (LANCE/EOSDIS)"), OSM (ODbL), ABS ASGS and Census (CC BY 4.0, confirmed 2026-11-20), DEA Hotspots (CC BY expected).
- The FIRMS sensor mix changes inside the record. VIIRS S-NPP delivery ended on 2026-11-02 (its SP history to that date stays available), Terra MODIS stops on 2026-12-01 with Aqua continuing (latest NASA projection September 2027), and NOAA-21 SP starts on 2023-03-01. Sensor date ranges live in `areas.toml`, because a daily pull of a retired sensor returns a valid empty CSV and passes silently. The 2020-21 backfill and current days are counted by different sensors, and the README says so.
- FIRMS changes its API without notice: the area API DAY_RANGE ceiling fell from 10 to 5 in late 2025, and `VIIRS_NOAA21_SP` was added between September and November 2026. The client validates DAY_RANGE locally, looks up `data_availability` rows by `data_id`, and the live test checks the CSV header.
- ASGS Edition 4 (July 2026) is now the ABS latest release, but Census 2021 counts belong to Edition 3 mesh blocks, so v1 pins the Edition 3 and `/2021/` URLs.
- lux is on a metered hotspot with 14 GiB free disk (2026-11-20). Large downloads (Geofabrik extract, SP archive) run on luminosity with a byte estimate first.
- Gitleaks and a history scan are not built yet (STANDARDS section 5 backlog). M7 needs one before the repo goes public.
- The swan-wetland-change public-bucket reversal (ADRs 0016, 0017) shows that publishing posture should be fixed early. It is fixed here: aggregates are public under ODbL; building-level rows are internal.
- Insurance and catastrophe modelling is a deferred phase in the career plan, and the env-health publish remains the plan's first priority.

## 12. Scheduler comparison record

Recorded 2026-11-20 for the Dagster choice. luminosity at the time: 4 CPU, 15 GiB RAM with about 10 GiB available, 25 containers.

| Factor | Dagster OSS | Airflow 3.x |
| --- | --- | --- |
| Containers | Postgres, webserver, daemon, one per code location | api-server, scheduler, dag-processor, triggerer, worker, Redis, Postgres, init (LocalExecutor drops Redis and the worker) |
| Memory | No published minimum | Docker docs: at least 4 GB, ideally 8 GB |
| Daily partitions and backfill | Core model; single-run range backfills | Logical-date runs and `airflow backfill create`; asset partitions new in 3.2 (2026) and changed in 3.4 |
| Testing | `materialize()` in pytest | `dag.test()` |
| Auth | None; private network only | Built-in auth manager |
| Governance | Prefect acquisition announced 2026-07-13 | Apache Software Foundation |
| WA job ads (52 sampled) | 0 | 0 |

Sources: [Running Airflow in Docker 3.1.2](https://airflow.apache.org/docs/apache-airflow/3.1.2/howto/docker-compose/), [Apache Airflow 3.2.0 release](https://airflow.apache.org/blog/airflow-3.2.0/), [Astronomer partitioned runs](https://www.astronomer.io/docs/airflow/airflow-partitioned-runs.md), [Dagster Docker deployment](https://docs.dagster.io/deploying/docker), [Dagster partitions and backfills](https://docs.dagster.io/guides/build/partitions-and-backfills), [Prefect is acquiring Dagster](https://dagster.io/blog/prefect-is-acquiring-dagster), [Business Wire via Morningstar](https://www.morningstar.com/news/business-wire/20260713065285/prefect-acquires-dagster-uniting-the-two-leading-modern-orchestrators). Job-ad figures: `~/Documents/geospatial-framework/docs/research/2026-10-30-wa-gis-job-skills.md`.

## 13. Open items for M0

- Add the `fire-exposure` codename row (STANDARDS section 4) and the `inventory/projects.md` row in one standards-repo commit, edited on lux.
- Create 1Password items in the `luminosity` vault: FIRMS MAP_KEY, PostGIS password, Discord webhook, Kuma push URL, S3 uploader credential. Kuma push URL dropped on 2026-11-22: Kuma is not used, so that item is not needed (the vault field exists but is empty until a release without it in .env.tpl ships).
- Create the `jazzdos/bushfire-exposure` GitHub remote (private until M7).
- Story board chosen: stories:setup ran on 2026-11-20 (merge `local`, gates `test` and `lint`), then stories:plan.

## 14. Verification record (2026-11-20)

Before the story board was filed, each external fact the stories depend on was checked against its primary source, by direct request where possible and otherwise by three independent claim-verifiers (a claim is accepted on 2 of 3). Requests to FIRMS used an all-zeros dummy key, so no real MAP_KEY was sent.

| Fact | Finding | How checked |
| --- | --- | --- |
| FIRMS area API | `/api/area/csv/<key>/<source>/<bbox>/<DAY_RANGE>/<DATE>`; DAY_RANGE 1 to 5 (10 until late 2025); window DATE to DATE+DAY_RANGE-1 in UTC; 5000 transactions per 10 minutes, weighted ceil(w/60) × ceil(h/60) × (2 for VIIRS, 0.5 otherwise) × DAY_RANGE; usage at `/mapserver/mapkey_status/` | [Area API](https://firms.modaps.eosdis.nasa.gov/api/area/), [FIRMS API tutorial](https://firms.modaps.eosdis.nasa.gov/content/academy/data_api/firms_api_use.html); 3 verifiers |
| FIRMS errors | Bad key: area API 400, `data_availability` 401, body `Invalid MAP_KEY.`; bad range: 400 `Invalid day range. Expects [1..5].`; bad source: `Invalid source.`; rate-limit response not observed | Direct requests |
| `data_availability` | Columns `data_id,min_date,max_date`; `ALL` costs 5 transactions and includes non-sensor rows; upper-case source names only | [data_availability](https://firms.modaps.eosdis.nasa.gov/api/data_availability/); 3 verifiers |
| SP timing | SP is a separate `*_SP` source, 2 to 5 months behind; NOAA-20 and NOAA-21 SP ended at 2026-07-31 on the check date | [FIRMS FAQ](https://www.earthdata.nasa.gov/data/tools/firms/faq), [FIRMS download page](https://firms.modaps.eosdis.nasa.gov/download/), `/api/map_dates/`; 3 verifiers |
| Sensors | VIIRS S-NPP delivery ended 2026-11-02 (public 24h CSV had 0 rows); Terra MODIS stops 2026-12-01, Aqua continues; `VIIRS_NOAA21_SP` exists from 2023-03-01 | [FIRMS S-NPP transition](https://www.earthdata.nasa.gov/news/blog/transitioning-from-suomi-npp-viirs-omps-what-firms-users-need-know), [Terra observations cease](https://www.earthdata.nasa.gov/data/alerts-outages/new-terra-observations-cease-december-1-2026), [NASA Science, Terra](https://science.nasa.gov/blogs/science-news/2026/11/17/nasas-terra-mission-to-end/); direct check; 3 verifiers each |
| SP `type` column | Present on all 62 archived VIIRS SP area-API pulls, absent from NRT; MODIS type 2 includes urban land-cover detections; VIIRS SP versions 1 and 2 set some type 2 rows to 0 (fixed May 2025, reprocessed to version 3) | Archived pulls read directly; [MODIS C6/C6.1 fire user guide](https://earthdata.nasa.gov/s3fs-public/2023-09/MODIS_C6_C6.1_Fire_User_Guide_1.0.pdf), [FIRMS news](https://firms.modaps.eosdis.nasa.gov/content/notifications/firms/news.html); 3 verifiers |
| DEA Hotspots | WFS `public:hotspots`; CQL `BBOX` needs the trailing `'EPSG:4326'`; detections back to at least 2025-06-01; products include `AFIMG`, `AFMOD`, `LANDGATE VIIRS`, `BRIGHT AHI`; satellites named `NOAA 20`, `NOAA 21` | Direct WFS queries |
| Geofabrik | `australia-oceania/australia/australia-latest.osm.pbf` redirects to a dated file (976,402,949 bytes on the check date); `.md5` only for the dated name | Direct requests |
| ABS 2021 files | Edition 3 shapefiles (EPSG 7844), Census 2021 mesh block counts xlsx and Postal Area allocation xlsx, with the field names, sheet layout and WA totals in story S13; CC BY 4.0; Edition 4 is now the latest release | [Digital boundary files](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files), [Allocation files](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files), [Mesh block counts 2021](https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021), [ABS copyright](https://www.abs.gov.au/website-privacy-copyright-and-disclaimer); files opened; 3 verifiers |
| EPSG:9473 distortion | Scale error 0.9% at Perth, 1.24% at 27°S, 1.40% at 13.5°S | pyproj |
