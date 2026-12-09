# 66 Architecture reference

## What changed

- `docs/architecture.md`: one description of what the repo runs now, in twelve sections: Overview, Hosts, Services, Dagster, Host timers, Database, CLI and config, Paths, Backups, Alerts and publishing, Infra and Rules. It names every compose service, Dagster asset, job, schedule and sensor, systemd unit, migration, table and view, CLI command, environment variable and Terraform resource, and carries the values (memory limits, cron strings, `OnCalendar` values) on the same line as the name.
- `tests/test_architecture_doc.py`: a drift test that reads those eight inventories from the code and fails, naming the item and the section, when the doc leaves one out or gives a different value. A reverse check fails when a backticked unit file, migration stem or `fire-exposure` command in the doc no longer exists. A state check ties each Dagster schedule and sensor to a dated RUNNING or STOPPED line that links a heading in `docs/ops-log.md`. It needs no database. It also pins the em dash rule for the doc and its design, the `AGENTS.md` wording and the headings of this file.
- `docs/plans/2026-12-09-technical-docs-design.md`: the design for this work, copied unchanged from the `feature/technical-docs` worktree, where it was written.
- `AGENTS.md`: the `Status map` section (M0 in progress, M1 to M7 not started) is replaced by a `Current state` section that links `docs/architecture.md`. The Commands line saying `scripts/db-up` is not present until S01 merges is deleted. The Board conventions line "Once S01 lands the test gate runs db-marked tests" now reads "The test gate runs db-marked tests". The Locked decisions list is unchanged.
- No change to `src/`, `deploy/`, `infra/` or any migration. Runbook links are not added; story D2 owns them.

### Where the code disagrees with the 2026-11-20 design

Each item gives the design wording, then the value and path in the code. The design doc is not edited by this story, so each of these is only recorded here and in `docs/architecture.md`, where the code wins.

Services and hosts

1. Code container memory. Design section 4: "code 4 GB and 1.5 CPU". Code: `mem_limit: 6g`, `cpus: 1.5` for `code` in `deploy/compose.yaml`. The other three limits agree (postgis 2g and 1.0, webserver and daemon 512m and 0.5).
2. PostGIS data directory. Design section 4 gives the bind mount from `FIRE_EXPOSURE_PG_DATA` and says it was `/mnt/data/fire-exposure/pg` before st-1950, but not where it points now. Code: `deploy/compose.yaml` takes it from `host.env`, which has no tracked value. Per `docs/ops-log.md`, since 2026-12-05 it is on the root SSD, not the data disk. The design's Backups section still names `/mnt/data/fire-exposure/curated/` for dumps, which is correct, and the data directory is not there.
3. Systemd units. The 2026-12-09 design says, in its Host timers row, "The six systemd units". Code: `deploy/systemd/` holds ten files: the stack service `fire-exposure.service`, the alert template `fire-exposure-alert@.service`, and a service and a timer for each of backup, logrotate, off-site and restore-test (four job services and four timers). That is four timers and six service files. The architecture doc lists all ten.

Modules and Dagster

4. Modules. Design section 4 lists `sources/firms.py`, `sources/osm.py`, `sources/abs.py`, `sources/dea.py`, `landing.py`, `db.py`, `sql/`, `cli/` and `orchestration/`. Code in `src/fire_exposure/` also has `sources/firms_parse.py`, `sources/abs_workbooks.py`, `budget.py`, `catchup.py`, `checks.py` with `checks.toml` and `sql/checks/`, `config.py`, `demo.py`, `exposure.py`, `freshness.py`, `heat_mask.py`, `http.py`, `load/` (`hotspots.py`, `buildings.py`, `abs.py`), `offsite.py`, `publish/`, `runlog.py`, `s3.py`, `source_register.py` and `verify.py`.
5. Jobs. Design section 3 and the `orchestration/` row mention a daily schedule and a "weekly verify job". Code in `src/fire_exposure/orchestration/definitions.py` defines six jobs: `daily_assets`, `sp_catchup_assets`, `osm_buildings_job`, `heat_mask_job`, `site_job` and `verify_dea_job`. The last four are not named by the design as jobs; `heat_mask_job` has no schedule.
6. Sensors. Design section 7: "A Dagster run-failure sensor posts to Discord". Code defines two: `run_failure_alert` in `orchestration/alerts.py` and `site_after_daily` in `definitions.py`, which requests the `site_job` run once a `daily_refresh` tick has finished. `site_after_daily` sets `default_status=STOPPED`; `run_failure_alert` sets none, so it takes Dagster's default of stopped.
7. Publish asset. Design section 4: "A `publish` asset writes a static MapLibre page". Code: the asset is named `site`, in `definitions.py`; `fire-exposure publish` is the CLI command that renders the files and `src/fire_exposure/s3.py` syncs them. The MapLibre script and stylesheet are inserted into `publish/templates/index.html` through placeholders.
8. Asset checks. Design section 7 lists a blocking "header or schema mismatch". Code has two blocking asset checks, `srid_not_9473` and `buildings_exposed_above_poa_buildings`. A bad header is refused at fetch time by `sources/firms_parse.py`, not by an asset check. Code also has `nrt_overdue`, which the design does not mention; it flags NRT slices older than 7 months that SP now covers (`OVERDUE_MONTHS` in `catchup.py`).
9. Check exit codes. Design section 7: `check` exits 3 on a blocking failure and 4 on advisories only, "so the sensor and the weekly job can tell the cases apart". Code: `src/fire_exposure/checks.py` defines 3 and 4 and `cli/check.py` returns them, but the Dagster asset checks call the check runner directly and nothing in `orchestration/` reads the exit codes.
10. SP catch-up size. Design section 5: the weekly schedule "requests every date where a sensor's SP range ... now covers an NRT slice". Code: `sp_catchup` in `definitions.py` requests at most `SP_CATCHUP_MAX_DATES` = 60 of the oldest due dates per tick (`catchup.py`).

Data and loads

11. Same-id conflict rule. The design defines `hotspot_id` as the sha1 of lon and lat (5 dp), minute, instrument and satellite and says nothing about two rows with one id. Code, `load/hotspots.py` rule 5: identical duplicates collapse; for differing rows with the same id, the higher `confidence_pct` wins, then the higher `frp`, then the first seen; each discarded row is counted in `conflicts_resolved` and logged at WARNING.
12. Empty SP over NRT. Design section 5, rule 3: an empty fetch "never replaces a non-empty slice without `--allow-empty`". Code, `load/hotspots.py` rule 3: an empty SP body over an NRT slice is authoritative and replaces it without `allow_empty`; any other empty body over a non-empty slice still needs it.
13. Run kinds. Design section 5: `meta.run` kind "(daily, backfill, verify)". Code, `1101_run.sql`: `CHECK (kind IN ('daily', 'backfill', 'verify', 'manual'))`.
14. Fetch log columns. Design: "dataset, `as_of`, URL with key removed, sha256, bytes". Code, `0801_landing.sql`: those plus `path`, `fetched_at` and `run_id` (text, no foreign key), the URL column being `url_redacted`. `core.hotspot_slice` also has `source`, `loaded_at` and a text `run_id` with no foreign key.
15. History tables. Design: `mart.exposure_history` is "keyed per (date, filter profile, building version)". Code, `1801_exposure_history.sql`: the key adds `version_no`, and a second table `mart.exposure_history_version` holds one row per version (including a version with zero rows). The views `mart.exposure_first_reported` and `mart.exposure_latest` read both.
16. Tables not in the design's table list: `ref.abs_edition`, `ref.geometry_repair`, `mart.exposure_computed`, `mart.exposure_history_version`, `meta.schema_migrations`, and the views `meta.verify_latest`, `ref.building_current`, `mart.exposure_first_reported` and `mart.exposure_latest`. `mart.exposure_current` reads `mart.exposure_computed`, so a newer building version that finds nothing hides the older rows.
17. Source register. Design section 4: `landing.py` does the "`data/SOURCES.md` upsert". Code: `landing.py` does not; `src/fire_exposure/source_register.py` has the upsert, and no module under `src/` imports it; only tests do. No pipeline code writes `data/SOURCES.md`.
18. Download gate. `AGENTS.md`: "Downloads over 500 MB run on luminosity after a byte estimate". Code, `budget.py`: `DEFAULT_THRESHOLD_MB` is 200, and the `osm_monthly` schedule raises it to 1500 in `definitions.py`. Anything over the threshold needs `--yes` or the run config `yes`.

Backups and infra

19. Off-site copy. Design section 7: "A weekly job copies the newest dump and new raw NRT files". Code: a systemd timer, not a Dagster job (`deploy/systemd/fire-exposure-offsite.timer`, `Sun *-*-* 05:11:00 UTC`), runs `fire-exposure offsite-sync`, which copies every file under the `firms_*` raw datasets (NRT and SP), the newest dump and its `.counts` sidecar (`offsite.py`).
20. Dump location. Design: dumps go to `/mnt/data/fire-exposure/curated/`. Code, `deploy/backup/backup.sh` and `offsite.py`: `curated/pgdump/YYYY-MM-DD.dump` under the data root.
21. Terraform. Design section 4: "Terraform is adapted from accu-tracker (OIDC deploy role, US$5 budget)" and "the uploader credential". Code, `infra/*.tf`: no OIDC deploy role; a US$5 monthly budget in `infra/budget.tf`; two IAM users, `aws_iam_user.site_uploader` and `aws_iam_user.backup_uploader`, and a private backup bucket with versioning.
22. Raw landing root. Design: `~/data/fire-exposure/raw/<dataset>/<as_of>/`. Code, `config.py`: that is only the default; on luminosity `FIRE_EXPOSURE_DATA_ROOT` is `/mnt/data/fire-exposure` in `deploy/compose.yaml`.
23. Status map. `AGENTS.md` carried M0 as in progress and M1 to M7 as not started, while the code and `docs/ops-log.md` show the M0 to M6 deliverables in place. The status map is removed; the milestone table in the design stays as the plan.

State that is not in the code

24. Dagster on or off. Schedules and sensors ship stopped (`site_after_daily` sets `default_status=STOPPED` in `definitions.py`, and the others take Dagster's default). Whether each one is on is stored in the Dagster database on luminosity. The RUNNING and STOPPED lines in `docs/architecture.md` are the 2026-12-08 reading recorded in `docs/ops-log.md`, not something the code or the test can check. A later ops-log section that changes a reading is the source; the line in the doc is updated by hand to match it.

## Why

The design is dated 2026-11-20 and the repo has moved a long way in three weeks. A reader who wants to know what runs on luminosity had to piece it together from the design, the walkthroughs and the ops log, and the design had drifted from the code in the ways listed above. `AGENTS.md` still said M0 was in progress.

- **One current-state file.** `docs/architecture.md` states what exists, taken from the code, and where it disagrees with an older document the code wins.
- **A drift test, not a promise.** A doc like this goes stale without notice. The test derives each inventory from the code, so a story that adds a command, timer, table, migration, variable or Terraform resource fails its own gate until the doc names it.
- **Observed state is dated.** The code cannot say whether a schedule is on, so those lines carry a date and link the ops-log heading that recorded them, and the test requires both.
- **The design doc is left alone.** It is the record of the plan. Rewriting it would lose the reasons it gives; the table above is the bridge, and the architecture doc is the reference for the present.

## How to check

The design for this story is a copy of a file in another worktree. Before merge, the copy and the original are identical:

```
cmp docs/plans/2026-12-09-technical-docs-design.md ../feature/technical-docs/docs/plans/2026-12-09-technical-docs-design.md; echo $?
```

Expected: no output from `cmp`, then `0`. Run it from the repo root of this worktree; the path to the original is relative to it.

```
uv run pytest -q tests/test_architecture_doc.py
```

Expected: every test passes, with no failures. The test needs no database.

```
scripts/scan-identity
scripts/scan-identity --history
```

Expected: no output from either.

To see the drift test work, rename `ref.geometry_repair` in the "Database" section of `docs/architecture.md` (it appears once, in the `ref` row) and run the pytest line again. The failure reads `missing table or view ref.geometry_repair (add it to the "Database" section of docs/architecture.md)`. Undo the edit. Most other tables appear two to four times in that section, so renaming a single mention of one of those leaves the test green.

To spot-check a disagreement, for example item 1:

```
grep -n "mem_limit" deploy/compose.yaml
```

Expected: four lines, in the order postgis `2g`, code `6g`, webserver `512m` and daemon `512m`.

The full suite is `uv run pytest -q`. It needs Colima and `scripts/db-up`, and takes about 20 to 25 minutes.

## Likely questions

- **Why is the design doc not corrected?** It records the plan and the reasons at 2026-11-20. Two figures in it were already amended inline after the fact (the Kuma heartbeat and the bind address), so some drift is handled there, but a full rewrite would mix plan with state. The architecture doc and the list above carry the present values.
- **Why does the doc say the RUNNING state is a reading and not a fact?** Because `dagster schedule list` against luminosity is the only source and this story does not contact luminosity. The doc quotes the read-only commands so the reading can be repeated.
- **What happens when a story adds a timer or a command?** `tests/test_architecture_doc.py` fails with a message such as `missing systemd unit fire-exposure-x.timer (add it to the "Host timers" section of docs/architecture.md)`. The story adds the row.
- **Why does the test pair a name with a value on one line?** So a memory limit or cron string cannot be satisfied by an unrelated mention elsewhere. The test also checks that removing the value alone is reported.
- **Why is the unit count in item 3 spelled out?** The 2026-12-09 design says six; the directory holds ten files. The architecture doc lists all ten and the test reads the directory, so the file count cannot drift again unnoticed.
- **Where are the runbooks?** Story D2 adds them and their links in `AGENTS.md` and `docs/architecture.md`. This story adds none.
- **Did any behaviour change?** No. The changes are two docs, one test file, one walkthrough, one design copy and three lines of `AGENTS.md`.
