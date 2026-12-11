# Architecture

This is the single description of what the repo runs now. The plan is `docs/plans/2026-11-20-bushfire-exposure-design.md`, the decisions are in `docs/decisions/`, the changes are in `docs/walkthroughs/` and the history is `docs/ops-log.md`. Where the code and an older document disagree, the code wins. `tests/test_architecture_doc.py` reads the code and fails when an item below is missing, so a story that adds a command, timer, table or variable updates this file.

## Overview

The pipeline counts buildings in Western Australia that lie within 1, 5 and 10 km of an active fire detection, by Postal Area and distance band, once per UTC day. It fetches NASA FIRMS hotspots, loads ABS mesh blocks, Postal Areas and dwelling counts and OSM buildings, computes the exposure in PostGIS, keeps every reported and final version of each day, and publishes per-postcode aggregates as a static site. Dagster runs the daily work on luminosity as a thin layer over the `fire-exposure` command line. DEA hotspot data is read only to verify the FIRMS detections each week. Every download is landed unchanged under a raw tree before anything reads it.

```mermaid
flowchart LR
    FIRMS[FIRMS hotspots] --> RAW[raw landing store]
    ABS[ABS mesh blocks and counts] --> RAW
    OSM[OSM buildings] --> RAW
    DEA[DEA hotspots] --> RAW
    RAW --> CORE[core: hotspots]
    RAW --> REF[ref: ABS and buildings]
    CORE --> MART[mart: exposure]
    REF --> MART
    MART --> SITE[site files]
    SITE --> S3[S3 bucket]
    S3 --> CF[CloudFront]
```

## Hosts

Two machines matter. Neither is described here by address or login name; `ssh luminosity` is the alias for the production host.

| Host | Holds |
|---|---|
| lux | Development checkouts and worktrees. The Colima test database from `scripts/db-up` (container `fire-exposure-testdb`, bound to loopback, data on tmpfs). The `fire-exposure-tf` AWS operator profile used for Terraform. The Terraform state of `infra/bootstrap`, which is local, untracked and exists only on the machine that applied it, lux. The read path for restores from the off-site bucket: the backup uploader key can only put and list, so a download uses the operator profile (option A in the `2026-12-08 Off-site sync added, not yet shipped` section of `docs/ops-log.md`). |
| luminosity | The production stack: four containers under `fire-exposure.service`, the backup, logrotate, off-site and restore-test timers, the dumps, and the raw landing store. Releases are built on it by `deploy/ship.sh`. |

The Dagster webserver on luminosity publishes port 3000 on the tailnet address only, so the UI is reached over Tailscale. Secrets are read from the `fire-exposure` item in the `luminosity` vault of 1Password by `op run --env-file .env.tpl`, using a service account token that systemd loads as a credential.

## Services

`deploy/compose.yaml` defines the compose project `fire-exposure` with four services. `fire-exposure.service` runs `docker compose up` on it from the current release.

| Service | Image | Memory limit | CPUs | Role |
|---|---|---|---|---|
| `postgis` | `postgis/postgis:17-3.5`, pinned by digest, the same as `scripts/db-up` | 2g | 1.0 | The database. `shared_buffers` 512MB, `work_mem` 32MB, `maintenance_work_mem` 256MB, `shm_size` 256m, stop grace period 60 s. |
| `code` | `fire-exposure:<release sha>` | 6g | 1.5 | The Dagster gRPC code server on port 4000 (the image `CMD`). Runs every asset and the `fire-exposure` command line. |
| `dagster-webserver` | the same image | 512m | 0.5 | The UI on port 3000, bound to `FIRE_EXPOSURE_BIND_ADDR`. |
| `dagster-daemon` | the same image | 512m | 0.5 | Schedules, sensors and the run queue. |

All four use `restart: unless-stopped` and the `json-file` log driver with 10m by 5 files. The image is built by `deploy/Dockerfile` from `python:3.12-slim-trixie` with `gdal-bin` and `osmium-tool`, installs the locked dependencies with uv and runs as a non-root user; compose runs it as the login user's uid and gid.

Binds and mounts:

- `postgis`: the host directory named by `FIRE_EXPOSURE_PG_DATA` at `/var/lib/postgresql/data`, with `create_host_path: false` so a missing directory stops the start; `deploy/postgis/init.sql` creates the `exposure` and `dagster` databases on an empty data directory.
- `code`: `/mnt/data/fire-exposure` for data, `$HOME/logs/fire-exposure` as `/logs`, and `deploy/dagster.yaml` read only into a tmpfs `DAGSTER_HOME`.
- `dagster-webserver` and `dagster-daemon`: `deploy/dagster.yaml`, `deploy/workspace.yaml` and `/mnt/data/fire-exposure/dagster`.

Healthchecks: `postgis` runs `pg_isready` every 10 s with 30 retries; `code` runs `dagster api grpc-health-check` on port 4000 every 30 s with a 60 s start period. The webserver and daemon have none and wait for both to be healthy before they start. The compose file refuses to start when `FIRE_EXPOSURE_RELEASE`, `FIRE_EXPOSURE_UID`, `FIRE_EXPOSURE_GID`, `FIRE_EXPOSURE_BIND_ADDR` or `FIRE_EXPOSURE_PG_DATA` is empty.

## Dagster

`deploy/dagster.yaml` sets Postgres storage in the `dagster` database on `postgis`, with the password from `PGPASSWORD`. Runs launch with the default launcher inside the code container. The `QueuedRunCoordinator` allows 2 concurrent runs and 1 run per `dagster/partition` value. Compute logs and artifacts go under `/mnt/data/fire-exposure/dagster`, and telemetry is off. `deploy/workspace.yaml` loads the code location `fire_exposure` from the gRPC server `code:4000`. The definitions are in `src/fire_exposure/orchestration/definitions.py`.

### Assets

| Asset | Partitioning | What it does |
|---|---|---|
| `abs_layers` | none | ABS mesh blocks, Postal Areas and dwelling counts for WA, behind a download size gate. |
| `osm_buildings` | none | OSM buildings for WA, loaded as a new `ref.building` version, behind the size gate. |
| `firms_raw` | daily, from 2020-07-01, UTC | One day of FIRMS bodies landed under the raw tree. |
| `hotspots` | daily | One day of hotspots, replacing each sensor-day slice. Depends on `firms_raw`. |
| `exposure_daily` | daily | One day of exposure by Postal Area and radius. Depends on `hotspots`, `abs_layers` and `osm_buildings`. |
| `static_heat_source` | none | Rebuilds `ref.static_heat_source` from detection history. Run after backfills. |
| `site` | none | Publishes the mart as the static site. |

### Asset checks

Eight asset checks are defined. The six data checks come from `src/fire_exposure/checks.toml`, one query each in `src/fire_exposure/sql/checks/`. A blocking check that fails stops the downstream assets of the run; an advisory check warns.

| Asset | Check | Severity |
|---|---|---|
| `hotspots` | `srid_not_9473` | blocking |
| `hotspots` | `nrt_slice_after_sp_fetch` | advisory |
| `hotspots` | `hotspot_count_above_p99` | advisory |
| `hotspots` | `hotspot_freshness` | not blocking; newest hotspot under 36 hours old |
| `hotspots` | `nrt_overdue` | not blocking; NRT slices older than 7 months that SP now covers |
| `exposure_daily` | `buildings_exposed_above_poa_buildings` | blocking |
| `exposure_daily` | `exposure_change_vs_previous_date` | advisory |
| `exposure_daily` | `low_buildings_per_dwelling` | advisory |

### Jobs

| Job | Selection |
|---|---|
| `daily_assets` | `firms_raw`, `hotspots`, `exposure_daily` and their checks |
| `sp_catchup_assets` | the same three assets, requested by the `sp_catchup` schedule |
| `osm_buildings_job` | `osm_buildings` |
| `heat_mask_job` | `static_heat_source`; no schedule, launched by hand |
| `site_job` | `site` |
| `verify_dea_job` | one op, `verify_dea`; advisory and missed outcomes are warnings, only an unexpected error fails the run |

### Schedules

All cron strings are UTC; each schedule sets `execution_timezone="UTC"`.

| Schedule | Cron | Job | Requests |
|---|---|---|---|
| `daily_refresh` | `17 2 * * *` | `daily_assets` | The five previous UTC dates, oldest first, so late data is picked up. |
| `osm_monthly` | `41 3 3 * *` | `osm_buildings_job` | One OSM refresh with the size threshold raised to 1500 MB. |
| `sp_catchup` | `23 4 * * 0` | `sp_catchup_assets` | Up to 60 of the oldest dates whose NRT slices SP now covers. |
| `verify_dea_weekly` | `13 3 * * 1` | `verify_dea_job` | One DEA verification for the tick date. |

### Sensors

- `run_failure_alert` posts one Discord message for any failed run of any job. See Alerts and publishing.
- `site_after_daily` checks every 300 seconds. It requests one `site_job` run, with run key `site:<tick date>`, once every run of a `daily_refresh` tick has finished. A tick is complete when it has five distinct partitions and none is queued or running. Failed and canceled runs count as finished.

### Observed state

Schedules and sensors ship stopped. Whether each is on lives in the Dagster database on luminosity, not in the repo, so this table records an observed reading with its date. The latest dated reading is the section headed `2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` in `docs/ops-log.md`. This document records observed state and never decides what should be on. A later ops-log section that changes a reading is the source; update the line here to match it.

| Name | Kind | State | Observed | Source |
|---|---|---|---|---|
| `daily_refresh` | schedule | RUNNING | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |
| `osm_monthly` | schedule | RUNNING | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |
| `sp_catchup` | schedule | STOPPED | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |
| `verify_dea_weekly` | schedule | STOPPED | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |
| `run_failure_alert` | sensor | RUNNING | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |
| `site_after_daily` | sensor | RUNNING | 2026-12-08 | [docs/ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded](ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded) |

The read-only re-check runs the Dagster command line inside the daemon container, as recorded in the `2026-11-22 First deploy to luminosity` and `2026-11-22 First full WA load on luminosity` sections of `docs/ops-log.md`:

```
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure'
ssh luminosity 'docker exec fire-exposure-dagster-daemon-1 dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure'
```

## Host timers

`deploy/systemd/` holds ten unit files. `deploy/ship.sh` installs `fire-exposure.service` and `fire-exposure-alert@.service`, and `deploy/backup/install.sh` installs and enables the four timers and their services. The backup, logrotate and restore-test timers use luminosity local time, which was AEDT on 2026-11-22. The off-site timer states UTC. Dagster schedules above are UTC.

| Unit file | Schedule (`OnCalendar`) | What it does |
|---|---|---|
| `fire-exposure.service` | none; starts at boot through user linger | Runs the compose stack with `Restart=on-failure`, `RestartSec=30` and `TimeoutStopSec=120`. |
| `fire-exposure-alert@.service` | none; started by `OnFailure` | Posts a Discord message naming the unit that failed. |
| `fire-exposure-backup.service` | none; started by its timer | Runs `backup.sh`. |
| `fire-exposure-backup.timer` | `*-*-* 02:30:00` local, persistent | Starts the nightly dump. |
| `fire-exposure-logrotate.service` | none; started by its timer | Runs `logrotate` on the log directory. |
| `fire-exposure-logrotate.timer` | `daily` (00:00 local), persistent | Starts log rotation. |
| `fire-exposure-offsite.service` | none; started by its timer | Runs `fire-exposure offsite-sync` in the `code` container through `op run`. |
| `fire-exposure-offsite.timer` | `Sun *-*-* 05:11:00 UTC`, persistent | Starts the weekly off-site copy. |
| `fire-exposure-restore-test.service` | none; started by its timer | Runs `restore-test.sh --notify`. |
| `fire-exposure-restore-test.timer` | `quarterly` (00:00 local on 1 January, April, July and October), persistent | Starts the restore test. |

Every service unit except the alert unit sets `OnFailure=fire-exposure-alert@%n.service`, which starts the alert unit with the failed unit's name. The off-site pair was added in story st-6e43; the `2026-12-08 Off-site sync added, not yet shipped` section of `docs/ops-log.md` records that it had not been installed on luminosity on 2026-12-08.

## Database

PostGIS 17 runs two databases, `dagster` for Dagster's own storage and `exposure` for the pipeline. `exposure` has four schemas. Geometry is stored in EPSG:9473 (ADR 0003). `fire-exposure migrate` applies `src/fire_exposure/sql/migrations/*.sql` in version order and records each in `meta.schema_migrations`, a table the runner itself creates. An applied migration is never edited.

| Schema | Holds |
|---|---|
| `meta` | Operational records: `meta.fetch_log` (one row per landed raw file), `meta.run` (one row per pipeline run), `meta.verify` (weekly DEA comparisons) and the view `meta.verify_latest`. |
| `core` | FIRMS detections: `core.hotspot_slice` (one row per sensor and UTC date, the unit of replacement) and `core.hotspot` (one row per detection). |
| `ref` | Reference data: `ref.abs_edition`, `ref.mesh_block`, `ref.postal_area`, `ref.geometry_repair`, `ref.building_version`, `ref.building`, the view `ref.building_current` and `ref.static_heat_source`. |
| `mart` | Derived exposure: `mart.exposure_computed`, `mart.exposure_daily`, the view `mart.exposure_current`, then `mart.exposure_history_version`, `mart.exposure_history` and the views `mart.exposure_first_reported` and `mart.exposure_latest`. |

`ref.building` is a parent table with `PARTITION BY LIST (version_id)` and no index. The loader creates one child per OSM extract, named `ref.building_v<N>` where N is the `version_id` in `ref.building_version`, builds its GiST index after the bulk insert and sets `row_count` last. Earlier children are kept, so old versions stay queryable. `ref.building_current` shows the newest version whose `row_count` is set. The children are created at run time and are not in any migration.

`mart.exposure_daily` holds one row per date, filter profile, building version, Postal Area and radius. `mart.exposure_current` shows profile `default` under the newest building version computed for each date. The history tables keep each distinct version of a date. `mart.exposure_first_reported` and `mart.exposure_latest` show profile `default` only, with one building version per date (`7301_first_reported_latest_views`). First reported takes the building version of the date's earliest `computed_at` at its lowest version, what was reported on the day. Latest takes the newest building version, ordered as `mart.exposure_current` orders them, at its highest version, the final answer. Both views read `ref.building_version`.

Append-only triggers exist on `mart.exposure_history`, `mart.exposure_history_version`, `meta.fetch_log` and `meta.verify`. The mart pair use the function `mart.exposure_history_refuse()`. The meta pair use `meta.append_only_refuse()`, added by `7201_meta_append_only`. All four refuse UPDATE, DELETE and TRUNCATE, and they fire for a superuser.

Migrations, in order:

| Stem | Adds |
|---|---|
| `0001_base` | PostGIS, the four schemas and SRID 9473. |
| `0801_landing` | `meta.fetch_log`. |
| `1001_hotspot` | `core.hotspot_slice` and `core.hotspot`. |
| `1101_run` | `meta.run`. |
| `1301_abs_reference` | ABS edition, mesh block, Postal Area and geometry repair tables. |
| `1401_building_version` | `ref.building_version`. |
| `1501_building` | `ref.building` and `ref.building_current`. |
| `1601_exposure_mart` | `ref.static_heat_source`, `mart.exposure_computed`, `mart.exposure_daily` and `mart.exposure_current`. |
| `1701_abs_dwellings` | Dwelling columns on `mart.exposure_daily`; replaces `mart.exposure_current` and clears the mart. |
| `1801_exposure_history` | The history tables, their triggers and the two history views. |
| `3001_verify` | `meta.verify` and `meta.verify_latest`. |
| `3801_hotspot_brightness` | Brightness temperature columns on `core.hotspot`. |
| `7201_meta_append_only` | Append-only triggers on `meta.fetch_log` and `meta.verify`. |
| `7301_first_reported_latest_views` | Restricts `mart.exposure_first_reported` and `mart.exposure_latest` to profile `default` and one building version per date. |

## CLI and config

The command line is `fire-exposure`, built by `src/fire_exposure/cli/__init__.py`. Each command is a module in `src/fire_exposure/cli/` with a `register(app)` function, and the package discovers them. `ref` is a group.

| Command | Does |
|---|---|
| `fire-exposure check` | Run the data checks for one UTC date. |
| `fire-exposure demo` | Recreate a database from the Wooroloo fixture and show the exposure. |
| `fire-exposure exposure` | Compute one UTC day of exposure for a filter profile. |
| `fire-exposure fetch` | Fetch one UTC day of FIRMS hotspots and land each body as a new file. |
| `fire-exposure load` | Load the newest landed body of each sensor into its hotspot slice. |
| `fire-exposure hotspots` | Fetch then load one UTC day under one run. |
| `fire-exposure migrate` | Apply every unapplied SQL migration. |
| `fire-exposure offsite-sync` | Copy the raw FIRMS files and the newest dump to the backup bucket; `--dry-run` lists without uploading. |
| `fire-exposure publish` | Write the public site files from the mart to a directory. |
| `fire-exposure sp-catchup` | Replace NRT hotspot slices that SP now covers, then recompute exposure. |
| `fire-exposure verify-dea` | Verify FIRMS VIIRS detections against Digital Earth Australia. |
| `fire-exposure ref build-heat-mask` | Rebuild `ref.static_heat_source` from detection history. |
| `fire-exposure ref fetch-abs` | Estimate the ABS download size, then land and log the files. |
| `fire-exposure ref fetch-osm` | Resolve the latest Australia extract, then land and log its buildings. |
| `fire-exposure ref load-abs` | Load ABS mesh blocks, counts and Postal Areas into `ref`. |
| `fire-exposure ref load-osm` | Load the OSM buildings file into a per-version `ref.building` partition. `--version-id N --extract-date D` registers an unregistered landed file under id N, for a restore. |

Config files, all in `src/fire_exposure/`:

- `areas.toml`: one `[areas.<key>]` table per area. `wa` holds the ABS state code, a bounding box and the sensors, with inclusive `from` and `until` UTC dates (VIIRS_SNPP ends 2026-11-02). National coverage is a new entry, not a code change.
- `profiles.toml`: the radii (1000, 5000 and 10000 metres), each filter profile (`default` keeps VIIRS confidence n and h, MODIS confidence of 30 percent or more, drops SP types 1 and 3 and applies the static mask), and the `[heat_mask]` thresholds `min_days` 16 and `min_months` 3.
- `checks.toml`: each data check with severity, description and parameters, plus the `[verify.dea]` `min_match_rate` of 0.9.

Environment variable names, by source. Values are never recorded here.

- 1Password through `.env.tpl` (`op run --env-file .env.tpl`): `FIRMS_MAP_KEY`, `POSTGRES_PASSWORD`, `DISCORD_WEBHOOK_URL`, `FIRE_EXPOSURE_BIND_ADDR`, `SITE_AWS_ACCESS_KEY_ID`, `SITE_AWS_SECRET_ACCESS_KEY`, `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY`. These are the eight fields of the item `fire-exposure`.
- Compose literals set in `deploy/compose.yaml` for the `code` service: `FIRE_EXPOSURE_DSN` (no password in the DSN; `PGPASSWORD` supplies it), `FIRE_EXPOSURE_DATA_ROOT`, `FIRE_EXPOSURE_LOG_ROOT`, `FIRE_EXPOSURE_SITE_BUCKET`, `FIRE_EXPOSURE_SITE_DISTRIBUTION_ID`, `FIRE_EXPOSURE_SITE_REGION`, `FIRE_EXPOSURE_BACKUP_BUCKET` and `FIRE_EXPOSURE_BACKUP_REGION`, plus `DAGSTER_HOME`, `HOME` and `PGPASSWORD` for Dagster. The site and backup names are not secrets; the buckets are named in `infra/variables.tf`.
- Compose interpolation from the shell: `FIRE_EXPOSURE_RELEASE`, `FIRE_EXPOSURE_UID` and `FIRE_EXPOSURE_GID` (set by the systemd unit and `deploy/ship.sh`), `FIRE_EXPOSURE_BIND_ADDR`, `POSTGRES_PASSWORD`, the two pairs of AWS key names above, `FIRMS_MAP_KEY`, `DISCORD_WEBHOOK_URL` and `HOME`.
- `host.env`, the untracked file under the login user's `.config/fire-exposure` that systemd and `deploy/ship.sh` load: `FIRE_EXPOSURE_PG_DATA`.
- Image build: `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` are baked into the image by `deploy/ship.sh` and recorded in `meta.run`.
- Tests: `FIRE_EXPOSURE_TEST_DSN` selects the test database. It is read by `tests/conftest.py`, not by the package.
- Backup scripts read `FIRE_EXPOSURE_BACKUP_DIR`, `FIRE_EXPOSURE_BACKUP_DATE`, `FIRE_EXPOSURE_RESTORE_SOURCE_DB` (default `exposure`) and `FIRE_EXPOSURE_RESTORE_SCRATCH` (default `exposure_restore_test`) from the shell; the last two are read by `restore-test.sh` only. These are not Python and are outside the drift test.

`FIRE_EXPOSURE_DSN` is also the `--dsn` default of `fire-exposure migrate`. The FIRMS key never appears in logs, files or commit text.

## Paths

The data root is `FIRE_EXPOSURE_DATA_ROOT`, `/mnt/data/fire-exposure` on luminosity and a directory under the home directory by default. `src/fire_exposure/config.py` defines three trees under it:

- `raw/<dataset>/<as_of>/<file>` with a `.sha256` sidecar: append-only, irreplaceable landings. Datasets are `firms_*` (one per FIRMS source), `abs_*`, `osm_buildings` and `dea_hotspots`. A landed file is never overwritten.
- `interim/`: scratch space, safe to delete (`firms`, `abs` and `osm_buildings` work directories).
- `curated/`: dumps; the backup script writes `curated/pgdump/YYYY-MM-DD.dump` and a `.counts` sidecar.

Dagster keeps compute logs and storage under `dagster/` in the same root. The log root is `FIRE_EXPOSURE_LOG_ROOT`, `/logs` in the container and the login user's `logs/fire-exposure` directory on the host. The logrotate template in `deploy/logrotate/` rotates `*.log` there weekly, keeping 8.

The PostGIS data directory is set by `FIRE_EXPOSURE_PG_DATA` in `host.env`. It has no default, so a lost file stops the stack instead of starting PostGIS on another directory. Since 2026-12-05 it points at the root SSD, not the data disk (`2026-12-05 PostGIS data directory moved to the root SSD` in `docs/ops-log.md`).

Releases live under `projects/fire-exposure` in the login user's home. `deploy/ship.sh` extracts the commit with `git archive` into `releases/<sha>`, builds `fire-exposure:<sha>` there, runs `fire-exposure migrate` with the new image, repoints the symlink `current` at the release, installs the two systemd units, runs `CHECKPOINT` on PostGIS and restarts `fire-exposure.service`. `deploy/backup/install.sh` copies `backup.sh`, `restore-test.sh`, `discord-post.sh`, `prune.py`, `lib.sh`, `row-counts.sql` and `inventory.sql` to `.local/lib/fire-exposure/backup`, writes the logrotate config to `.config/fire-exposure/logrotate.conf` and installs the timer units, so the timers do not depend on `current`.

## Backups

- Nightly dump: `deploy/backup/backup.sh` runs `pg_dump -Fc` inside the `postgis` container for the schemas `meta`, `core` and `mart`. The `ref` schema is not dumped; it is rebuilt from the raw files. It checks the dump with `pg_restore -l`, writes the `.counts` sidecar of exact row counts when no writes landed during the dump, and then prunes.
- Retention: `deploy/backup/prune.py` keeps the newest 14 dumps and the newest remaining dump of each of the 8 newest ISO weeks, with their sidecars.
- Off-site copy: `fire-exposure offsite-sync` copies every file under the `firms_*` raw datasets, the newest dump and its sidecar to a private versioned S3 bucket. It checks presence by key, never overwrites and never deletes. With no dump it syncs the raw files and exits 1, which fires the alert unit. The bucket expires non-current versions after 90 days.
- Restore test: `deploy/backup/restore-test.sh` restores the newest dump into the scratch database `exposure_restore_test`, compares exact row counts with the sidecar, or with the live database under `--live`, tolerates restore errors that mention `ref`, which follow from `ref` not being dumped, compares an inventory of the constraints, views and sequences of `meta`, `core` and `mart` with the source database and fails when an object is missing (it tolerates only the objects that depend on `ref`, and only when the scratch database has no `ref` schema), drops the scratch database and posts the result to Discord with `--notify`.
- Restore from the bucket needs a read credential that the backup uploader does not have; see Hosts.

## Alerts and publishing

Two independent paths post to Discord, and both need `DISCORD_WEBHOOK_URL`.

- `run_failure_alert` (`src/fire_exposure/orchestration/alerts.py`) posts one message per failed Dagster run of any job, naming the job, partition, failed steps and run id, without error text. The webhook URL is masked in logs and failures.
- `fire-exposure-alert@.service` starts through `OnFailure=` when a systemd unit fails, and posts which unit failed on which host. It reads the webhook with `op run`, so it does not depend on the Dagster stack being up.

The `site` asset (`src/fire_exposure/publish/`) reads the mart and writes `index.html`, `status.json`, `status.html`, `data/exposure_latest.csv`, `data/exposure_latest.geojson`, `data/buffers_latest.geojson` and `data/history/YYYY-MM-DD.csv` to a temporary directory. `src/fire_exposure/s3.py` then syncs that tree to the site bucket: it uploads files whose MD5 differs, deletes objects that are no longer in the tree, sets short cache lifetimes on `index.html`, `status.*` and the `*_latest.*` data files, and refuses a tree without `index.html`. It then creates one CloudFront invalidation for `/index.html`, `/status.*` and `/data/*_latest.*`, using the Dagster run id as the caller reference. Only per-postcode aggregates are published (ADR 0004). The site uploader key can write, delete and list in the site bucket and invalidate the distribution, nothing else. The bucket is private; CloudFront reads it through origin access control.

## Infra

`infra/` is Terraform, with the AWS provider pinned and the profile `fire-exposure-tf` in `ap-southeast-2`. Its state is in an S3 state bucket created by `infra/bootstrap`. The bootstrap configuration has local state that is not tracked, so that state exists only on lux. Access keys are created by hand and never enter Terraform state. Resources in `infra/*.tf`:

| Resource | Purpose |
|---|---|
| `aws_s3_bucket.site` | Private bucket holding the static site. |
| `aws_s3_bucket_public_access_block.site` | Blocks every public access path to the site bucket. |
| `aws_s3_bucket_policy.site` | Lets only this CloudFront distribution read the site bucket. |
| `aws_s3_bucket.backup` | Private off-site backup bucket. |
| `aws_s3_bucket_public_access_block.backup` | Blocks public access to the backup bucket. |
| `aws_s3_bucket_versioning.backup` | Keeps old versions of backup objects. |
| `aws_s3_bucket_server_side_encryption_configuration.backup` | AES256 encryption at rest. |
| `aws_s3_bucket_lifecycle_configuration.backup` | Expires non-current versions after 90 days and aborts incomplete uploads after 7. |
| `aws_cloudfront_origin_access_control.this` | Signs CloudFront requests to the private site bucket. |
| `aws_cloudfront_cache_policy.latest` | Short cache lifetime for status and latest exports. |
| `aws_cloudfront_distribution.this` | The public distribution, redirecting http to https. |
| `aws_iam_user.site_uploader` | The site uploader user. |
| `aws_iam_user_policy.site_uploader` | Put, delete and list on the site bucket and create invalidation on the distribution. |
| `aws_iam_user.backup_uploader` | The backup uploader user. |
| `aws_iam_user_policy.backup_uploader` | Put and list on the backup bucket only, so a compromised host cannot erase the copy. |
| `aws_budgets_budget.cost` | Monthly cost guard with email notifications; the address is passed at plan time and never committed. |

`infra/bootstrap/main.tf` adds the state bucket, its versioning, public access block and encryption. Terraform is applied at human step H4; that apply is recorded in the `2026-12-06 H4: S3 and CloudFront applied` section of `docs/ops-log.md`.

## Rules

These are confirmed in `AGENTS.md`, `deploy/ship.sh` or `docs/ops-log.md`.

- No-touch windows on luminosity: never act from 01:50Z to 04:30Z (the daily refresh) or from 15:20Z to 16:10Z (the backup). Ship from 04:30Z to 15:00Z. Read the clock with `date -u` on luminosity.
- Ship only commits that are on main, with `deploy/ship.sh <40-character sha>`. The script refuses a sha that is not an ancestor of main, and `--dry-run` prints the commands without running them.
- Never interrupt a Dagster run and never act with one in progress. Check the run count first.
- A ship or an ops check is a one-shot action: it is done once, recorded in `docs/ops-log.md` and not repeated. Roll back only if the stack is unhealthy, by shipping the previous sha.
- Secrets are named, never written: the FIRMS MAP_KEY, the database password, the webhook URL and the AWS keys appear only as names or `op://` references. Tracked files hold no personal email, no LAN or tailnet address, no absolute home path and no ssh username; `scripts/scan-identity` checks this.
- Reach luminosity with `ssh luminosity` and quote the remote command. The Dagster UI binds the tailnet address, so it is unreachable when Tailscale is down, including through the LAN name `luminosity.local`.
- Never interrupt jobs on susanna, and never modify the archived Bushfire folder or env-health.
- Changes to the standards repo are never committed by a worker; a story writes a patch to `docs/handoffs/`.

## Runbooks

The procedures live in `docs/runbooks/`, and each has the sections When to use, Before you start, Steps, Check it worked, Undo and Last exercised.

- [ship](runbooks/ship.md): Ship a commit on main to luminosity with the ship script.
- [rollback](runbooks/rollback.md): Run an earlier release again when the stack is unhealthy after a ship.
- [restore-local](runbooks/restore-local.md): Check a local dump with the restore test, or restore the live database from it.
- [restore-offsite](runbooks/restore-offsite.md): Download a dump from the off-site bucket and restore it into a scratch database.
- [failed-partition](runbooks/failed-partition.md): Diagnose and repair a failed daily partition.
- [move-data-dir](runbooks/move-data-dir.md): Move the PostGIS data directory to another path or disk.
- [rotate-key](runbooks/rotate-key.md): Rotate an AWS uploader access key or the FIRMS MAP_KEY.
- [alerts](runbooks/alerts.md): Triage a Discord alert and tell the two alert paths apart.
