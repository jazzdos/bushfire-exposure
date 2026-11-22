# 24b First deploy

## What changed

No code changed. The stack from S24a now runs on luminosity at `ecbd43d`.

What exists there now:

- The release directory `~/projects/fire-exposure/releases/<sha>` and the `current` symlink that points at it.
- The two units in `~/.config/systemd/user`: `fire-exposure.service`, which is enabled, and the `fire-exposure-alert@.service` template.
- Compose project `fire-exposure` with four containers: `postgis`, `code`, `dagster-webserver` and `dagster-daemon`.
- The `exposure` and `dagster` databases, migrated to the 12 migrations at this commit.
- The data, Dagster and log directories, with their numeric owner and mode:
  - `/mnt/data/fire-exposure` is 1000:1000, mode 755.
  - `/mnt/data/fire-exposure/dagster` is 1000:1000, mode 775.
  - `~/logs/fire-exposure` is 1000:1000, mode 775.
  - `/mnt/data/fire-exposure/pg` is 999:1000, mode 700. It changed owner to the container's postgres user on first start.

Tracked outputs are the ops-log entry in `docs/ops-log.md`, the standards patch `docs/handoffs/2026-11-standards-inventory-deploy.patch` and this note. The deploy-checks evidence files live on luminosity, outside the repo.

## Why

**Order.** The deploy ran as: before snapshot, `ship.sh`, `systemctl --user enable --now fire-exposure`, restart test, checks, after snapshot. The two snapshots record every other container's StartedAt, so they show that no other container restarted.

**ship.sh.** It migrates before it switches `current`, and it does not enable the unit. Enabling is a separate step, so the first deploy ran `enable --now` by hand.

**H7.** The data root was created by a root container, because sudo on luminosity needs a password. The story had said not to do this, and Jarrod overrode it on 2026-11-22. accu-tracker's data root was made the same way.

**Bind address (deviation).** The bind address is luminosity's tailnet IPv4. The design doc (Runtime on luminosity) and story st-20e4 chose the LAN address, and the 24a walkthrough says LAN. st-20e4 rejected the tailnet address because a tailnet bind fails when tailscaled is not up at boot. Jarrod set the tailnet value in the `fire-exposure` 1Password item at step H2, and lux reaches luminosity over the tailnet. The boot race is covered only by `Restart=on-failure` retrying every 30 s. The cost is that `luminosity.local` cannot reach the UI when Tailscale is down. This is recorded as a deviation in the st-66d1 story notes, and follow-up story st-592f updates the design doc and the 24a walkthrough. The value lives in the `fire-exposure` item and in no tracked file.

**Kuma.** Jarrod dropped the Kuma monitor, so `KUMA_PUSH_URL` is empty. Story st-d6af removes the Kuma code.

**Schedules and sensors.** They stay stopped until story st-83f8, which runs the first full WA load.

**The ops-log.** It gives counts and results only, because the repo goes public at H6.

**Restart test.** The check script recorded `failed`, and the ops-log says so. The reason is a counting artefact: the script counted one alert unit entry that is a never-started `OnFailure` stub. No alert instance started after the ship (0), the restart took 6 s, `Result=success`, and all four containers were healthy.

## How to check

Run these from the worktree on lux.

Unit state:

```
ssh luminosity 'systemctl --user is-active fire-exposure; systemctl --user is-enabled fire-exposure'
```

Expected: `active` and `enabled`.

Unit file check:

```
ssh luminosity 'systemd-analyze --user verify ~/.config/systemd/user/fire-exposure.service; echo rc=$?'
```

Expected: only `rc=0`.

Compose project status:

```
ssh luminosity 'docker compose ls --all' | awk '$1=="fire-exposure"{print $2}'
```

Expected: `running(4)`.

Webserver:

```
curl -s -o /dev/null -w '%{http_code}\n' http://luminosity:3000/
```

Expected: `200`.

Port 3000 listeners and bind:

```
ssh luminosity "ss -ltnH 'sport = :3000' | wc -l"
ssh luminosity "ss -ltnH 'sport = :3000'" | awk '{print $4}' | grep -cE '^(0\.0\.0\.0|\[::\]|\*):'
```

Expected: `1`, then `0`. One listener, and none on a wildcard address.

Migrations, database against repo:

```
docker -H ssh://luminosity exec fire-exposure-postgis-1 psql -U postgres -d exposure -XAtc "SELECT lpad(version::text, 4, '0') || '_' || name || '.sql' FROM meta.schema_migrations ORDER BY version"
git ls-tree --name-only ecbd43d src/fire_exposure/sql/migrations/ | xargs -n1 basename
```

Expected: both print the same 12 lines. The `docker exec` has no `-T`, because that flag belongs to `docker compose exec` and `docker exec` rejects it.

Other containers did not restart. This compares the before and after files on luminosity and ignores the stack's own containers:

```
ssh luminosity 'cd ~/projects/fire-exposure/deploy-checks && join -j2 <(grep "^startedat " 2026-11-22-before.txt | grep -v "^startedat /fire-exposure-" | sort -k2,2) <(grep "^startedat " 2026-11-22-after.txt | grep -v "^startedat /fire-exposure-" | sort -k2,2) | awk "\$3!=\$5"'
```

Expected: no output. The join pairs 25 containers, and none has a different StartedAt.

The standards patch applies cleanly:

```
T=$(mktemp -d) && git clone -q ~/Documents/standards "$T/s" && git -C "$T/s" apply --check "$PWD/docs/handoffs/2026-11-standards-inventory-deploy.patch"; echo $?
git -C "$T/s" apply --numstat "$PWD/docs/handoffs/2026-11-standards-inventory-deploy.patch"
```

Expected: `0`, then three files listed: `CHANGELOG.md`, `inventory/luminosity.md` and `inventory/projects.md`.

Identity scan:

```
scripts/scan-identity
```

Expected: no output apart from the known hit in the st-445e story file.

## Likely questions

**Why was a root container acceptable for H7?** The data root had to be owned by the login user, and sudo on luminosity needs a password. The container ran with `--network none`, created two directories and exited. The story's rule against it was overridden by Jarrod, and accu-tracker's data root was made the same way.

**Why the tailnet address when the design doc says LAN, and what happens at boot if tailscale is up after docker?** Jarrod put the tailnet address in the vault item at H2, and lux reaches luminosity over the tailnet. st-20e4 chose the LAN address because a tailnet bind fails when tailscaled is late at boot. If the address is not up when the unit starts, `compose up` cannot bind and fails, and `Restart=on-failure` retries every 30 s until it can. When Tailscale is down, `luminosity.local` does not reach the UI, because the port is not published on the LAN address. Follow-up story st-592f updates the design doc.

**How do I roll back?** Run `deploy/ship.sh <older main sha>`. Migrations are forward-only, so a schema change is not undone.

**Did the restart alert fire?** No. Alert instances since the ship are 0. The check script still recorded the restart test as `failed`, because it counted one never-started `OnFailure` stub as an alert unit. The stub has no invocation and no journal lines.

**Will it start at boot?** Yes. Linger is on for the login user, so the user unit starts at boot without a login.

**Why does `docker exec` drop `-T`?** `-T` disables the pseudo-TTY and exists only on `docker compose exec` and `docker compose run`. `docker exec` allocates no TTY unless `-t` is given, so it needs no flag. The AC4 command listed `-T`, and the check ran without it.

**Where is the evidence?** On luminosity in `~/projects/fire-exposure/deploy-checks/`, as `2026-11-22-before.txt`, `-after.txt`, `-checks.txt` and `-summary.txt`.

**Why does pg/ now belong to another uid?** The PostGIS entrypoint chowns its data directory to the container's postgres user on first start, uid 999. The other directories stay with the login user.

**Why are schedules off?** The first full WA load has not run. Story st-83f8 runs it and turns the schedules and sensors on.

**Has the Discord alert been tested end to end?** No. Only the path where a restart raises no alert was exercised.

**Where are Kuma and backups?** Kuma removal is story st-d6af. Backups and log rotation are story st-0be7.
