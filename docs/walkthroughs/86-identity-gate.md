# 86 Identity gate

## What changed

- `scripts/identity-scan.sh`: a byte copy of the standards script. It holds the identity pattern, the ignore list and the excluded lockfiles, and prints one `file:line:match` line per hit.
- `.github/workflows/identity-scan.yml`: a byte copy of the standards workflow template. It runs the scan over the pull request range or the pushed range with full history.
- `.agents/shousper-stories/config.json`: a new `identity` command gate that runs `scripts/identity-scan.sh --branch`. The `defaults` for `feature`, `bug`, `chore`, `task` and `spike` now list `identity` beside `test`, in the order test, identity, lint. The `test` and `lint` gates are unchanged.
- `.pre-commit-config.yaml`: a local `identity-scan` hook that runs the standards copy of the script with `--staged`, excluding board-only commits under stories/. The gitleaks hook is untouched.
- `tests/test_identity_gate.py`: new static guards for the gate, the defaults, the hook, the workflow, the pinned sha256 of the script and the byte equality with the standards copies.
- `tests/test_story_gate_defaults.py`: `EXPECTED_GATES` now expects `test`, `identity` and `lint` for the five story types.

## Why

STANDARDS section 5 asks every story-workflow repo for an `identity` gate, a per-commit `identity-scan` step and a CI job, so a story cannot reach done while its branch adds an address, a home path or an email.

An earlier attempt, commit f60e29c on branch chore/st-1fb0-identity-gate, was never merged. It was written against an older copy of the standards script and before the st-9fcb defaults change, so it was redone against the current standards copy and the current defaults. The old worktree and branch are removed after this merge.

## How to check

```
uv run pytest -q tests/test_identity_gate.py
scripts/identity-scan.sh --branch; echo $?
scripts/identity-scan.sh --all; echo $?
scripts/scan-identity
cmp scripts/identity-scan.sh ~/Documents/standards/scripts/identity-scan.sh
cmp .github/workflows/identity-scan.yml ~/Documents/standards/scripts/ci/identity-scan.workflow.yml
```

Expected: the tests pass, `--branch` exits 0, and `scripts/scan-identity` and both `cmp` commands print nothing.

`--all` exits 1 and reports 152 hits in the existing tree. By category: 114 loopback-address literals, 14 any-address literals, 22 Linux home-prefix paths and 2 angle-bracket placeholders after the macOS users prefix. The 152 matches the count measured at 4e9ae7f. They sit in docs, stories, tests, deploy files and `scripts/db-up`. Follow-up story st-ec2b holds them.

Story st-ec2b changed this count; see [walkthrough 87](87-identity-tree-hits.md).

## Likely questions

- **Why does `--all` report hits while the gate passes?** `--all` scans every tracked file. `--branch` scans only lines added since the merge base with main, so hits already in the tree do not block a story. Clearing them is st-ec2b, which also holds the owner decision on whether to clear or record them.
- **Is the hook active after the merge?** It is already active on lux, including for this story's own commit. pre-commit is installed in the shared git hooks directory, which every worktree uses, so the identity-scan hook runs in every checkout as soon as this config is committed. A fresh clone elsewhere needs `pre-commit install` once. The gate and the CI job do not depend on the hook.
- **Does the hook block the story CLI's board commits?** The CLI commits board files under stories/ without `--no-verify`, and those files already hold loopback and any-address literals (73 hits), so an unexcluded hook would fail a board commit and leave the board edit uncommitted on main. The hook therefore has `exclude: ^stories/`. pre-commit skips the hook when every staged file is excluded, which covers board-only commits. A commit that also stages other files is scanned in full, board lines included. The identity gate and the CI job still scan board lines added on a branch. Whether to keep this exclusion is part of the st-ec2b owner decision.
- **What happens when standards changes the script?** Copy the new script and workflow, then update the pinned sha256 in `tests/test_identity_gate.py` in the same change. The byte-equality test fails on a machine where the standards copy differs from the vendored one.
- **Why is the script vendored?** The CI job runs on a runner with no standards checkout, so the repo needs its own byte-identical copy.
- **Does this change `scripts/scan-identity`?** No. It, its tests and the gitleaks hook stay as they were.
