---
id: st-445e
title: Build the code image with GDAL and osmium-tool
type: chore
epic: st-06c6
priority: P1
depends_on: [st-b2da]
touches: [deploy/Dockerfile, .dockerignore, docs/walkthroughs/23-image.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

## Questions
