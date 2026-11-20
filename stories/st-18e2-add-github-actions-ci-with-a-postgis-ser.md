---
id: st-18e2
title: Add GitHub Actions CI with a PostGIS service container
type: chore
epic: st-6c8f
priority: P1
depends_on: [st-c012]
touches: [.github/**, tests/test_ci_config.py, docs/walkthroughs/03-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Adapt `~/Documents/swan-wetland-change/.github/workflows/test.yml`: actions pinned to full commit SHAs with a version comment, `permissions: contents: read`, `uv sync --locked`, then the same four commands as the board gates. A PostGIS service container uses the image digest from `scripts/db-up`, trust auth and port 55432, and the job sets `FIRE_EXPOSURE_TEST_DSN`. Live tests stay deselected. No remote exists yet (human step H1), so this story verifies the workflow statically; the first real run follows the first push.

## Acceptance Criteria

- [ ] `actionlint .github/workflows/test.yml` exits 0.
- [ ] Every `uses:` line matches `@[0-9a-f]{40}`.
- [ ] `tests/test_ci_config.py` asserts the service image in the workflow equals the image reference in `scripts/db-up`.
- [ ] The workflow runs `ruff check`, `ruff format --check`, `mypy` and `pytest -q`, each through `uv run`.
- [ ] `docs/walkthroughs/03-ci.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
