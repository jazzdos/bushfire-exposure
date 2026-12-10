# 71 README refresh

## What changed

- `README.md`:
  - A new `## Operations` section before `## Decisions` links `docs/architecture.md`, `docs/runbooks/` and `docs/ops-log.md`.
  - The Exposure method and limits section links `docs/method.md`.
  - Decisions lists ADRs 0001 to 0009. It calls the 2026-11-20 design the original plan and names `docs/architecture.md` as the current state.
  - The sensor-mix limit and the Query plan paragraph were corrected (items a and b below).
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: a banner directly under the H1 says the file is the original plan of 2026-11-20 and links `docs/architecture.md`. Nothing else in the file changed, and `tests/test_deploy_config.py`, which reads it, still passes.
- `AGENTS.md`: Locked decisions lists ADRs 0005 to 0009, and the Purpose paragraph points to `docs/architecture.md`.
- `tests/test_readme_links.py`:
  - The expected H2 list has Operations before Decisions.
  - The link test accepts a directory link that holds tracked files, which `docs/runbooks/` needs.
  - The ADR test, narrowed to 0001 to 0004 by story D5 (walkthrough 70), now requires all nine ADRs.
  - New tests cover the Operations links, the method link, the stale lines, the design-doc banner, the `AGENTS.md` ADR list and Purpose pointer, and the headings of this file.
- This file.
- No change to `src/`, `deploy/`, `infra/`, any migration, `docs/architecture.md`, `docs/runbooks/` or `docs/method.md`. No luminosity contact and no pipeline command was run.

### Where the records disagree with each other or the code

Each item gives the two sources and the choice made. The code wins over older prose. None of the older records is edited.

1. Terra MODIS. The README limit said NASA's notice has Terra MODIS observations ceasing on 2026-12-01. `src/fire_exposure/areas.toml` sets a date limit only for VIIRS_SNPP (until 2026-11-02) and none for MODIS. The README now follows the code and the wording in `docs/method.md`. This resolves item 5 of `docs/walkthroughs/69-method.md`.
2. Follow-up st-970e. The README called st-970e a follow-up. It is done (`docs/walkthroughs/54-abs-exposed-sort-spill.md` and `docs/research/2026-12-04-abs-exposed-sort-spill.md`), so the paragraph is now in the past tense and links both records.
3. Schedule, deployment and backups. The README sent readers to ADR 0001 and the design doc for these. It now points to `docs/architecture.md` and `docs/runbooks/`.

### Finding for a separate story

- The `AGENTS.md` Board conventions line "The design doc is the spec" still describes the design doc as the spec. After this story the design doc is labelled the original plan, so the line and the banner say different things. The line is outside this story's file scope and was left alone. A separate story should reword it, for example to say that the design doc is the original plan and `docs/architecture.md` is the current state.

## Why

`README.md` and `AGENTS.md` were written before `docs/architecture.md`, the runbooks, `docs/method.md` and ADRs 0005 to 0009 existed. A reader on the front page did not find any of them. The 2026-11-20 design reads as current but is the original plan, and some of it has since changed.

- **Links from the front page.** The README is the file a new reader opens first, so each later document is linked from it.
- **A banner on the design doc.** The design stays as the record of the original plan, and a reader who opens it is told where the current state is.
- **Tests pin the links.** A removed link, a missing ADR or a dropped banner fails the gate.

Rejected:

- **Rewriting the design doc.** `tests/test_deploy_config.py` reads it, and it is the record of the original plan. A rewrite would lose that record and could break the test.
- **Copying architecture text into the README.** Two copies of the same description would drift. The README links `docs/architecture.md` instead.

## How to check

```
uv run pytest -q tests/test_readme_links.py tests/test_architecture_doc.py tests/test_runbooks.py tests/test_adrs.py tests/test_method_doc.py
```

Expected: every test passes. None of these files needs a database.

```
git diff main -- docs/plans/2026-11-20-bushfire-exposure-design.md
```

Expected: only added lines, directly under the H1.

```
scripts/scan-identity
scripts/scan-identity --history
```

Expected: no output from either.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: no failures and no errors. The full run needs Colima and `scripts/db-up`.

## Likely questions

- **Why a banner and not a rewrite of the design doc?** The design is the record of the original plan, and `tests/test_deploy_config.py` reads it. A banner of two added lines tells the reader where the current state is without changing anything else in the file.
- **Why is `docs/runbooks/` linked as a directory, and how does the test handle it?** The runbooks are several files, and a directory link keeps the README from listing each one. The link test accepts a directory link when the directory holds at least one tracked file, and still fails on a link to a missing path.
- **Why was the ADR test widened here and not in story D5?** Story D5 added ADRs 0005 to 0009 but did not change `README.md`, so a test requiring nine links would have failed. It narrowed the test to 0001 to 0004 and left the widening to this story, which adds the links (see walkthrough 70).
- **Why was the Terra MODIS sentence removed?** `src/fire_exposure/areas.toml` has no date limit for MODIS, so the sentence stated a cut-off the code does not apply. The README now says what the file requests, and `docs/method.md` uses the same wording.
- **Why does `AGENTS.md` have both a Current state section and a Purpose pointer?** Current state describes what the repo runs. The Purpose paragraph names the design doc as the spec of the original plan, and a reader who stops there needs the pointer to the current state. The test checks both.
- **Did any behaviour change?** No. The changes are two documentation files with edits, one banner, one test file and this walkthrough.
