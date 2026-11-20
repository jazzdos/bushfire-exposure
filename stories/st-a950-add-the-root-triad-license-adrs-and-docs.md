---
id: st-a950
title: "Add the root triad, LICENSE, ADRs and docs tree"
type: chore
epic: st-6c8f
priority: P1
depends_on: []
touches: [.gitignore, AGENTS.md, CLAUDE.md, LICENSE, README.md, data/SOURCES.md, docs/decisions/0001-dagster-oss-over-airflow.md, docs/decisions/0002-postgis-plain-sql-no-dbt.md, docs/decisions/0003-epsg-9473-for-storage-and-distance.md, docs/decisions/0004-publish-per-postcode-aggregates-only.md, docs/handoffs/.gitkeep, docs/ops-log.md, docs/research/.gitkeep, docs/walkthroughs/02-project-triad.md, docs/walkthroughs/README.md, scripts/scan-identity, tests/test_scan_identity.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

STANDARDS section 6 requires AGENTS.md, CLAUDE.md and README.md; section 7 sets the ADR format; `~/Documents/standards/pillars/claude-md.md` governs AGENTS.md.

- `CLAUDE.md`: exactly the three header lines (`profile: research-code`, `status: active`, `standards: ~/Documents/standards/STANDARDS.md`), a blank line, then `@AGENTS.md`. Nothing else.
- `AGENTS.md`: purpose, status map (milestones M0 to M7 from design section 9), locked decisions (one line per ADR below), commands (`scripts/db-up`, the four gate commands), and the board conventions from epic E0.
- `README.md`: what, why, how to run so far, and a source licence table (NASA FIRMS, OSM ODbL, ABS CC BY 4.0, DEA Hotspots). S35 finishes it.
- `LICENSE`: MIT, copyright 2026 jazzdos.
- ADRs in `docs/decisions/`, each with Status, Context, Decision, Consequences and dated 2026-11-20: 0001 Dagster OSS over Airflow (design sections 2 and 12, including the Prefect acquisition risk), 0002 PostGIS with plain SQL and no dbt, 0003 EPSG:9473 for storage and distance, 0004 publish per-postcode aggregates only, under ODbL.
- Docs tree: `docs/handoffs/`, `docs/research/` (each with a `.gitkeep`), `docs/walkthroughs/README.md` defining the walkthrough note format, `docs/ops-log.md` with a heading only.
- `.gitignore`: replace `data/` with `data/*` and `!data/SOURCES.md` (swan-wetland-change pattern). Add `data/SOURCES.md` with the header row: dataset, URL (key removed), licence, attribution, crs, retrieved, sha256, redistribute_public.
- `scripts/scan-identity` (bash, `set -euo pipefail`): runs the STANDARDS section 5 command verbatim, then removes output lines whose match is exactly `127.0.0.1` or `0.0.0.0`; exits 1 when anything is left. Nothing else is allowlisted.

## Acceptance Criteria

- [ ] `head -3 CLAUDE.md` prints exactly the three header lines; the file has five lines and line 5 is `@AGENTS.md`.
- [ ] The first line of `LICENSE` is `MIT License`.
- [ ] `docs/decisions/0001-*.md` to `0004-*.md` exist; each contains `Status: accepted, 2026-11-20.` and H2 headings Context, Decision, Consequences.
- [ ] AGENTS.md lists one locked-decision line per ADR, each naming its ADR number.
- [ ] `git check-ignore -q data/raw/x` succeeds and `git check-ignore -q data/SOURCES.md` fails.
- [ ] `scripts/scan-identity` exits 0 and prints nothing.
- [ ] `tests/test_scan_identity.py` commits, in a temporary git repo, one file holding the loopback and any-address literals and one address from the RFC 5737 TEST-NET-1 range; the script prints only the TEST-NET-1 line and exits 1. The test builds every address at runtime by joining octets, so the tracked test file holds no dotted quad.
- [ ] `docs/walkthroughs/02-project-triad.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (.worktrees/st-a950, branch story/st-a950)

- Tracked today: .gitignore, .python-version, pyproject.toml, uv.lock, src/fire_exposure/{__init__.py,py.typed}, tests/test_smoke.py, docs/plans/{design,story-refs}.md, stories/*.md, .agents/shousper-stories/config.json. None of the story's deliverables exist yet (no AGENTS.md, CLAUDE.md, README.md, LICENSE, scripts/, data/, docs/decisions, handoffs, research, walkthroughs, ops-log). No prerequisite is missing; S01 is parked so scripts/db-up does not exist (AGENTS.md lists it as "added by S01").
- .gitignore currently has `data/` under "# STANDARDS section 5"; swan-wetland-change uses `data/*` plus `!data/SOURCES.md`.
- pyproject: pytest addopts `-m 'not live'`, ruff line-length 88 (rules E,F,I,B,UP), mypy strict on `src` only. Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`.
- Ran the STANDARDS section 5 scan on the current tree: the only output is `127.0.0.1` / `0.0.0.0` matches inside stories/*.md, which the new script drops. So the tree can reach "exits 0, prints nothing".
- Two traps found while checking the spec against reality:
  1. The scan only reads `git ls-files`, so new files must be staged (`git add`) before running it, or they are never scanned.
  2. The STANDARDS command contains the regex alternative for a Linux home-directory path. Run over this repo, the script's own text would print a self-match line for that alternative, which breaks "prints nothing". Resolution: keep the command otherwise verbatim and write that one alternative with a one-character class (`hom[e]`), which matches the same strings but not its own text. Record this in a script comment (without writing the literal) and in the walkthrough. No tracked file anywhere (script, tests, docs, ADRs) may contain that literal home-directory path string, an absolute user home path, a dotted quad (other than 127.0.0.1 / 0.0.0.0 allowlisted), or an email-like string (the `noreply@anthropic.com` trailer address is ignored).

## Steps

Batch 1 (disjoint files, can run in parallel):

1. scripts/scan-identity + tests/test_scan_identity.py (TDD: write the test first, see it fail, then the script).
   - Script: bash, `set -euo pipefail`, `cd "$(git rev-parse --show-toplevel)"`, runs the section 5 pipeline, then drops lines ending `:127.0.0.1` or `:0.0.0.0` (exact match field only), prints what is left, exits 1 if anything is left, else 0 silently. `|| true` inside the command substitution so grep's no-match status does not trip `set -e`.
   - Tests (each builds a throwaway git repo in `tmp_path`, `git init`, writes files, `git add`, `git commit` with `-c user.name=t -c user.email=t -c commit.gpgsign=false`, runs `bash <abs path to script>` with cwd = temp repo): (a) clean repo: exit 0, empty stdout; (b) one file with loopback, any-address and TEST-NET-1 (192.0.2.x) lines: stdout is exactly the one TEST-NET-1 `file:line:match` line, exit 1; (c) the loopback address with one extra trailing digit is NOT allowlisted: reported, exit 1. All addresses built at runtime with `".".join((...))` so the test file holds no dotted quad. Proves: the allowlist is exact-match only, exit code and silence contract, and that the script works from any repo root.
2. LICENSE, ADRs, docs tree.
   - LICENSE: standard MIT text, first line `MIT License`, `Copyright (c) 2026 jazzdos`.
   - docs/decisions/0001-dagster-oss-over-airflow.md, 0002-postgis-plain-sql-no-dbt.md, 0003-epsg-9473-for-storage-and-distance.md, 0004-publish-per-postcode-aggregates-only.md. Each: H1 title, line `Status: accepted, 2026-11-20.`, H2 Context, Decision, Consequences. Content from design sections 2, 6, 4 (Publishing), 11, 12. ADR 0003 Consequences notes the stock postgis/postgis:17-3.5 image has no EPSG:9473 row in spatial_ref_sys, so it must be registered before use, approach pending the st-c012 question (do not decide it).
   - docs/handoffs/.gitkeep, docs/research/.gitkeep, docs/ops-log.md (`# Ops log` only), docs/walkthroughs/README.md defining the note format (file `NN-<slug>.md`, NN = board ref number from docs/plans/2026-11-20-story-refs.md; H2 sections What changed, Why, How to check, Likely questions; written by the story's worker before Jarrod merges; plain factual prose).
3. .gitignore and data/SOURCES.md.
   - Replace `data/` with `data/*` then `!data/SOURCES.md`. Add data/SOURCES.md: `# Data sources` heading plus a table with only the header row: dataset | URL (key removed) | licence | attribution | crs | retrieved | sha256 | redistribute_public. Proves AC: `git check-ignore -q data/raw/x` succeeds; `git check-ignore -q data/SOURCES.md` fails.

Batch 2 (needs batch 1 files to exist and be staged):

4. CLAUDE.md (5 lines), AGENTS.md (under 100 lines, one bolded/IMPORTANT emphasis at most, per pillars/claude-md.md), README.md, docs/walkthroughs/02-project-triad.md, then final verification: run every acceptance-criterion check, both gates, and `scripts/scan-identity` with all new files staged.

No commit by workers beyond what the story loop does; stage new files with `git add`. Nothing in ~/Documents/standards is touched.

## Implementation Notes

## Questions
