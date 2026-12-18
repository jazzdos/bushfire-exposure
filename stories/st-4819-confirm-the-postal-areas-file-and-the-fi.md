---
id: st-4819
title: Confirm the postal areas file and the first daily run after the 2026-12-17 ship
type: chore
priority: P2
depends_on: [st-2b0c]
touches: [docs/ops-log.md, docs/walkthroughs/85-first-run-after-ship.md, tests/test_first_run_after_ship_records.py]
exclusive: false
created: 2026-12-17
updated: 2026-12-18
---

## Description

Follow-up to the ship story this depends on. The site is published only by the site_after_daily sensor after the daily_refresh run (02:17Z), and manual site runs are not allowed, so these checks run after the first daily run that follows the ship, inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. This closes the open acceptance criterion 4 of st-3975 and checks the append-only triggers of migration 7201 under a real daily run.

Checks, each once and read-only: the Dagster status and asset checks of the first daily_refresh run on the new release and of the site publish run that followed it; that the run wrote new meta.fetch_log rows (insert only) with no trigger error in the run logs; an HTTPS GET of data/postal_areas.geojson from the public site, recording the HTTP status, the feature count and the property set, against the ref.postal_area row count read on luminosity. Find the public site address from the repo (infra outputs or docs) without writing it into tracked files if it is an account-specific hostname. No manual partition or site run, no CloudFront invalidation, no bucket change. Never print or save secrets or container environment. The walkthrough number is 85.

## Acceptance Criteria

- [ ] The first daily_refresh run after the ship and the site publish run after it are SUCCESS with their asset checks recorded; the run wrote meta.fetch_log rows with no append-only trigger error
- [ ] data/postal_areas.geojson is served on the public site with HTTP 200 and holds one feature per ref.postal_area row with property poa_code_2021 only
- [ ] docs/ops-log.md has one new section with the readings and docs/walkthroughs/85-first-run-after-ship.md has the four walkthrough H2 headings; a records test pins both
- [ ] uv run pytest -q and the lint gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

# st-4819 plan: confirm the postal areas file and the first daily run after the 2026-12-17 ship

Verified in the worktree (.worktrees/st-4819), 2026-12-18 about 04:31Z by the luminosity clock:

- The prerequisite st-2b0c is merged. `docs/ops-log.md` ends with the section `## 2026-12-17 Main shipped with migrations 7201 and 7301`, and its Deviations section says the public site check waits for the first daily run.
- The release on luminosity is `e128a01f261564246f744187a01ea89b57fe6da0`. All four containers have been up for 20 h.
- The clock is inside the 04:30Z to 15:00Z window. A read-only Dagster GraphQL query through the webserver container (`docker exec fire-exposure-dagster-webserver-1 python -c ...` against the webserver's own loopback address on port 3000) already shows the 2026-12-18 tick finished:
  - five `daily_assets` runs tagged `dagster/schedule_name=daily_refresh`, partitions 2026-12-13 to 2026-12-17, all SUCCESS, created about 02:17Z;
  - one `site_job` run, SUCCESS, started about 02:22Z.
  The implementer must re-read all of this and use these values only as expectations.
- The public site address is the CloudFront domain. `infra/outputs.tf` has `distribution_domain`, and the domain itself is already written in `README.md` (the "public site" link). It is account-specific, so read it from README at run time into a shell variable and never write it into any new tracked file.
- Tests for earlier ops records follow the pattern of `tests/test_main_shipped_records.py`, which pins the ops-log heading, section needles, the identity-safety rules and the walkthrough headings. The new test copies that pattern.
- The next walkthrough number is 85. `docs/walkthroughs/85-first-run-after-ship.md` does not exist yet.
- `meta.fetch_log` has columns id, dataset, as_of, url_redacted, path, sha256, bytes, fetched_at and run_id. Migration `7201_meta_append_only` adds the triggers `fetch_log_no_change` and `fetch_log_no_truncate`. They raise `meta.% is append only` on update, delete or truncate.
- `data/postal_areas.geojson` is produced by `src/fire_exposure/publish/render.py` (`postal_areas_geojson`: one feature per `ref.postal_area` row, single property `poa_code_2021`) and uploaded with `Cache-Control: public, max-age=60`.

No code changes are needed. The story adds a records section, a walkthrough and a records test.

## Steps

1. Guard, then take the readings once, read-only. Run each ssh command once.
   1. `ssh luminosity 'date -u'` must read inside 04:30Z to 15:00Z.
   2. A GraphQL runs query must show 0 runs in STARTED, QUEUED, STARTING, NOT_STARTED, MANAGED or CANCELING. If the clock is outside the window or a run is in progress, stop and report. Do not wait in a loop, and do not start any run.
   3. Dagster, via the webserver container with the in-container python/urllib GraphQL pattern. It uses the container's own network and prints only the fields named here, never the environment:
      - the `daily_assets` runs of the first `daily_refresh` tick after 2026-12-17 08:22Z (run ids, partitions, status, start and end times, the `dagster/schedule_name` tag);
      - the `site_job` run after them (id, status, times);
      - for each of those runs, the asset check evaluations. Use `logsForRun`, with `AssetCheckEvaluationEvent` giving check name, success and severity, or the asset checks query. Record per run the number of checks and how many passed, and the names of any that did not;
      - for each run, the count of ERROR-level log events and the count of events whose message contains `append only`. Print counts only, not message text.
   4. Postgres on luminosity, read-only. Use the form from `docs/runbooks/failed-partition.md`: `docker exec -e PGOPTIONS=-cdefault_transaction_read_only=on <postgis container> psql -U postgres -d exposure -Atc "..."`. The queries are:
      - `select count(*), min(fetched_at), max(fetched_at) from meta.fetch_log where fetched_at > '2026-12-17 08:22:20+00'`;
      - the same grouped by dataset, and the count of rows whose `run_id` is one of the daily run ids;
      - `select max(id)`, and the row count before and after the ship if derivable, to show insert only;
      - `select tgname from pg_trigger where tgrelid='meta.fetch_log'::regclass and not tgisinternal`, which must list `fetch_log_no_change` and `fetch_log_no_truncate`;
      - `select count(*) from ref.postal_area`.
   5. Public site. Read the domain from `README.md` into a shell variable, for example `grep -o 'https://[a-z0-9]*\.cloudfront\.net' README.md | head -1`. Then run one `curl -sS -o <scratchpad file> -w '%{http_code}'` on `$SITE/data/postal_areas.geojson`. Parse the saved file with `python3 -I`. Record the HTTP status, the Content-Type, the feature count, the sorted union of property keys across all features, and whether every feature has exactly the key set `{poa_code_2021}`. Compare the feature count with the `ref.postal_area` count, and compare the sorted set of poa codes with `select poa_code_2021 from ref.postal_area` if cheap. Keep the downloaded body in the scratchpad only, never in the repo. Do not record response headers beyond status and Content-Type, because header values can carry request ids. No invalidation, no bucket access, no AWS call.
   6. Never print or save secrets, the container environment, the DSN or the webhook. No manual partition or site run, no CloudFront invalidation, no bucket change.
   7. If a reading fails an acceptance criterion, for example a non-200 status, a count mismatch, an extra property or an append-only error, record it faithfully as Not met. Do not fix it or repeat the call to get a better result. The orchestrator files a follow-up story and its id is cited in the section.

2. Write the ops-log section at the END of `docs/ops-log.md`, after the `## 2026-12-17 Main shipped with migrations 7201 and 7301` section. It is one new section, with the heading `## 2026-12-18 First daily run after the 2026-12-17 ship`. Edit no earlier section. Use the section style of the st-2b0c entry: an intro paragraph, then `###` subsections.
   - Intro paragraph: story st-4819, closes the open acceptance criterion 4 of st-3975, checks the append-only triggers of migration 7201 under a real daily run. Say the readings are read-only, made once, and give the clock time and the window. State that there was no manual partition or site run, no CloudFront invalidation and no bucket change. Times are UTC by the luminosity clock.
   - `### Clock and preflight`: the clock reading and the 0 runs in progress.
   - `### Daily run`: the tick, run ids, partitions, statuses, start and end times, and the asset checks per run (count and passes).
   - `### Site publish run`: id, status, times, checks, and that the `site_after_daily` sensor requested it.
   - `### Fetch log and triggers`: new `meta.fetch_log` rows since the ship (count, first and last `fetched_at`, datasets, rows with the daily run ids), the two triggers present, 0 append-only errors in the run logs (ERROR event counts), and "insert only" stated with the evidence.
   - `### Public site`: HTTP status, feature count, the property set `poa_code_2021`, and the `ref.postal_area` row count with the match or mismatch. Describe the site as "the public CloudFront domain recorded in the README" and never write the domain.
   - `### Deviations and observations`
   - `### Acceptance criteria`: criteria 1 to 4 as Met or Not met, with the evidence. Criterion 4 gets the gate results from step 5.
   - Identity rules for the section and the walkthrough: no em dash, no `@`, no dotted-quad IP at all, loopback included (the st-144d identity gate flags it in added lines), no home path, no 12-digit run that is not part of a longer hex id, no AWS account id, no `X-Amz`, `Signature=` or `AKIA` markers, no `MAP_KEY=`, `PGPASSWORD=`, `POSTGRES_PASSWORD=` or `SECRET_ACCESS_KEY=` strings, and no hostname.

3. Write `docs/walkthroughs/85-first-run-after-ship.md`. The title line is `# 85 First run after the 2026-12-17 ship`. The H2 headings are exactly, in order, `## What changed`, `## Why`, `## How to check` and `## Likely questions`, and there are no other H2s. What changed lists the three files added and the one read-only readings summary. Why gives the reasons: the site is published only by the sensor, so no manual run; the readings are one-shot; closes st-3975 criterion 4. How to check gives `uv run pytest -q tests/test_first_run_after_ship_records.py` plus the gate commands and the read-only luminosity commands. Likely questions covers why the check waited until 04:30Z, why the domain is not recorded, and what Not met would mean. The file must mention `docs/ops-log.md`, `tests/test_first_run_after_ship_records.py` and the new ops-log heading.

4. Write `tests/test_first_run_after_ship_records.py`, copying the structure of `tests/test_main_shipped_records.py` (ROOT, OPS_LOG, `_ops_log_section`, `_assert_identity_safe`, the walkthrough heading check). What each test proves:
   - the new heading appears exactly once and after `## 2026-12-17 Main shipped with migrations 7201 and 7301`, and it is the last section;
   - the section holds each needle. Parametrize the needles over the actual readings: the shipped sha `e128a01f261564246f744187a01ea89b57fe6da0`, the actual run ids, the clock time, the SUCCESS statuses, `fetch_log_no_change`, `fetch_log_no_truncate`, `append only`, `data/postal_areas.geojson`, `poa_code_2021`, `HTTP 200`, the actual feature count and `ref.postal_area` count, the subsection headings and `no manual`;
   - the section is identity safe (the `_assert_identity_safe` copy, plus a check that no `.cloudfront.net` string is present);
   - the walkthrough starts with the title line, has exactly the four H2 headings in order, references `docs/ops-log.md` and `tests/test_first_run_after_ship_records.py`, and is identity safe;
   - the section records a verdict for each of the four acceptance criteria.
   The test pins the values the section really recorded. Do not pin a hoped-for value.

5. Gates, run once:
   - `uv run pytest -q tests/test_first_run_after_ship_records.py tests/test_architecture_doc.py` (the architecture test parses the ops-log slugs);
   - the full suite runs once in the build runner's final verification, and the orchestrator writes its counts into criterion 4;
   - `uv run ruff check && uv run ruff format --check && uv run mypy`;
   - `scripts/scan-identity`, `scripts/scan-identity --history` and `scripts/identity-scan.sh --branch`, all of which must print nothing.
   The orchestrator commits only the three new files and docs/ops-log.md, never the stories/ files, and does not merge or push by hand.

## Implementation Notes

- 2026-12-17T11:00:37.545Z: Claimed 2026-12-17 about 11:05Z. The readings depend on the first daily_refresh run after the 08:22Z ship (scheduled 02:17Z 2026-12-18) and the site publish after it, and luminosity work is allowed only 04:30Z to 15:00Z. Planning and the build start at 04:30Z 2026-12-18; the claim is held with a lease heartbeat until then.

## Questions
