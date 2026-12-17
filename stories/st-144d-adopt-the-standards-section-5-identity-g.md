---
id: st-144d
title: Adopt the STANDARDS section 5 identity gate from the unmerged st-1fb0 branch
type: chore
priority: P2
depends_on: []
touches: [.agents/shousper-stories/config.json, .github/workflows/identity-scan.yml, .pre-commit-config.yaml, scripts/identity-scan.sh, docs/walkthroughs/86-identity-gate.md, tests/test_identity_gate.py]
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

## Implementation Notes

## Questions
