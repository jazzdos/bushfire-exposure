---
id: st-144d
title: Adopt the STANDARDS section 5 identity gate from the unmerged st-1fb0 branch
type: chore
priority: P2
depends_on: []
touches: [.agents/shousper-stories/config.json, .github/workflows/identity-scan.yml, .pre-commit-config.yaml, AGENTS.md, README.md, docs/walkthroughs/86-identity-gate.md, scripts/identity-scan.sh, tests/test_identity_gate.py, tests/test_story_gate_defaults.py]
exclusive: false
created: 2026-12-17
updated: 2026-12-17
---

## Description

STANDARDS section 5 (Git and identity) requires every story-workflow repo to have: a command gate named identity in .agents/shousper-stories/config.json running scripts/identity-scan.sh --branch, listed beside test in defaults for feature, bug and chore; a per-commit identity-scan step (here a repo: local hook in the existing .pre-commit-config.yaml, entry bash -c with "$HOME/Documents/standards/scripts/identity-scan.sh" --staged); and a GitHub Actions job identity-scan from the template scripts/ci/identity-scan.workflow.yml in the standards repo, which needs a byte-identical copy of the standards script at scripts/identity-scan.sh.

Commit f60e29c on branch chore/st-1fb0-identity-gate (worktree .worktrees/chore-identity-gate, 2026-12-10, base ad35e8e) did this, but it was never merged and main has moved on (st-9fcb changed the defaults in config.json since). Bring it onto main: re-copy scripts/identity-scan.sh byte for byte from the current standards repo (do not reuse the 2026-12-10 copy), reconcile config.json with the current defaults (task and spike stay covered as st-9fcb set), and keep the existing scripts/scan-identity, its tests and the gitleaks hook unchanged. Read the current STANDARDS section 5 and the template first. Never commit in ~/Documents/standards. Any hits the new scanner reports on the existing tree are recorded in the walkthrough and filed as a story, not fixed here, because --branch only scans added lines. After the merge, remove the old worktree and branch. The walkthrough number is 86.

## Acceptance Criteria

- [ ] scripts/identity-scan.sh is byte-identical to the current standards copy and scripts/identity-scan.sh --all runs from the repo root with its exit code recorded
- [ ] .agents/shousper-stories/config.json defines the identity command gate running scripts/identity-scan.sh --branch and lists it in defaults for feature and bug and chore and task and spike; the test and lint gates are unchanged
- [ ] .pre-commit-config.yaml has the identity-scan local hook as STANDARDS section 5 specifies and .github/workflows/identity-scan.yml follows the standards template
- [ ] A test pins the gate entry and the hook and the workflow job and the byte-identical script; docs/walkthroughs/86-identity-gate.md has the four walkthrough H2 headings
- [ ] uv run pytest -q and the lint gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

# st-144d plan: adopt the STANDARDS section 5 identity gate

Worktree: `.worktrees/st-144d` (branch `story/st-144d`, base 4e9ae7f). Verified against reality:

- `.agents/shousper-stories/config.json` has gates `test` and `lint`, and defaults for feature, bug, chore, task and spike, each `["test","lint"]` (st-9fcb).
- `.pre-commit-config.yaml` holds only the gitleaks-system hook. `.github/workflows/` holds only `test.yml`. There is no `scripts/identity-scan.sh`.
- The old commit f60e29c (branch `chore/st-1fb0-identity-gate`, worktree `.worktrees/chore-identity-gate`) is stale. Its script differs from the current standards copy, and its config predates task and spike. Do not cherry-pick it. Reuse only its pre-commit and workflow shapes, which equal the current standards spec and template.
- Standards sources, read only: `~/Documents/standards/scripts/identity-scan.sh` (sha256 2a062e450751d788134b6e18bf07dd403b21393436a7e6fc0db7ec37a9fa09d3 at plan time), `~/Documents/standards/scripts/ci/identity-scan.workflow.yml`, and STANDARDS.md section 5.
- `tests/test_story_gate_defaults.py::test_type_defaults_to_test_and_lint` hard-codes `EXPECTED_GATES = ("test","lint")` for all five types. It breaks when `identity` is added, so it must be updated in the same change.
- Run from the worktree root, `~/Documents/standards/scripts/identity-scan.sh --all` currently exits 1. It reports about 138 hits: about 114 loopback-address literals, 14 any-address literals, 22 Linux home-prefix paths, and 2 angle-bracket `/Users/` placeholders. They are in docs, stories, tests, deploy files and scripts/db-up. `--branch` exits 0 on the clean branch. These hits are recorded and filed as a story, not fixed.
- The standards scanner flags the literal loopback and any-address strings and the Linux home prefix. Every line this story adds (walkthrough, test, story text) must therefore avoid writing those literals, or `--branch` and CI will flag the story's own diff.

## Steps

1. Copy the script byte for byte: `cp ~/Documents/standards/scripts/identity-scan.sh scripts/identity-scan.sh`, keeping mode 0755. Check `cmp` and `shasum -a 256` against the standards copy. Run `scripts/identity-scan.sh --all` from the repo root and record the exit code (expected 1) and the per-category counts.
2. Copy the template byte for byte: `cp ~/Documents/standards/scripts/ci/identity-scan.workflow.yml .github/workflows/identity-scan.yml`. Do not edit it. Do not SHA-pin its actions. The existing test.yml pinning test reads only test.yml.
3. Edit `.agents/shousper-stories/config.json`.
   - Add gate `"identity": {"kind":"command","run":"scripts/identity-scan.sh --branch"}`. Leave the `test` and `lint` gates untouched.
   - Set defaults for feature, bug, chore, task and spike to `["test","identity","lint"]`.
   - Leave `gateLock` and `budgets` untouched.
4. Edit `.pre-commit-config.yaml`. Keep the gitleaks hook and its comments unchanged. Append a `repo: local` entry with hook id `identity-scan`, name `identity-scan`, `language: system`, `pass_filenames: false`, and `entry: bash -c '"$HOME/Documents/standards/scripts/identity-scan.sh" --staged'`. Add a one-line comment citing STANDARDS section 5. `scripts/scan-identity`, its tests and the gitleaks hook stay untouched.
5. Add `tests/test_identity_gate.py` (TDD: write it first and watch it fail). It uses PyYAML, as `tests/test_ci_config.py` does. Tests:
   - `test_gate_entry_runs_branch_scan`: `gates.identity == {"kind":"command","run":"scripts/identity-scan.sh --branch"}`. Proves the gate exists with the exact command.
   - `test_identity_listed_beside_test_for_every_type`: for feature, bug, chore, task and spike, `defaults[t] == ["test","identity","lint"]`. Proves coverage includes task and spike.
   - `test_test_and_lint_gates_unchanged`: `test.run == "uv run pytest -q"` and `lint.run == "uv run ruff check && uv run ruff format --check && uv run mypy"`. Proves the existing gates are untouched.
   - `test_precommit_has_local_identity_scan_hook`: parse the YAML. Find the `repo: local` entry. Assert the hook id and name are `identity-scan`, `language == "system"`, `pass_filenames is False`, and the `entry` string equals the section 5 text exactly. Also assert the gitleaks-system hook is still present with `pass_filenames False`.
   - `test_workflow_job_follows_template`: parse `.github/workflows/identity-scan.yml`. Assert the workflow name is `identity-scan` and the job `identity-scan` exists. Assert the text contains `scripts/identity-scan.sh --range` and `--commit "$SHA"`. Assert the checkout step has `fetch-depth: 0`.
   - `test_script_is_executable_and_pinned`: the file mode has the owner-execute bit, and its sha256 equals a pinned constant, the sha256 of the copied standards script. The pin works where the standards repo does not exist, such as CI. Its comment says to update the constant whenever the script is re-vendored.
   - `test_script_and_workflow_match_standards_copy`: when `~/Documents/standards/scripts/identity-scan.sh` and `scripts/ci/identity-scan.workflow.yml` exist, assert byte equality (`read_bytes`) with the repo copies. Use `pytest.mark.skipif` on absence so CI passes. Proves byte-identical vendoring.
   - `test_walkthrough_has_required_headings_in_order`: `docs/walkthroughs/86-identity-gate.md` starts with `# 86 Identity gate\n`, contains no em dash, and its `## ` headings equal What changed, Why, How to check, Likely questions, in that order. Same pattern as `tests/test_story_gate_defaults.py`.
   - Keep the test file free of the scanner's trigger literals: no IP-like strings, no Linux home prefix, no email addresses.
6. Update `tests/test_story_gate_defaults.py`: set `EXPECTED_GATES = ("test","identity","lint")`. Rename `test_type_defaults_to_test_and_lint` to `test_type_defaults_to_test_identity_and_lint`. Update the module docstring only if it mentions the gate lists. Everything else is unchanged.
7. The follow-up story for the existing-tree hits is st-ec2b, filed by the orchestrator on 2026-12-17 from the measured counts (152 hits at 4e9ae7f: 114 loopback, 14 any-address, 22 Linux home prefix, 2 macOS placeholders). The walkthrough cites it; no agent runs a story command.
8. Write `docs/walkthroughs/86-identity-gate.md` with the heading `# 86 Identity gate` and the four H2 sections: What changed, Why, How to check, Likely questions.
   - What changed lists the six files: config.json, the pre-commit hook, the workflow, the script copy, the test, and the update to test_story_gate_defaults.
   - Why cites STANDARDS section 5 and says f60e29c was never merged and was redone against the current standards copy and the st-9fcb defaults.
   - How to check lists the commands and the `--all` exit code.
   - Likely questions covers: why `--all` reports hits yet the gate passes (`--branch` scans added lines only); that the hook needs a pre-commit install; that the script must be re-copied when standards changes; and the follow-up story id.
   - Record the exit code and the per-category hit counts from step 1, described in words. Avoid the trigger literals listed above, or `--branch` will flag the walkthrough.
9. Verify: the records and gate tests, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` and `scripts/scan-identity --history` print nothing, `scripts/identity-scan.sh --branch` exits 0, and `cmp` against the standards copies. The build runner runs the full suite once at the end.
10. The orchestrator commits on `story/st-144d` and never in ~/Documents/standards.
11. After the merge the orchestrator removes the stale worktree `.worktrees/chore-identity-gate` and deletes branch `chore/st-1fb0-identity-gate` (unmerged, superseded by this story, so `-D`).

## Implementation Notes

## Questions
