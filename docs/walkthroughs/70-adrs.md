# 70 ADRs 0005 to 0009

## What changed

- Five new files in `docs/decisions/`, each with the same three H2 sections as ADR 0001 (Context, Decision, Consequences) and a dated Status line:
  - `0005-pair-form-exposure-query-over-dissolved-buffer.md`, 2026-11-28.
  - `0006-same-id-hotspot-conflict-rule.md`, 2026-12-07.
  - `0007-postgis-data-on-ssd-path-from-host-config.md`, 2026-12-04.
  - `0008-dagster-webserver-binds-tailnet-only.md`, 2026-11-22.
  - `0009-off-site-copy-scope-and-no-read-credential.md`, 2026-12-08.
- `tests/test_adrs.py`: checks the file names, the three headings, a title line and one dated Status line within the first five lines (no future date), that every relative link in ADRs 0005 to 0009 resolves and that each ops-log link names an existing heading, that ADR 0009 links no st-191c record, no em dash and identity safety for the new files, and the headings of this file. It needs no database.
- This file.
- `tests/test_readme_links.py`: one edit, narrowing the ADR glob in `test_links_to_all_four_adrs` to `000[1-4]-*.md`. `README.md` is not changed here, so the old glob would find nine files and fail. This is a deviation from the story's file list. Story D6 adds the new ADRs to `README.md` and `AGENTS.md` and widens that test again.
- No change to `src/`, `deploy/`, `infra/`, any migration, `AGENTS.md` or `README.md`.

### Where the records disagree with each other or the code

Each item gives the two sources and the ADR's choice. None of the older records is edited.

1. Exposure query form. `docs/research/2026-11-23-exposure-query-plans.md` and walkthrough 20 name the dissolved form the winner, and walkthrough 20 says st-845d switches to it. The 2026-11-28 decision rejected it and kept the pair form; the 2026-11-23 note is marked superseded. ADR 0005 follows the 2026-11-28 note.
2. PostGIS volume and webserver bind. The 2026-11-20 design placed the PostGIS volume at `/mnt/data/fire-exposure/pg` and chose the LAN bind in st-20e4. ADRs 0007 and 0008 follow the later records, which put the data directory on the root SSD via host config and bind the webserver to the tailnet address only.
3. Off-site copy scope. Design section 7 says the off-site job copies the newest dump and new raw NRT files. `src/fire_exposure/offsite.py` copies every `firms_*` raw file (NRT and SP), the newest dump and its `.counts` sidecar. ADR 0009 follows the code.
4. Restore read path. The restore read path in ADR 0009 is stated from the board record of 2026-12-09 for story st-191c. As of 2026-12-09 its ops-log section and walkthrough were not on main, so ADR 0009 links only walkthrough 37, walkthrough 26 and the 2026-12-08 off-site ops-log section. A later amendment can add the st-191c records once they land.

## Why

`AGENTS.md` lists four locked decisions, ADRs 0001 to 0004, and they cover only the original design. Five later decisions lived only in walkthroughs, research notes and the ops log, where a reader has to know which one to open.

- **One ADR per decision, same format.** Each record is findable by file name and has Context, Decision and Consequences, as ADRs 0001 to 0004 do.
- **The Status date is the decision date.** It is taken from the records, not from the day the ADR was written, so the order of the dates is the order in which the project decided things.
- **Each ADR links its records.** A reader can open the walkthrough, research note or ops-log section and check the reasoning.
- **The test pins format and links.** An ADR cannot cite an ops-log heading that was later renamed without the gate failing.

Rejected:

- **One combined ADR.** The five decisions are unequal in size and carry different dates, so a single Status line would be wrong for most of them.
- **Amending ADRs 0001 to 0004.** Their text is the record of the original plan. The new ADRs sit beside them and, where a decision changes the plan, say so.

## How to check

```
uv run pytest -q tests/test_adrs.py tests/test_readme_links.py
```

Expected: every test passes. Neither file needs a database.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: no errors from any of the three.

```
scripts/scan-identity
scripts/scan-identity --history
```

Expected: no output from either.

```
ls docs/decisions
```

Expected: nine files, `0001` to `0009`.

To see the link check work, rename the heading `## 2026-12-05 PostGIS data directory moved to the root SSD` in `docs/ops-log.md` and run the first command again. The failure names ADR 0007 and the old slug in its link. Undo the rename.

The full suite is `uv run pytest -q`. It needs Colima and `scripts/db-up`, and takes about 20 to 25 minutes.

## Likely questions

- **Why do the Status dates differ from the date the ADRs were written?** The Status line records when the decision was made, as the records show it. The writing date is in the commit history. A reader comparing ADRs sees the order in which the decisions were taken.
- **Why is ADR 0005 dated 2026-11-28 and not 2026-12-02?** The 2026-11-28 note is the decision to keep the pair form. The 2026-12-02 amendment to AC4 changed the acceptance test, not the decision.
- **Why does ADR 0009 not link the st-191c records?** As of 2026-12-09 story st-191c was parked and its ops-log section and walkthrough were not on main. The test fails if ADR 0009 links one. The ADR states the 2026-12-09 restore read path in prose, naming the story, and a later amendment can add the links.
- **Why is ADR 0008 dated 2026-11-22 when the design note is 2026-12-04?** The tailnet address was set at step H2 on 2026-11-22 and the first deploy bound to it. The 2026-12-04 record (walkthrough 56) confirms that the webserver keeps that bind, so it confirms the decision and does not make it.
- **Why was `tests/test_readme_links.py` changed?** The test globbed every `0*.md` file under `docs/decisions/` and asserted four. With nine files it would fail while `README.md` links only four. The glob now matches `0001` to `0004`, and story D6 widens it when it adds the links.
- **Why are `AGENTS.md` and `README.md` unchanged?** Story D6 owns both. This story only adds the records.
- **Did any behaviour change?** No. The changes are five ADRs, one test file, one line-range edit in a second test file and this walkthrough.
