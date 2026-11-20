---
id: st-536e
title: Add gitleaks pre-commit config and a history scan script
type: chore
epic: st-7a46
priority: P2
depends_on: [st-a950]
touches: [.gitleaks.toml, .pre-commit-config.yaml, docs/walkthroughs/34-secret-scan.md, pyproject.toml, scripts/scan-history, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

STANDARDS section 5 plans gitleaks in pre-commit and a one-off history scan before any repo goes public. Add `.pre-commit-config.yaml` with the gitleaks hook pinned to a release, `.gitleaks.toml` allowlisting only the named test dummy key and the noreply addresses, and `scripts/scan-history`, which runs gitleaks over the full git history (with redaction) and `scripts/scan-identity` (S02, the STANDARDS section 5 scan less the two allowlisted literals), and exits non-zero on any finding. The story files under `stories/` are tracked and hold `127.0.0.1` and `0.0.0.0`, which is why the allowlist exists. gitleaks is installed on lux. Jarrod runs `scripts/scan-history` again just before H6.

## Acceptance Criteria

- [ ] `scripts/scan-history` exits 0 on the current history.
- [ ] In a throwaway clone, committing a file with a fake AWS secret key makes the pre-commit hook fail (shown in the walkthrough).
- [ ] `.gitleaks.toml` has no path-wide or regex-wide exclusions beyond the named fixtures.
- [ ] `docs/walkthroughs/34-secret-scan.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (story/st-536e at e927a30)

- `scripts/scan-identity` exists, already drops exact `127.0.0.1` and `0.0.0.0`, and fails closed. `docs/walkthroughs/` holds 02, 05, 06, 07, 13a, 32 plus README (four `##` headings, no em dashes). No `.pre-commit-config.yaml`, `.gitleaks.toml`, `scripts/scan-history` yet. `pre-commit` is not installed; `go` is not installed; gitleaks 8.30.1 is at /opt/homebrew/bin/gitleaks.
- `gitleaks git` with no `--log-opts` scans all refs (12 commits here: main plus the unmerged story/st-7f84 commit; st-c012 is already inside main). With default rules it reports exactly one finding: `FAKE_KEY = "0123456789abcdef0123456789abcdef"` at `tests/test_http.py:16` (rule generic-api-key, commit 928b0b7). `FAKEKEY0123456789` in story/st-7f84's `tests/test_firms_client.py` is not flagged today.
- An allowlist on `regexTarget = "secret"` with the anchored exact value `^0123456789abcdef0123456789abcdef$` makes the scan exit 0 (verified with a scratch config).
- Upstream `.pre-commit-hooks.yaml` at v8.30.1 offers `gitleaks` (language golang), `gitleaks-docker`, and `gitleaks-system` (language system, entry `gitleaks git --pre-commit --redact --staged --verbose`).

## Decisions

1. Hook choice: `gitleaks-system`, rev `v8.30.1`. Reason: no Go toolchain on lux, and the system hook runs the same binary as `scripts/scan-history`, so the hook and the history scan cannot disagree on rules. Trade-off: the binary version is whatever is on PATH, so `scripts/scan-history` prints the gitleaks version it ran and the walkthrough says to keep it at 8.30.x.
2. Scope: scan-history scans all refs (gitleaks default). Reason: an unmerged story branch becomes public history when merged or pushed with `--all`, so a secret on it must be caught before H6, not after. Cost: dummy keys on unmerged branches are reached, so they are allowlisted by exact value.
3. Allowlist (`.gitleaks.toml`, `[extend] useDefault = true`): only exact anchored values on `regexTarget = "secret"` for `0123456789abcdef0123456789abcdef` (tests/test_http.py) and `FAKEKEY0123456789` (story/st-7f84, precautionary, not flagged today), plus two anchored `regexTarget = "match"` entries for the GitHub noreply form and `noreply@anthropic.com`. No `paths`, no `commits`, no broad regexes.
4. scan-history runs gitleaks (`--redact`, explicit `--config`), then always runs `scripts/scan-identity`, and exits 1 if either fails, 2 if gitleaks is missing. It never writes a report file and never prints a secret.
5. No `pre-commit install` in the worktree or main checkout. The hook is proved only in a throwaway clone under `mktemp -d`, with `PRE_COMMIT_HOME` inside that temp dir, deleted afterwards. Installing it for real is a documented human step.
6. The fake AWS secret is built at runtime from `/dev/urandom` (no literal in any tracked file), so the history scan stays clean without allowlisting it.

## Steps

1. Dependency and hook config (`pyproject.toml`, `uv.lock`, `.pre-commit-config.yaml`). Run `uv add --dev pre-commit`, then set the spec to `"pre-commit>=4.7,<5"` in alphabetical position in the dev group and `uv lock`. Add `.pre-commit-config.yaml` with the gitleaks `gitleaks-system` hook at `v8.30.1` and a comment giving the reason. Proof: `uv run pre-commit validate-config .pre-commit-config.yaml` exits 0; `uv run ruff check && uv run ruff format --check && uv run mypy` and `uv run pytest -q` stay green.
2. `.gitleaks.toml` and `scripts/scan-history`. Proof: `scripts/scan-history` exits 0 on current history; the same gitleaks scan with a scratch config containing only `[extend] useDefault = true` exits 1 with one finding (shows the allowlist is doing real, minimal work); a grep of `.gitleaks.toml` shows no `paths`, `commits` or `stopwords` keys.
3. Throwaway-clone proof plus walkthrough `docs/walkthroughs/34-secret-scan.md`. In a clone: install the hook, a clean commit passes, a commit with a runtime-built fake AWS key pair fails with redacted output and creates no commit, `scripts/scan-history` fails on a clone whose history holds the fake key (committed with `--no-verify`) and its output does not contain the key, and a runtime-built private-address line makes the scan-identity half fail. Record commands and trimmed, ANSI-stripped output in the walkthrough. Re-run `scripts/scan-history`, `scripts/scan-identity`, and all repo gates at the end.

No test files are added (touches forbid it); behaviour is proved by the commands above, recorded in the walkthrough.

## Implementation Notes

- 2026-11-20T06:02:34.779Z: Build notes: the hook was proved only in a throwaway clone; the shared hooks dir and core.hooksPath are untouched. Installing it in the real repo is a human step: run uv run pre-commit install once in the main checkout (it then runs on every commit in every worktree and needs gitleaks on PATH). scan-history scans all refs, so it reaches unmerged story branches; the st-7f84 dummy key FAKEKEY0123456789 is allowlisted by exact value as a precaution. pyproject.toml and uv.lock also change in st-c012's uncommitted work, so expect a lock conflict there.

## Questions
