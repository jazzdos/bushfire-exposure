# 26 Backups

## What changed

- `deploy/backup/backup.sh`: nightly `pg_dump -Fc` of the `exposure` database, schemas meta, core and mart, run inside the postgis container. It writes `YYYY-MM-DD.dump` through a `.tmp` file and renames it only after `pg_restore -l` can read it. It also writes a `YYYY-MM-DD.counts` sidecar of exact row counts, then runs `prune.py`.
- `deploy/backup/restore-test.sh`: restores a dump into scratch database `exposure_restore_test`, compares per-table row counts with the expected ones, prints a table and a PASS or FAIL line, and always drops the scratch database. Options: `--live` (compare against live counts), `--notify` (post the summary to Discord) and an optional dump path.
- `deploy/backup/prune.py`: retention, standard library only.
- `deploy/backup/lib.sh`: `pg`, which runs a command in the postgis container found by its compose labels (project `fire-exposure`, service `postgis`). It needs no compose file, no environment and no working directory, which suits a timer.
- `deploy/backup/row-counts.sql`: one `schema.table count` line per base table.
- `deploy/backup/discord-post.sh`: posts one message to the webhook held in 1Password. It is adapted from the alert unit and never echoes the URL.
- `deploy/backup/install.sh`: copies the scripts to `~/.local/lib/fire-exposure/backup`, writes the logrotate config, installs the units and enables the timers.
- `deploy/systemd/fire-exposure-{backup,restore-test,logrotate}.{service,timer}`: backup daily at 02:30, restore test quarterly, logrotate daily at 00:00. The first two fire `fire-exposure-alert@` on failure.
- `deploy/logrotate/fire-exposure.conf`: weekly, 8 rotations, compressed, `copytruncate`, for `~/logs/fire-exposure/*.log`.
- `tests/test_backup_prune.py`: unit tests for `prune.py`, and shell-level tests of backup and restore against fake `docker` and `pg_*` commands.
- `docs/ops-log.md`: the 2026-11-22 entry with the dump, the restore comparison, and the logrotate dry run.
- `docs/handoffs/2026-11-standards-inventory-backups.patch`: the standards inventory change, for Jarrod to apply (STANDARDS section 11).

## Why

- Scripts are installed to `~/.local/lib/fire-exposure/backup` by `install.sh`. The branch is unmerged and the units must not depend on the `current` release symlink, which moves on every ship. Rejected: pointing the units at `current/deploy/backup`, because a ship would change the backup code under a running timer. After editing `deploy/backup`, re-run `install.sh`. `ship.sh` is not changed. (`discord-post.sh` still reads `.env.tpl` from `current`, as the alert unit does.)
- The container's `pg_dump` is used, not the host's. The host has `/usr/bin/pg_dump` 16.15; the server and the container are 17.5. A 16 client refuses a 17 server. Rejected: installing postgresql-client-17 on the host.
- Dumps cover meta, core and mart only. `ref` is rebuilt from the OSM and ABS extracts, so it is regenerable. Rejected: dumping it. The cost is that restoring mart prints errors for objects that point at `ref`: 3 foreign keys and 1 view. The restore test tolerates error blocks that mention `ref` and fails on any other error, so a real fault is still caught.
- The `.counts` sidecar is taken before and after the dump and kept only when the two agree. The source database keeps moving after the dump, so live counts a day later are a poor yardstick. Rejected: comparing against live counts only. `--live` stays available, and is the fallback when no dump has a sidecar.
- Retention: keep the newest 14 dumps, plus the newest remaining dump of each of the 8 newest ISO weeks. Everything else, with its sidecar, is deleted. Junk names in the directory are ignored. Rejected: a plain age cutoff, which has no weekly tail.
- Each quarterly restore result needs a line in `docs/ops-log.md`. STANDARDS section 9 says restore tests are recorded in the owning repo's ops-log. Take the line from `journalctl --user -u fire-exposure-restore-test` or from the Discord message.
- `restore-test.sh` accepts a dump path so the off-site story st-6e43 can restore a copy fetched from elsewhere with the same script.
- The standards patch is separate. A worker never commits to `~/Documents/standards`.

## How to check

Scoped checks (no database needed):

```
uv run pytest -q tests/test_backup_prune.py
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: the tests pass, ruff and mypy report nothing wrong, and the scan prints only the one known board line from st-445e (parked as st-6527).

On luminosity, install from a checkout that contains `deploy/`:

```
tar -C . -c deploy | ssh luminosity 'd=$(mktemp -d) && tar -x -C "$d" && bash "$d/deploy/backup/install.sh" && rm -rf "$d"'
```

Expected: the last line says `install: scripts in ..., units in ..., timers enabled`.

```
ssh luminosity 'cd ~/.config/systemd/user && systemd-analyze --user verify fire-exposure-backup.* fire-exposure-restore-test.* fire-exposure-logrotate.*'
ssh luminosity 'systemctl --user list-timers | grep fire-exposure'
```

Expected: verify prints nothing. The listing has three timers: logrotate (next 00:00), backup (next 02:30) and restore-test (next 1st of January, April, July or October at 00:00).

```
ssh luminosity 'systemd-analyze calendar quarterly | grep -E "Normalized|Next"'
```

Expected: `*-01,04,07,10-01 00:00:00` and the next elapse.

```
ssh luminosity 'systemctl --user start fire-exposure-backup.service; systemctl --user show fire-exposure-backup.service -p Result'
ssh luminosity 'ls /mnt/data/fire-exposure/curated/pgdump; journalctl --user -u fire-exposure-backup --no-pager | tail -3'
```

Expected: `Result=success`; a `.dump` and a `.counts` for today; a journal line `backup: YYYY-MM-DD.dump, N bytes, 10 tables`. On 2026-11-22 the dump was 32272 bytes.

```
ssh luminosity '~/.local/lib/fire-exposure/backup/restore-test.sh'
ssh luminosity '~/.local/lib/fire-exposure/backup/restore-test.sh --live'
```

Expected: each prints `4 tolerated pg_restore errors mentioning ref`, a table with every row `OK`, and a final `restore-test: PASS ... 10 tables`. The first says `basis sidecar`, the second `basis live`.

```
ssh luminosity 'systemctl --user start fire-exposure-restore-test.service; systemctl --user show fire-exposure-restore-test.service -p Result; journalctl --user -u fire-exposure-restore-test --no-pager | grep PASS'
```

Expected: `Result=success` and one PASS line. This posts one real message to Discord. The script prints the per-table rows and any pg_restore error detail from the main shell, so `journalctl --user -u fire-exposure-restore-test --no-pager` shows them too.

```
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -Atc "select count(*) from pg_database where datname = \$\$exposure_restore_test\$\$"'
```

Expected: `0`, because the scratch database is dropped on exit.

Logrotate:

```
ssh luminosity 'logrotate -d --state "$(mktemp)" ~/.config/fire-exposure/logrotate.conf; echo exit=$?'
```

Expected: `exit=0` and no `error:` line.

Standards patch, from fresh clones of the standards repo:

```
git clone ~/Documents/standards /tmp/s && cd /tmp/s
git apply --check <path to>/docs/handoffs/2026-11-standards-inventory-backups.patch; echo $?
```

Expected: `0`. Apply order when both patches are wanted: first `2026-11-standards-inventory-deploy.patch` with `git am`, then this one with `git am -3`. The `inventory/luminosity.md` hunks merge cleanly; `CHANGELOG.md` conflicts because both patches add the newest entry at the top, so keep both entries, newest first, then `git add CHANGELOG.md && git am --continue`. After both are in, change the `Backups: none yet; the nightly pg_dump is story st-0be7.` line in the deploy patch's fire-exposure stack subsection by hand to point at the new Backups bullet.

## Likely questions

- **Why not `docker compose exec`?** It needs the compose file and the `FIRE_EXPOSURE_*` variables, which a timer lacks. `docker exec` on the container found by its compose labels works with an empty environment and any working directory, and the helper fails if it does not find exactly one container.
- **Is a PASS on empty tables meaningful?** Partly. On 2026-11-22 only `meta.schema_migrations` held rows (12), and 9 tables were empty, so the check proves the structure restores and the migration rows match. It gets stronger as data lands.
- **What if writes land during the dump?** The two count queries differ, the sidecar is omitted and the dump is still kept. `pg_dump` is itself a consistent snapshot. The restore test then prefers the newest dump that has a sidecar, and `--live` is the manual override.
- **Why tolerate `ref` errors instead of dumping `ref`?** `ref` is rebuilt from extracts. Dumping it backs up data that can be regenerated. Any restore error that does not mention `ref` still fails the run.
- **How are old dumps removed?** `prune.py` runs after each good dump. It keeps the newest 14 dumps and the newest remaining dump of each of the 8 newest ISO weeks, and deletes the rest with their sidecars. `--dry-run` lists what it would delete.
- **Where is the off-site copy?** Not here. Dumps live on luminosity's data disk only until story st-6e43.
- **Why is the restore-test unit given a credential?** `--notify` posts to Discord through `discord-post.sh`, which reads the webhook with the 1Password service-account token, passed by `LoadCredential`. The webhook value is never printed.
- **What do I do after a quarterly run?** Add one line to `docs/ops-log.md` with the result and the table count, from the journal or the Discord message.
