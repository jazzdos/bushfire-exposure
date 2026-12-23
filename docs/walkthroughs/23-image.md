# 23 Code image

## What changed

Three files are added:

- `deploy/Dockerfile` builds the code image that runs the pipeline's Dagster code server.
- `.dockerignore` keeps the build context small.
- `docs/walkthroughs/23-image.md` is this note.

The Dockerfile does the following.

- The base is `python:3.12-slim-trixie` (Python 3.12 on Debian 13), pinned by its index digest.
- `gdal-bin` and `osmium-tool` come from apt, along with `ca-certificates`. GDAL's OSM and PostgreSQL drivers and osmium are the tools that stories S13b and S15 use.
- uv is copied from the official uv image, tag 0.13.9, pinned by digest.
- The dependency layer comes first: `pyproject.toml` and `uv.lock` are copied and `uv sync --locked --no-dev --no-install-project` runs. Then the source layer: `src` is copied and `uv sync --locked --no-dev` runs again. The project is installed editable, pointing at `/app/src`, and the virtualenv is at `/app/.venv` on `PATH`.
- The build args `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` are exposed as environment variables of the same names, both defaulting to empty. The image has no `.git`, and a later story (S11) reads these first. Empty counts as unset: the run log then hashes `/app/uv.lock` itself and records a NULL git sha, rather than a sentinel string.
- The container runs as a non-root user with uid 10001, created with a home directory.
- The default command is the Dagster code server for `fire_exposure.orchestration.definitions` on port 4000 of every interface (the any-address).

`.dockerignore` excludes `.git`, `.venv`, `.worktrees`, `data`, `outputs` and `tests`, plus `__pycache__/`, `*.pyc` and the mypy, pytest and ruff caches.

## Why

- Trixie rather than bookworm: trixie is the current Debian stable release, and its GDAL 3.10 is closer to the GDAL 3.11 used in development. Bookworm has GDAL 3.6.
- The image is built on luminosity with `docker -H ssh://luminosity build`. This way lux does not pull base images and packages, and the image is built on the architecture that runs it.
- Digests pin the base images so a rebuild gives the same layers. The cost is that a pinned digest receives no security updates until someone bumps it deliberately.
- GDAL comes from apt rather than pip wheels because the command-line tools (`ogr2ogr`) are needed, and the Debian package carries the OSM and PostgreSQL drivers.
- The container runs non-root so a compromised container has no root inside it.
- uv sync runs in two steps so the dependency layer is cached. A change to `src` rebuilds only the second layer.
- The git sha and lock hash arrive as build args and environment variables because there is no `.git` in the build context.
- `tests` is excluded because it is not needed at runtime, and the dev dependency group is not installed (`--no-dev`).

## How to check

Run from the repository root. Every docker command goes to luminosity.

```text
docker -H ssh://luminosity build -f deploy/Dockerfile -t fire-exposure-code:check .
```

Expected: the build finishes and the command exits 0.

```text
docker -H ssh://luminosity run --rm fire-exposure-code:check ogr2ogr --formats | grep -E 'PostgreSQL|OSM|ESRI Shapefile'
```

Expected: three driver lines are printed, one each for `PostgreSQL`, `OSM` and `ESRI Shapefile`.

```text
docker -H ssh://luminosity run --rm fire-exposure-code:check osmium --version
```

Expected: a line starting `osmium version`, then the libosmium and Boost versions.

```text
docker -H ssh://luminosity run --rm fire-exposure-code:check fire-exposure --help
```

Expected: the CLI usage text, exit 0.

```text
docker -H ssh://luminosity build -f deploy/Dockerfile --build-arg FIRE_EXPOSURE_GIT_SHA=abc -t fire-exposure-code:sha .
docker -H ssh://luminosity run --rm fire-exposure-code:sha printenv FIRE_EXPOSURE_GIT_SHA
```

Expected: `abc`. The other check image prints an empty line for the same command.

```text
docker -H ssh://luminosity run --rm fire-exposure-code:check id -u
```

Expected: `10001`, not `0`.

```text
grep -nE '^FROM|--from' deploy/Dockerfile
```

Expected: two lines, the `FROM` line and the `COPY --from` line, and both contain `@sha256:`.

```text
scripts/scan-identity
```

Expected: no output.

## Likely questions

**Why digests rather than tags?**
A tag can be moved to a different image, so two builds from the same Dockerfile could differ. A digest names one image. The cost is that security updates arrive only when the digest is bumped.

**Why not install GDAL with pip?**
The pipeline needs the command-line tools, `ogr2ogr` in particular, and the Python wheels do not provide them. The apt package gives the tools and the drivers in one install.

**Why is the project editable?**
`uv sync --locked --no-dev` installs the project in editable mode, with its source at `/app/src`. The dependency layer is built before `src` is copied, so the second sync only links the project and the cached dependency layer is reused.

**How does the image get its git sha?**
Through the `FIRE_EXPOSURE_GIT_SHA` build arg, which becomes an environment variable of the same name. The `.git` directory is excluded from the context, so the build script has to pass it. Without it the value is empty, and the run log records a NULL git sha. `FIRE_EXPOSURE_UV_LOCK_SHA256` works the same way for the lock file.

**Why the code server and not the webserver?**
This image only serves code definitions on port 4000. The webserver and daemon are separate processes that load this code over gRPC, and a later story deploys them.

**How do I bump the digests?**
Resolve the new index digest for `python:3.12-slim-trixie` and for the uv tag on luminosity (for example with `docker -H ssh://luminosity buildx imagetools inspect <image>`). Replace the digest in `deploy/Dockerfile`, update the comment date or tag, rebuild, and run the checks above.

**Why will bind mounts fail with permission errors?**
The container runs as uid 10001, not as the host user. Directories bind-mounted from luminosity, such as `/mnt/data/fire-exposure` and `${HOME}/logs/fire-exposure`, are owned by the host user (step H7), so writes from the container fail with EACCES. The webserver and daemon use this same image and also need a writable `DAGSTER_HOME`. Story S24a (st-20e4) and step H7 need one of these: chown the data and log directories to 10001, or set `user:` in the compose file to the host uid, or make the uid a build arg. S24a and S24b (st-66d1) carry this as an implementation note.
