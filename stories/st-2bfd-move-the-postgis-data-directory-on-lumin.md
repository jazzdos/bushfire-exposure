---
id: st-2bfd
title: Move the PostGIS data directory on luminosity from the USB disk to the SSD
type: chore
priority: P2
complexity: hard
depends_on: [st-f0bf, st-1950]
touches: [docs/ops-log.md, docs/walkthroughs/55-postgis-data-on-ssd.md, tests/test_deploy_config.py]
exclusive: false
created: 2026-12-04
updated: 2026-12-05
parked_complexity: hard
---

## Description

st-7b54 (docs/research/2026-12-04-postgis-fsync-latency.md) found that the PostGIS data directory on luminosity sits on /mnt/data, a rotational disk behind a USB bridge that media services share, with fdatasync taking 43 to 549 ms per 8 kB write against 0.4 ms on the root SSD. That slows every checkpoint, ship and crash recovery, and the sort spills of the exposure query. The data directory is about 850 MB and the root SSD filesystem had 232 GB free on 2026-12-04. Jarrod approved the move on 2026-12-04. Move the data directory to a new directory on the root SSD filesystem and point the PostGIS bind mount at it. Rules: stop the stack cleanly first (the running compose carries the 60 s stop_grace_period from st-1551) and copy only a cleanly shut down data directory, preserving owner, mode and permissions; keep the old directory on /mnt/data untouched as the rollback path until every check passes, and say in the ops-log how and when it can be removed; never 01:50Z to 04:30Z or 15:20Z to 16:10Z by the luminosity clock, never with a Dagster run in progress, never interrupt a run. If the new directory needs sudo or a human-made directory (human step H7 covers luminosity data dirs), park with the exact commands for Jarrod. The path on luminosity must come from untracked host config (an env value), not from tracked files. Tracked files get no container names or ids, IPs, home paths, ssh usernames or the MAP_KEY. Do not change PostgreSQL settings.

## Acceptance Criteria

- [ ] Before the stop
- [ ] a pg_dump taken that day exists on luminosity and pg_restore --list reads it
- [ ] and row counts of core.hotspot
- [ ] ref.building
- [ ] ref.mesh_block
- [ ] mart.exposure_current and the exposure history table are recorded
- [ ] After the move
- [ ] findmnt on the PostGIS bind-mount source shows the root SSD filesystem
- [ ] the old PostGIS log shows a clean shutdown and the new log has no automatic recovery line
- [ ] After the move
- [ ] the same row counts match the counts taken before the stop
- [ ] all containers are healthy and the code location loads
- [ ] pg_test_fsync on the new filesystem (temporary file outside the data directory
- [ ] removed afterwards) and one manual CHECKPOINT time are recorded and compared with the st-7b54 figures
- [ ] docs/ops-log.md has a dated entry with the readings and the rollback path
- [ ] and docs/walkthroughs/<NN>-postgis-data-on-ssd.md has the H2 sections What changed
- [ ] Why
- [ ] How to check and Likely questions
- [ ] uv run pytest -q and the lint gate pass and scripts/scan-identity adds no line

## Implementation Plan

# st-2bfd plan: move the PostGIS data directory on luminosity to the root SSD

## Verified state (planner, 2026-12-05 05:44Z luminosity clock, read-only)

- Worktree `.worktrees/st-2bfd` on `story/st-2bfd` = main `60e7819609e765b03bb158c07dcd76fd96feb963`. It contains st-1950 (`d87ae8c`). `deploy/ship.sh --dry-run <main sha>` prints 9 commands, and the host.env check comes first.
- `deploy/compose.yaml`: the `x-required` guard `pg-data`, then the PostGIS long-syntax bind `source: ${FIRE_EXPOSURE_PG_DATA}` with `create_host_path: false`, `stop_grace_period: 60s`, and image `postgis/postgis:17-3.5@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba`. This image is already on luminosity, pulled by digest.
- `deploy/systemd/fire-exposure.service` has `EnvironmentFile=%h/.config/fire-exposure/host.env` and `TimeoutStopSec=120`.
- Luminosity runs release `5a11dc5c…`. The four containers are up and PostGIS and code are healthy. `~/.config/fire-exposure/` holds only logrotate.conf, so host.env does not exist yet. `/srv` is 0:0 755 and `/srv/fire-exposure` does not exist. `/mnt/data/fire-exposure/pg` is 999:1000 700. The login user is 1000:1000. Docker is 29.9.0 and Compose is 5.6.0. `findmnt` and `jq` are present.
- Root filesystem: `/dev/mapper/ubuntu--vg-ubuntu--lv`, ext4, 231G free. `lsblk` shows sda3 and sda with ROTA 0. `/mnt/data` is `/dev/sdb1`.
- Timers (AEDT = UTC+11): logrotate runs daily at 00:00 local (13:00Z) and backup daily at 02:30 local (15:30Z). Restore-test next runs 2027-01-01 00:00 local. Dagster `daily_refresh` runs at 02:17Z (UTC) and `osm_monthly` on the 3rd at 03:41Z. The other schedules are stopped.
- The dump `2026-12-05.dump` (30,581,934 bytes) was taken at 2026-12-04T15:30:35Z, which is local date 2026-12-05. backup.sh names dumps by local date, so the local date rolls at 13:00Z.
- The `pg` helper is at `~/.local/lib/fire-exposure/backup/lib.sh`, beside `row-counts.sql`. Host pg_restore is 16, so dumps are read with the container's pg_restore.
- `mart.exposure_current` is a view with no time dependence, and the history table is `mart.exposure_history`.
- Walkthrough number 55 is free (53, 54, 56, 57 and 58 exist). Tests 52, 56 and 58 for heading order are in `tests/test_deploy_config.py`. `scripts/scan-identity` prints nothing now. Colima is running on lux.

## Windows (luminosity clock)

- Never act from 01:50Z to 04:30Z or from 15:20Z to 16:10Z.
- Ship (step 1): 04:30Z to 15:00Z. The next fire-exposure timer must be more than 30 min away and the last one more than 15 min ago.
- Move (step 2): 04:30Z to 12:00Z, with the next timer more than 60 min away. The 12:00Z limit is stricter than the 13:30Z the orchestrator allowed, for two reasons. The 13:00Z logrotate tick must stay clear, and luminosity's local date, which names the AC1 dump, must not roll over during the move.
- fsync and CHECKPOINT (step 3): 04:30Z to 15:00Z, with the same 30/15-minute timer margin.
- A task that finds the clock outside its window changes nothing and says when it may start. No Dagster run may be in progress for any step.

## Steps

1. **Ship main with host.env on the old path** (task t1, ops only, no tracked edits).
   - Preflight: window, release, containers, PostGIS StopTimeout and mount, and Dagster (0 in progress, run counts, location, schedules). Main must contain `d87ae8c` and have no deploy, migration or `.env.tpl` change since `60e7819`.
   - Write `~/.config/fire-exposure/host.env` = `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg`.
   - Start detached followers of the old PostGIS log and its docker events. Then run `deploy/ship.sh <full main sha>` once, in the background.
   - Check the old log shows a clean shutdown (kill sig=2, die exit=0, no SIGKILL or 137) and the new log has no recovery line. All four containers must be healthy or up, the code location LOADED, and schedules and run counts unchanged.
   - Readings go to `scratchpad/st-2bfd/ship-readings.md` with the verdict `SHIP: OK`.
2. **AC1, clean stop, copy, switch, AC2 and AC3** (task t2, ops only).
   - AC1, before the stop:
     - `pg_restore -l` reads the dump named by the local date.
     - Record row counts for `core.hotspot`, `ref.building`, `ref.mesh_block`, `mart.exposure_current` and `mart.exposure_history`, plus every base table in meta, core and mart.
   - Clean stop with `systemctl --user stop fire-exposure.service` while following docker events. The old log must end with "database system is shut down", with exit 0.
   - Create `/srv/fire-exposure` (1000:1000 0755) and `/srv/fire-exposure/pg` (999:1000 0700) with one approved root container (`--network none`, only `/srv` mounted).
   - Copy with one approved container: uid 999:999, no network, source read-only, `cp -a`. Then run `sync -f`.
   - Compare uid 999 read-only manifests of both trees: path, uid, gid, type, mode and size for every path, with directory sizes masked, plus the sha256 of every file.
   - Set host.env to `/srv/fire-exposure/pg` and start the unit.
   - AC2:
     - `findmnt -T /srv/fire-exposure/pg` shows `/` on `/dev/mapper/ubuntu--vg-ubuntu--lv`, ext4, with ROTA 0.
     - `docker inspect` shows the mount source.
     - The new log has no recovery line, and its "was shut down at" time matches the old log's shutdown.
   - AC3: the row counts are identical, the containers are healthy, the code location is LOADED, and schedules and run counts are unchanged.
   - The stop rules and rollback are in the prompt. Readings go to `move-readings.md`, verdict `MOVE: OK`.
3. **AC4: pg_test_fsync and CHECKPOINT on the SSD** (task t3, ops only).
   - Run three runs as in st-7b54 in `/srv/fire-exposure/fsync-test`, outside `pg`, then remove the directory.
   - Time one manual `CHECKPOINT` with psql `\timing` and read its write, sync and total from the log.
   - Compare with the st-7b54 data-volume medians (133,474, 892,002, 50,729, 1,067,351 and 2,912,361 us) and the root control (411, 793, 398, 443 and 851 us). Compare the checkpoint with 24.441 s on 2026-12-02, 1.337 s on 2026-12-04 and the step 1 ship CHECKPOINT.
   - Readings go to `fsync-readings.md`, verdict `FSYNC: OK`.
4. **Docs and tests** (task t4, test first). This step edits tracked files.
   - `tests/test_deploy_config.py`: add the constants `WALKTHROUGH_55`, `OPS_LOG` and `PG_MOVE_HEADING`, and add WALKTHROUGH_55 to `test_docs_name_no_ip_address`. Add three tests:
     - `test_walkthrough_55_has_required_headings_in_order`: proves AC5's walkthrough structure (title, the four H2 sections in order, no em dash).
     - `test_walkthrough_55_names_the_host_value_and_the_rollback`: proves the walkthrough gives both host.env values (new and rollback), the findmnt check, pg_test_fsync, st-7b54 and the ops-log pointer.
     - `test_ops_log_records_the_pg_data_move_and_its_rollback`: proves the dated ops-log entry exists with both paths, the clean-shutdown line, findmnt, pg_test_fsync, CHECKPOINT and Rollback, with no IP and no em dash.
     - Added to `test_docs_name_no_ip_address`: proves walkthrough 55 leaks no IP.
   - `docs/walkthroughs/55-postgis-data-on-ssd.md` has the four H2 sections.
   - Append the `docs/ops-log.md` entry `## <move date> PostGIS data directory moved to the root SSD`. It covers:
     - both restarts and all readings, plus an AC1 to AC6 list;
     - the rollback: set host.env back and restart. Writes since the move are lost unless the data is copied back, and `current` must never be rolled back past st-1950;
     - the condition for removing the old directory: after one successful daily_refresh and one pg_dump from the new location. Removal needs uid 999 or root, so it needs Jarrod's approval and is not in this story.
   - Gates: `scripts/db-up`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`. `scripts/scan-identity` must print nothing. A grep of the changed files must find no container names or ids, IPs, home paths, ssh username or MAP_KEY. No commit, because the orchestrator commits.

## Stop rules (all ops tasks)

- One ship and one move, never retried.
- Stop on any of these: a SIGKILL or exit 137, an automatic recovery line, manifests that differ, row counts that differ, or a stack that is not healthy within 5 min. Before the switch, start the unit on the unchanged old path. After the switch, if the stack is unhealthy, roll back (stop the unit, set host.env to the old path, start it). Report needsHumanInput with the readings.
- The old directory on /mnt/data is never written by this story. The host.env file and `/srv/fire-exposure/pg` stay in place. Temporary files under `~/tmp-2bfd` on luminosity are removed after they are copied to the scratchpad.

## Implementation Notes

- 2026-12-05T03:57:41.388Z: Jarrod's answers, 2026-12-05: (1) approved: create /srv/fire-exposure/pg with a one-off root container through the docker group (sudo is not available without a password since media-server ADR 0010), with owner 1000:1000 mode 0755 on /srv/fire-exposure and owner 999:1000 mode 0700 on pg, as in the park question. (2) approved: copy the cleanly stopped data with a throwaway non-root uid 999 container with no network, then compare owner, group, type, mode and size of every path in both trees. (3) split, option (a): st-1950 makes the bind-mount source a required value read from an untracked host env file and merges first. This story then writes the host env file with the old path, ships main (no behaviour change), takes the AC1 readings, stops the stack cleanly, creates the directory, copies, points the host env file at the new path, starts the stack and checks AC2 to AC6. Time rules unchanged: never 01:50Z to 04:30Z or 15:20Z to 16:10Z, never with a Dagster run in progress.
- 2026-12-05T06:24:04.066Z: Lease heartbeat 1: planner or build-flow still running in this session.
- 2026-12-05T07:04:04.332Z: Lease heartbeat 2: planner or build-flow still running in this session.
- 2026-12-05T07:44:04.537Z: Lease heartbeat 3: planner or build-flow still running in this session.
- 2026-12-05T07:51:21.720Z: Build done and committed as 0902644. PostGIS now runs from /srv/fire-exposure/pg on the root SSD (ext4), stack healthy at 07:51Z. Ship, move and fsync readings all OK: clean SIGINT stop with exit 0, manifests and sha256 identical, row counts unchanged, no recovery. pg_test_fsync medians are within 8% of the st-7b54 root control. CHECKPOINT took 9 ms, down from 1.65 s on the USB disk. The old /mnt/data/fire-exposure/pg is untouched; removing it needs Jarrod's approval after one daily_refresh and one pg_dump from the new path. Running story done.

## Questions

- 2026-12-04T16:18:12.321Z: Two blockers stop this story. I checked both read-only on luminosity between 16:14Z and 16:20Z on 2026-12-04 and changed nothing. Please answer both parts.

1. Creating the directory needs sudo, and the copy needs root or the postgres uid.
- The root SSD filesystem is /dev/mapper/ubuntu--vg-ubuntu--lv (ext4 on /, 232G free). Outside the home directory, nothing on it is writable by the login user (1000:1000): /, /srv, /opt and /var/lib are root:root 0755.
- The current data directory /mnt/data/fire-exposure/pg is 999:1000, mode 0700. uid 999 is postgres in the PostGIS image. It holds 30 directories (999:999, 0700) and 2552 files (999:999, 0600), 836,692,054 bytes in total.
- The login user cannot read that directory and cannot create a directory owned by 999.

The luminosity precedent is /srv/envhealth: a directory under root-owned /srv, owned by the login user. Following it, please run these on luminosity:

```
sudo mkdir -p /srv/fire-exposure/pg
sudo chown 1000:1000 /srv/fire-exposure
sudo chmod 0755 /srv/fire-exposure
sudo chown 999:1000 /srv/fire-exposure/pg
sudo chmod 0700 /srv/fire-exposure/pg
```

You can pick another path instead. It goes only into untracked host config.

With that directory in place, the copy needs no root if it runs as the owner of the data. After the clean stop it would be:

```
docker run --rm --network none --user 999:999 -v /mnt/data/fire-exposure/pg:/src:ro -v /srv/fire-exposure/pg:/dst <pinned PostGIS image> cp -a /src/. /dst/
```

A manifest diff of both trees (owner, group, type, mode and size for each path) would then check the copy. Either approve this non-root uid 999 container for the copy, or say that you will run `sudo cp -a /mnt/data/fire-exposure/pg/. /srv/fire-exposure/pg/` yourself during the stop.

2. The compose change cannot be shipped inside this story.
- deploy/ship.sh exits unless the sha is on main (`git merge-base --is-ancestor "$SHA" main`). Walkthrough 50 already rejected shipping a story branch.
- The merge mode in .agents/shousper-stories/config.json is self, so this branch reaches main only when the story is done. That is after the move the change is meant to enable.

Choose one:
- (a) Split the story (recommended). This story keeps only the tracked change and self-merges:
  - the bind-mount source in deploy/compose.yaml becomes `${FIRE_EXPOSURE_PG_DATA:?...}`, a required value with no default;
  - deploy/ship.sh and deploy/systemd/fire-exposure.service read the value from the untracked ~/.config/fire-exposure/host.env (the directory already holds logrotate.conf);
  - tests go in tests/test_deploy_config.py, and walkthrough 55 describes the change.

  A follow-up ops story then does the move, as st-1551 and st-f0bf did. It writes host.env with the old path and ships main, which changes no behaviour. In the 16:10Z to 00:30Z window it takes the AC1 readings, stops the stack cleanly, copies the data, sets host.env to the new path and starts the stack. It records AC2 to AC5 in docs/ops-log.md and its own walkthrough.
- (b) Keep one story. The orchestrator self-merges the tracked commit to main before the move, then ships main and moves inside this story, with the readings in a second merge.
- (c) Ship the story-branch commit by bypassing the main check. Not recommended.

Why no default for the value: if the host value went missing after the move, a default equal to the old path would start PostGIS on the stale rollback copy without any error. Every write since the move would be lost from the running database. A required value makes every compose call fail loudly instead, which matches the existing x-required guards.

A naming detail for AC1: backup.sh names each dump by luminosity's local date (AEDT). The dump taken at 2026-12-04 15:30:35Z is therefore 2026-12-05.dump, and 2026-12-04.dump was taken on 2026-12-03 at 15:30Z. The AC1 check will use the dump named by luminosity's local date on the day of the move, read with pg_restore --list.
