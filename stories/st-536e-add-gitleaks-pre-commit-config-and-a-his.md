---
id: st-536e
title: Add gitleaks pre-commit config and a history scan script
type: chore
epic: st-7a46
priority: P2
depends_on: [st-a950]
touches: [.pre-commit-config.yaml, .gitleaks.toml, scripts/scan-history, pyproject.toml, uv.lock, docs/walkthroughs/34-*]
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

## Implementation Notes

## Questions
