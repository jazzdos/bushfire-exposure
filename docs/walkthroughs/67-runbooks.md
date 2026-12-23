# 67 Runbooks

## What changed

- `docs/runbooks/`: eight runbooks, `ship.md`, `rollback.md`, `restore-local.md`, `restore-offsite.md`, `failed-partition.md`, `move-data-dir.md`, `rotate-key.md` and `alerts.md`. Each has the same six H2 sections: When to use, Before you start, Steps, Check it worked, Undo, Last exercised. The facts come from the repo files and `docs/ops-log.md` only.
- Last exercised, after re-reading each file. Four read `not yet exercised`: `rollback.md`, `restore-offsite.md`, `rotate-key.md` and `alerts.md`. Four carry a date and a link to the ops-log section that records the run: `ship.md` 2026-12-07, `restore-local.md` 2026-11-22 (the restore test only, the disaster restore has not been run), `failed-partition.md` 2026-12-08 and `move-data-dir.md` 2026-12-07.
- `tests/test_runbooks.py`: a structure test that needs no database. It asserts that `docs/runbooks/` holds exactly the eight files, that each has the six H2 headings in order under an H1, that Last exercised is either exactly `not yet exercised` or holds a YYYY-MM-DD date and a link to an existing ops-log heading, that every relative link resolves, that each link into the ops log names an existing heading by its GitHub slug, that every `deploy/` or `scripts/` path cited in code exists, that every cited `fire-exposure` command exists, that `ssh luminosity` is always followed by a quoted command, and that the text holds no em dash, no IP other than the IPv4 loopback address, no 12-digit number, no home path and no email. It also asserts that `docs/architecture.md` and `AGENTS.md` link all eight runbooks, that architecture.md has a Runbooks section and that this file has the four walkthrough headings and no banned text. Mutation tests run each rule on a bad sample, built from string fragments so no sample trips the identity scan.
- `docs/architecture.md`: a final `## Runbooks` section after Rules, with one sentence on the six sections and one link and description per runbook.
- `AGENTS.md`: a `## Runbooks` section after Current state, with the same eight links as `docs/runbooks/<file>.md`. The rest of the file is unchanged.
- `tests/test_architecture_doc.py`: `Runbooks` is appended to the `HEADINGS` tuple that pins the H2 headings of `docs/architecture.md` in order.
- This file.
- No luminosity contact: nothing was run on the host. No change to `src/`, `deploy/`, `infra/`, any migration or `README.md`.

### Where the records disagree with each other or the code

Each item gives the sources and the runbook's choice. None of the older records is edited.

1. Rollback. The story and the design say to repoint `current` and restart. Walkthrough 24b says to run `deploy/ship.sh` with an older main sha. The ops-log section `2026-12-08 History rewritten to remove home paths` (heading Releases on luminosity) says repointing alone does not reinstall the units. The code agrees in part: `deploy/systemd/fire-exposure.service` derives the release from the `current` symlink, so repoint plus restart runs the older image but leaves the newer unit files installed. `rollback.md` gives repoint and restart first and the `deploy/ship.sh` path with the post-rewrite id second. Neither has been exercised, so `rollback.md` reads `not yet exercised`.
2. Alert sensors. Walkthrough 22 describes a `kuma_heartbeat` sensor. The code has only `run_failure_alert` and `site_after_daily`. `alerts.md` follows the code.
3. Off-site copy. Walkthrough 26 says the off-site copy does not exist. ADR 0009 and the off-site units show it in the code, but unshipped as of the 2026-12-08 ops-log section. `restore-offsite.md` reads `not yet exercised`, and story D3 updates it later.
4. No-touch windows. Older ops-log entries use narrower windows (02:10Z to 04:00Z). The runbooks use the current rule from `docs/architecture.md`: 01:50Z to 04:30Z and 15:20Z to 16:10Z.
5. Surprise, not fixed. There is no script or recorded procedure for a disaster restore into the live database, and Part B of `restore-local.md` cannot be completed as written. `restore-local.md` derives it from `deploy/backup/restore-test.sh` and the 2026-12-07 Rollback and recovery section, and labels it unexercised. Three gaps follow from the code. The dump holds only the meta, core and mart schemas, so it holds no `ref` schema. The restored `meta.schema_migrations` records `0001` and `1301` to `1601` as applied, so `fire-exposure migrate` skips them and `ref` and its tables are never created, and `fire-exposure ref load-abs` and `fire-exposure ref load-osm` then fail. The `dagster` database (run history) is not in the dump and is lost. Any live restore is blocked until a person decides how `ref` is created. A follow-up story should settle that and script the live restore.
6. Release directory names. The pre-rewrite release directory names on luminosity cannot be shipped by their old ids, because `deploy/ship.sh` requires a sha on main.

## Why

The operating knowledge was spread over walkthroughs and ops-log sections, written as a record of what happened and not as steps to follow. A person who has to ship, roll back or restore at an awkward moment would need to know which section to open and which parts later records had overtaken.

- **One runbook per procedure, one layout.** The six headings put the trigger, the preconditions, the commands, the check, the way back and the evidence in the same place every time.
- **Last exercised states what is proven.** A runbook that was never run says `not yet exercised` and nothing else, so a reader does not take written steps as tested steps.
- **The test pins structure and links.** A runbook cannot cite a script, command or ops-log heading that no longer exists without the gate failing. It does not check that the steps are right; only a run does that.
- **The code wins over older prose.** Where records disagree, the runbook follows the code and the list above says so.

Rejected:

- **Running the procedures on luminosity first.** This story has no host contact. Story D3 (st-d91e) does the safe checks.
- **Editing the older records.** They are history. The disagreements are listed here instead.

## How to check

```
uv run pytest -q tests/test_runbooks.py tests/test_architecture_doc.py
```

Expected: every test passes. Neither file needs a database.

```
scripts/scan-identity
scripts/scan-identity --history
```

Expected: no output from either.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: the full suite passes (it needs Colima and `scripts/db-up`, and is slow), and ruff and mypy report no errors.

To see the link check work, rename the heading `## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` in `docs/ops-log.md` and run the first command again. The tests for `ship.md` and `failed-partition.md`, which link it, name the old slug. Undo the rename.

## Likely questions

- **Why were the runbooks written without touching luminosity?** The story is documentation only and the host has no-touch windows and jobs that must not be interrupted. Story D3 (st-d91e) runs the safe checks and updates Last exercised in `ship.md`, `restore-local.md` and `restore-offsite.md`.
- **Why are four runbooks unexercised?** Rollback, the off-site restore, key rotation and alert triage have no run recorded in the ops log. The runbooks are written from code and records, and the heading says so.
- **Why does the test check ops-log links by heading slug?** A link to a file passes even when the section was renamed. The test builds the GitHub slug of every H2 and H3 in the ops log, with the -1 and -2 suffixes for repeats, and fails a link to a slug that does not exist.
- **Where do I find release directory names after the history rewrite?** The release directories on luminosity keep their old names. The `Releases on luminosity` section of the 2026-12-08 ops-log entry maps old ids to new ones, and the map is the way to find the id on main for a given release.
- **Why does `restore-offsite.md` use a presigned URL over ssh stdin?** ADR 0009 chose option A, with no read credential on luminosity. The backup uploader key can only put and list, so a person with the operator profile on their own machine presigns the download and passes the URL over ssh stdin, and luminosity gets no new key.
- **Did any behaviour change?** No. The changes are eight runbooks, one test file, one heading in a second test file, two linking sections and this walkthrough.
