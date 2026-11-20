---
id: st-18e2
title: Add GitHub Actions CI with a PostGIS service container
type: chore
epic: st-6c8f
priority: P1
depends_on: [st-c012]
touches: [.github/workflows/test.yml, docs/walkthroughs/03-ci.md, tests/test_ci_config.py]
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

## Verified facts (checked in the story worktree)

- No `.github/` exists. `scripts/db-up` line 15 is `IMAGE="postgis/postgis:17-3.5@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba"` (its header comment already says CI parses it), publishes `127.0.0.1:55432:5432`, `POSTGRES_HOST_AUTH_METHOD=trust`, tmpfs data, and checks readiness with `pg_isready -h 127.0.0.1 -U postgres`.
- `tests/conftest.py` has `DEFAULT_DSN = "postgresql://postgres@127.0.0.1:55432/postgres"` and reads `FIRE_EXPOSURE_TEST_DSN`. `pyproject.toml` addopts already deselects `live`. mypy `files = ["src"]`; ruff takes its paths from pyproject.
- PyYAML is importable in the dev environment (`uv run python -c 'import yaml'` exits 0) but only transitively, via the `pre-commit` dev dependency. It is not declared directly. pyproject.toml and uv.lock are not in touches, so the test uses `yaml` with a comment saying it comes from pre-commit. Caveat: PyYAML parses the `on:` key as boolean True; the test must not index `on`.
- SHAs re-resolved with `gh api repos/<r>/git/ref/tags/<tag>` (both are lightweight tags, so the object is the commit): actions/checkout v7.0.1 = 3d3c42e5aac5ba805825da76410c181273ba90b1; astral-sh/setup-uv v9.0.0 = c771a70e6277c0a99b617c7a806ffedaca235ff9. These match the reference workflow in swan-wetland-change. (setup-uv v10.3.3 exists, 68559e99cc807c1eb7e9238fd43a15bba460eec2; not used, to stay on the reference's proven pins.) Local uv is 0.9.29, which the workflow pins.
- The story text says no remote exists; that is out of date (github:jazzdos/bushfire-exposure exists, main pushed). The first real run happens when a main containing the workflow is pushed, which is Jarrod's call. This story does not push or trigger anything.

## Steps

1. TDD, test first: create `tests/test_ci_config.py` (task t1). It fails because `.github/workflows/test.yml` does not exist.
   - `test_service_image_matches_db_up`: regex `^IMAGE="([^"]+)"$` (MULTILINE) over `scripts/db-up` equals `jobs.checks.services.postgres.image`. Proves CI and local use the same digest-pinned image.
   - `test_every_uses_is_sha_pinned`: every raw line matching `uses:` also matches `@[0-9a-f]{40}` followed by whitespace or end of line, and there are at least 2. Proves no tag or branch pins.
   - `test_every_uses_has_version_comment`: each `uses:` line is preceded by a comment line containing a `vN.N.N` tag, or has one trailing. Proves the pin is human-readable.
   - `test_quality_commands_run_through_uv_run`: the step `run` values, in order, include `uv sync --locked`, then `uv run --no-sync ruff check`, `uv run --no-sync ruff format --check`, `uv run --no-sync mypy`, `uv run --no-sync pytest -q`, with sync before the four and the four in that order. Proves the same bare commands as the board gates (no path scoping).
   - `test_live_tests_stay_deselected`: no step contains `-m live` and no `secrets.` or `FIRMS` text appears anywhere in the file.
   - `test_permissions_read_only`: top-level `permissions == {"contents": "read"}`.
   - `test_service_port_and_trust_auth`: service env `POSTGRES_HOST_AUTH_METHOD == "trust"`; a `ports` entry maps host 55432 to container 5432; options contain `--health-cmd` with `pg_isready`.
   - `test_dsn_matches_conftest_default`: job `env.FIRE_EXPOSURE_TEST_DSN` equals `DEFAULT_DSN` parsed with a regex from `tests/conftest.py` (do not import conftest).
2. Create `.github/workflows/test.yml` (task t1) to make the tests pass, then run `actionlint .github/workflows/test.yml` (exit 0).
3. Create `docs/walkthroughs/03-ci.md` (task t2) with exactly the four H2 headings, flat factual prose, no em dashes. Do not edit `docs/walkthroughs/README.md`.
4. Verify: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `actionlint`, `scripts/scan-identity`, `scripts/scan-history`. Note that `pytest -q` needs scripts/db-up running for the existing db tests (start it if the DB is down); the new test needs no database.

## Out of scope

No push, no run trigger, no GitHub writes, no edits to pyproject.toml, uv.lock, README, or the swan-wetland-change repo. No commit by implementers.

## Implementation Notes

- 2026-11-20T09:36:40.788Z: Built 2026-11-20 with kit:build-flow (two batches: workflow plus config test, then walkthrough; both reviewed clean). Commit 97c2e52 on story/st-18e2. Evidence: actionlint .github/workflows/test.yml exits 0; both uses: lines pinned to 40-hex SHAs, re-resolved by the orchestrator through gh api git/ref/tags (checkout v7.0.1 3d3c42e5, setup-uv v9.0.0 c771a70e, both lightweight tags pointing at commits); tests/test_ci_config.py 8 passed, including image equals the scripts/db-up IMAGE line; the workflow runs uv sync --locked then uv run --no-sync ruff check, ruff format --check, mypy, pytest -q; 03-ci.md has the four headings and no em dashes; full suite 230 passed (1 live deselected), ruff, format and mypy clean; scan-identity and scan-history exit 0. PyYAML used by the test comes transitively from the pre-commit dev dependency (pyproject.toml not in touches). The workflow has not run on GitHub: the first run follows the next push of main, which is Jarrod's call.

## Questions
