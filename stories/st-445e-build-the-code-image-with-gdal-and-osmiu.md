---
id: st-445e
title: Build the code image with GDAL and osmium-tool
type: chore
epic: st-06c6
priority: P1
depends_on: [st-b2da]
touches: [.dockerignore, deploy/Dockerfile, docs/walkthroughs/23-image.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

`deploy/Dockerfile`: a Python 3.12 slim Debian base pinned by digest; `gdal-bin` and `osmium-tool` from apt; uv copied from the official uv image pinned by digest; `uv sync --locked --no-dev`; build args `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` set as env vars of the same names (the image has no `.git`, and S11 reads these first); a non-root user; default command `dagster code-server start -m fire_exposure.orchestration.definitions -h 0.0.0.0 -p 4000`. `.dockerignore` excludes `.git`, `.venv`, `.worktrees`, `data`, `outputs` and `tests`. Build on luminosity with `docker -H ssh://luminosity build`, so lux does not pull the base images and packages.

## Acceptance Criteria

- [ ] `docker -H ssh://luminosity build -f deploy/Dockerfile -t fire-exposure:dev .` exits 0.
- [ ] In that image, `ogr2ogr --formats` lists `PostgreSQL`, `OSM` and `ESRI Shapefile` (the drivers S13b and S15 use), `osmium --version` runs and `fire-exposure --help` exits 0.
- [ ] Built with `--build-arg FIRE_EXPOSURE_GIT_SHA=abc`, `docker run --rm <image> printenv FIRE_EXPOSURE_GIT_SHA` prints `abc`.
- [ ] Every `FROM` line and the uv `COPY --from` reference contain `@sha256:`.
- [ ] `docker -H ssh://luminosity run --rm fire-exposure:dev id -u` does not print 0.
- [ ] `docs/walkthroughs/23-image.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified state (worktree .worktrees/st-445e)

- Prerequisite st-b2da is merged: `src/fire_exposure/orchestration/definitions.py` exists, `fire-exposure = "fire_exposure.cli:main"` is in pyproject.toml, `uv.lock` exists, Python is pinned `>=3.12,<3.13`.
- Neither `deploy/` nor `.dockerignore` exists yet; `docs/walkthroughs/23-image.md` does not exist (neighbours are 21-dagster.md, 32-infra.md). No README field in pyproject, so the hatchling build needs only `pyproject.toml` and `src/`.
- `ssh luminosity docker version` works (Docker 29.9, buildx v0.38, linux/amd64). The planner pulled two images on luminosity already (python:3.12-slim-bookworm, ghcr.io/astral-sh/uv:0.13.9/latest); harmless and no other image was touched.
- Verified digests (linux/amd64 host): `python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df` (Python 3.12.16); `ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d` (the tag `0.13.9` and `latest` both resolve to this digest).
- Runtime code resolves resources by `Path(__file__)` (sql, toml, osmconf.ini) and `runlog.REPO_ROOT = parents[2]`, so the project must be an editable install from `/app/src` (uv's default) and `src/` must remain in the image.

## Steps

1. Create `.dockerignore` excluding `.git`, `.venv`, `.worktrees`, `data`, `outputs`, `tests` (plus harmless cache dirs). Proves: build context sent over ssh is small and has no `.git`.
2. Create `deploy/Dockerfile` (multi-concern single stage, layered for cache): digest-pinned `FROM`, apt `gdal-bin osmium-tool`, uv via `COPY --from=...@sha256:`, dependency layer `uv sync --locked --no-dev --no-install-project`, then source copy and `uv sync --locked --no-dev`, ARG/ENV for `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256`, non-root user (uid 10001), `CMD` the dagster code-server command, `EXPOSE 4000`.
3. Build on luminosity with `docker -H ssh://luminosity build -f deploy/Dockerfile -t fire-exposure:dev .` and run every acceptance check (ogr2ogr drivers, osmium, fire-exposure --help, build-arg env, uid, `@sha256:` grep). Proves AC1 to AC5.
4. Write `docs/walkthroughs/23-image.md` with the four H2 headings, no em dashes, host referred to as `luminosity` only. Proves AC6.
5. Run `scripts/scan-identity` (must print nothing) and confirm `git status` shows only the three touched paths. Do not add tests (tests are excluded from the image and not in touches). Do not commit; the orchestrator commits.

Verification is entirely by command output from the built image; there is no pytest addition.

## Orchestrator amendments

- Base image is `python:3.12-slim-trixie` (Debian 13, GDAL 3.10) instead of `python:3.12-slim-bookworm` (oldstable, GDAL 3.6). Development uses GDAL 3.11, and the loaders' ogr2ogr options work on either. The build agent resolves the trixie digest on luminosity and pins it.
- The walkthrough title follows the recent `# NN Title` form: `# 23 Code image`.

## Implementation Notes

- 2026-11-21T11:36:55.023Z: Orchestrator amendment: base image python:3.12-slim-trixie (Debian 13, GDAL 3.10) instead of the planner's bookworm (oldstable, GDAL 3.6), since development uses GDAL 3.11. Walkthrough title uses the recent '# NN Title' form.
- 2026-11-21T11:49:07.939Z: Build-flow returned blocked only to ask for board notes: added the uid 10001 bind-mount note to st-20e4 and st-66d1. Review fixes applied: dropped --home-dir /home/app (identity scan pattern), and empty ARG defaults so runlog hashes /app/uv.lock and records a NULL git sha. Orchestrator re-ran every AC on luminosity against the final Dockerfile: build exit 0; ogr2ogr lists ESRI Shapefile, PostgreSQL and OSM; osmium 1.18.0; fire-exposure --help exit 0; build arg abc printed abc; id -u 10001; every FROM and COPY --from has @sha256:; uv_lock_sha256 in the image matches the local uv.lock.

## Questions
