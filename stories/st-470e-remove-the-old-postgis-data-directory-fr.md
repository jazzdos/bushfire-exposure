---
id: st-470e
title: Remove the old PostGIS data directory from the USB disk
type: chore
priority: P1
complexity: hard
depends_on: []
discovered_from: st-2bfd
touches: [docs/ops-log.md, docs/walkthroughs/55-postgis-data-on-ssd.md, docs/walkthroughs/61-old-pg-dir-removed.md, tests/test_old_pg_dir_records.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---
# Remove the old PostGIS data directory from the USB disk

## Description

Story st-2bfd moved the PostGIS data directory on luminosity from `/mnt/data/fire-exposure/pg` (USB disk) to `/srv/fire-exposure/pg` (root SSD) on 2026-12-05 and left the old copy in place for rollback. Its ops-log entry (`docs/ops-log.md`, "## 2026-12-05 PostGIS data directory moved to the root SSD", subsection "Rollback and removal of the old directory") set the removal condition: one successful `daily_refresh` and one `pg_dump` from the new location, then Jarrod's approval, because removal needs uid 999 or root. Jarrod approved the removal on 2026-12-07 ("delete old data"). The old directory was 999:1000 mode 700, held 2549 files (787,409,578 bytes) and 31 directories, and had been untouched since the clean stop at 2026-12-05 06:00:40Z. After removal the st-2bfd rollback (point host.env back at the old path) no longer exists; recovery is from the nightly `pg_dump`.

## Acceptance Criteria

- [ ] Before removal, the readings show: luminosity clock inside 04:30Z to 15:00Z; 0 Dagster runs in progress (rechecked immediately before the delete); host.env and the PostGIS container mount source both name `/srv/fire-exposure/pg`; no container lists `/mnt/data/fire-exposure/pg` or anything under it as a mount source; at least one SUCCESS `daily_refresh` run started after 2026-12-05 06:03Z; at least one dump file written after the move that `pg_restore --list` reads with exit 0; nothing under the old directory has an mtime after 2026-12-05 06:00:41Z; the old file count and byte total.
- [ ] The old directory is removed without root: a uid 999 container with `--network none` and `--pull never`, the pinned PostGIS image already on luminosity, and only the old directory mounted, deletes its contents; the empty directory itself is removed by the ssh user. Afterwards `/mnt/data/fire-exposure/pg` does not exist and `/mnt/data` free space is recorded before and after.
- [ ] After removal: PostGIS and code healthy, webserver and daemon up, PostGIS mount source unchanged, code location `fire_exposure` LOADED, 0 runs in progress, run counts and schedule and sensor states unchanged from the preflight listing.
- [ ] `docs/ops-log.md` has a new section `## 2026-12-07 Old PostGIS data directory removed from the USB disk` with the readings above, a statement that the 2026-12-05 rollback no longer applies and recovery is from `pg_dump`, and no edit to earlier sections.
- [ ] `docs/walkthroughs/61-old-pg-dir-removed.md` exists with the four walkthrough H2 sections in order, and a test pins the ops-log heading and the walkthrough headings.
- [ ] `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Orchestrator context (2026-12-07, from the worker session)

- Reach the host with `ssh luminosity`. Never act on luminosity from 01:50Z to 04:30Z or from 15:20Z to 16:10Z; act only 04:30Z to 15:00Z by the luminosity clock. Never act with a Dagster run in progress and never interrupt a run. No ship, no service restart, no stop of the stack, no change to host.env, compose, units or timers.
- No root and no root container: root container use was approved only for st-2bfd. If the empty `pg` directory cannot be removed by the ssh user (its parent `/mnt/data/fire-exposure` not writable by that user), stop after the contents are deleted and return needsHumanInput with the parent's owner and mode.
- Delete only `/mnt/data/fire-exposure/pg`. Never touch anything else under `/mnt/data/fire-exposure` (the code container mounts that parent for curated data, dumps and logs) or under `/srv/fire-exposure`. Check the exact path string before running the delete; mount the old directory alone into the uid 999 container and delete with `find <mount> -mindepth 1 -delete`, never `rm -rf` on a host path.
- If any precondition fails (a container mounts the old path, a write after 06:00:41Z, no successful daily run or readable dump since the move), do not delete; return needsHumanInput with the reading.
- Never print or save secrets or any container environment (MAP_KEY, DSN, POSTGRES_PASSWORD, AWS keys). Use `docker inspect` with a format string limited to mounts, health and stop timeout.
- Follow the records pattern of st-2bfd (its ops-log section and walkthrough 55) and the tests that pin them. Do not edit earlier ops-log sections. If walkthrough 55 presents the rollback as available today, add one line there pointing to walkthrough 61.
- Tracked files never hold an IP, a home path, an email, an ssh username or a 12-digit number. No em dashes in prose.
- Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. Colima and the test database are running on lux.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.

## Implementation Plan

# st-470e plan: remove the old PostGIS data directory from the USB disk

## Verified state (planner, read-only, luminosity clock 2026-12-07 07:22Z to 07:40Z)

- Worktree `.worktrees/st-470e` is on `story/st-470e` at main `88f2cce` and is clean. `docs/ops-log.md` ends with `## 2026-12-06 Site publisher shipped and live site confirmed` (875 lines, trailing newline). Walkthroughs run to 60, so 61 is free. `scripts/scan-identity` prints nothing. `tests/test_deploy_config.py` and `tests/test_site_live_records.py` pass (123 tests). The full `uv run pytest -q` takes more than 10 minutes on lux.
- Record pattern: the st-2bfd ops-log section `## 2026-12-05 PostGIS data directory moved to the root SSD` (subsection `### Rollback and removal of the old directory` gives the removal condition). Walkthrough 55 is pinned by `tests/test_deploy_config.py` (headings, needles that include `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg`, and ssh lines that quote the remote command). `tests/test_site_live_records.py` is the newest record-test pattern (heading once, needles, identity safety: no em dash, no 12-digit run, no IP, no `/Users/`, `/home/` or `@`).
- Walkthrough 55, under Likely questions "How do I roll back?", presents the rollback as available today, so it gets one pointer line to walkthrough 61.
- On luminosity:
  - The ssh user is uid 1000:1000. The parent `/mnt/data/fire-exposure` is 1000:1000 mode 755, so the ssh user can `rmdir` the emptied `pg`. It lists curated, dagster, interim, pg and raw.
  - The old `/mnt/data/fire-exposure/pg` is 999:1000 mode 700 with mtime 2026-12-05 06:00:40.35Z, on `/dev/sdb1` ext4. A uid 999 container with a read-only mount read 2549 files, 31 directories, 0 other entries, 787,409,578 bytes, 0 entries newer than 2026-12-05 06:00:41 UTC, and a newest mtime of epoch 1796450440.35.
  - host.env holds exactly `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg`. The PostGIS data mount source is `/srv/fire-exposure/pg`, StopTimeout 60, and PostGIS and code are healthy. The four services have been up for 25 hours. `fire-exposure.service` is active with NRestarts 0.
  - Of the 29 containers (running and stopped), 0 mount the old path. 0 Docker volumes name it.
  - The pinned image `postgis/postgis@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba` is present locally. Its entrypoint is docker-entrypoint.sh. GNU `find -newermt "... UTC"` works in it (tested on lux), and uid 999 is postgres.
  - Dumps written after the move:
    - `2026-12-06.dump`: 30,586,706 bytes, 2026-12-05 15:30:27Z.
    - `2026-12-07.dump`: 30,859,774 bytes, 2026-12-06 15:30:37Z.
  - `pg pg_restore --list` on `2026-12-07.dump` exits 0 with 75 lines and 10 TABLE DATA entries.
  - Dagster, from GraphQL inside the webserver container:
    - 0 runs in progress, 825 runs in total (SUCCESS 466, FAILURE 9, CANCELED 350).
    - Eight SUCCESS `daily_refresh` runs started after 2026-12-05 06:03Z: on 2026-12-06 from 02:17:06Z, and on 2026-12-07 up to 02:20:49Z.
    - Location `fire_exposure` is LOADED.
    - Schedules: `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED. Sensors: `run_failure_alert` and `site_after_daily` RUNNING.
  - `/mnt/data` has 2,146,017,521,664 bytes available. The timers are logrotate at 13:00Z, backup at 15:30Z, and restore-test on 2027-01-01.
- The ops scripts were written and validated by the planner. They are in the gitignored `outputs/st-470e/` folder of the worktree:
  - `pre.sh`, sha256 a196d469793ccd7735727c8e8ef797e6dedbc70c427dcbf91fe22ed4e328cdb4
  - `del.sh`, sha256 11e2ddd155040f2f44fcc4edc843664eaed164eacdd84f44dd0473a9afbc67be
  - `post.sh`, sha256 3e8a554bcbd6e8b7213898e68b46d845de8e1d9ee2abb222ba59170909e9571e
  - `gq.py`, sha256 f9f6830a2afb512d61139647e28958c9c6a4375b64ec61627a247500d68f9136

  `pre.sh`, `post.sh` and `gq.py` ran read-only, and `DRY=1 del.sh` passed every guard at 07:39Z.
- No standards inventory file names the pg path, so no handoff patch is needed.

## Steps

1. **Ops on luminosity (task t1, no tracked edits).**
   - Verify the script checksums and the clock (04:30Z to 15:00Z on luminosity).
   - Run `pre.sh` and `gq.py` and check every precondition:
     - Clock in the window and 0 runs in progress.
     - host.env and the PostGIS mount source both name `/srv/fire-exposure/pg`.
     - 0 containers and 0 volumes reference the old path.
     - At least one SUCCESS `daily_refresh` after 06:03Z.
     - A dump written after the move that `pg_restore --list` reads with exit 0.
     - 0 entries newer than 06:00:41Z.
     - 2549 files, 31 directories and 787,409,578 bytes.
   - Run `DRY=1 del.sh`, then the real `del.sh`. The script rechecks runs in progress immediately before the delete. It deletes the contents with a uid 999 container (`--network none`, `--pull never`, `--read-only`, `--cap-drop ALL`, the pinned image, only the old directory mounted at `/old`, `find /old -mindepth 1 -delete`). The ssh user then runs `rmdir`. Free space is recorded before and after.
   - Run `post.sh` and `gq.py` again and diff them against the preflight.
   - Write the readings to `outputs/st-470e/readings.md`, ending with `REMOVAL: OK`.
   - Any failed precondition means no delete and needsHumanInput.
2. **Red tests (task t2).** New `tests/test_old_pg_dir_records.py`. What each test proves:
   - `test_ops_log_has_the_removal_heading_once_after_the_move`: AC4. The new heading `## 2026-12-07 Old PostGIS data directory removed from the USB disk` exists exactly once, after the 2026-12-05 move section.
   - `test_removal_section_records_the_readings[...]`: AC1 to AC4 content is present. The needles are st-2bfd, both paths, `--network none`, `--pull never`, `-mindepth 1 -delete`, rmdir, daily_refresh, `pg_restore --list`, pg_dump, 2549, 787,409,578, LOADED, "no longer applies" and the Acceptance criteria subsection.
   - `test_removal_section_is_identity_safe`: no em dash, 12-digit number, IP, home path, `@`, AWS key or secret assignment.
   - `test_move_section_keeps_its_rollback_text[...]`: AC4's "no edit to earlier sections". The 2026-12-05 rollback step 1 and "Removal is not part of this story." stay verbatim.
   - `test_walkthrough_has_required_title_and_headings`: AC5. The title `# 61 Old PostGIS data directory removed`, then the four H2 sections in order.
   - `test_walkthrough_references_the_removal[...]`: walkthrough 61 names `docs/ops-log.md`, the old path, pg_dump and walkthrough 55.
   - `test_walkthrough_is_identity_safe` and `test_walkthrough_ssh_lines_quote_the_remote_command`: the same safety rules, plus the ssh quoting convention from walkthrough 55.
   - `test_walkthrough_55_points_to_walkthrough_61`: the one-line pointer exists.
3. **Docs and gates (task t3, after t1 and t2).**
   - Append the ops-log section with Preflight, Removal, After removal, Rollback and recovery, and Acceptance criteria subsections. All values come from the readings.
   - Create `docs/walkthroughs/61-old-pg-dir-removed.md`.
   - Add one bullet to walkthrough 55 under "How do I roll back?".
   - Run the gates:
     - `uv run pytest -q` (over 10 minutes; run it in the background).
     - The lint gate.
     - `scripts/scan-identity` must print nothing.
     - The ops-log diff must be additions only, and walkthrough 55 must have exactly one added line.
   - Record AC6 in the ops-log.

## Stop rules

- Never act from 01:50Z to 04:30Z or from 15:20Z to 16:10Z. Act only from 04:30Z to 15:00Z on the luminosity clock.
- Never act with a run in progress, and never interrupt a run.
- No ship, no restart or stop, and no change to host.env, compose, units or timers.
- No root, no root container and no `rm -rf` on a host path.
- A precondition that fails means no delete and needsHumanInput with the reading. If the contents are deleted but `rmdir` fails, stop and report needsHumanInput with the parent's owner and mode.
- No secrets or container environment are printed or saved.
- Agents do not commit, and board files under `stories/` are not edited.

## Implementation Notes

- 2026-12-07T08:01:19.460Z: lease heartbeat 2026-12-07T08:01Z: work in progress
- 2026-12-07T08:41:19.975Z: lease heartbeat 2026-12-07T08:41Z: work in progress
- 2026-12-07T09:21:20.848Z: lease heartbeat 2026-12-07T09:21Z: work in progress
- 2026-12-07T10:01:21.553Z: lease heartbeat 2026-12-07T10:01Z: work in progress
- 2026-12-07T10:22:57.964Z: Removal done 2026-12-07 07:45:43Z to 07:45:47Z (REMOVAL: OK): all preconditions held, 2549 files and 787,409,578 bytes removed by a uid 999 container, rmdir by the ssh user, no root. Stack and Dagster unchanged after. Build verification: 1316 passed, 1 skipped, 3 deselected; ruff, format, mypy clean; scan-identity clean. Committed on story/st-470e.
