---
id: st-470e
title: Remove the old PostGIS data directory from the USB disk
type: chore
priority: P1
complexity: hard
depends_on: []
discovered_from: st-2bfd
touches: [docs/ops-log.md, docs/walkthroughs/61-old-pg-dir-removed.md]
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
