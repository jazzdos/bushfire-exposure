# python:3.12-slim-trixie index digest, resolved 2026-11-21.
FROM python:3.12-slim-trixie@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ENV PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

RUN apt-get update \
    && apt-get install -y --no-install-recommends gdal-bin osmium-tool ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# uv tag 0.13.9 resolves to this digest.
COPY --from=ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d /uv /uvx /usr/local/bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"

# The image has no .git, so these carry the build identity. Empty means unset:
# runlog then hashes /app/uv.lock itself and records a NULL git sha.
ARG FIRE_EXPOSURE_GIT_SHA=
ARG FIRE_EXPOSURE_UV_LOCK_SHA256=
ENV FIRE_EXPOSURE_GIT_SHA=${FIRE_EXPOSURE_GIT_SHA} \
    FIRE_EXPOSURE_UV_LOCK_SHA256=${FIRE_EXPOSURE_UV_LOCK_SHA256}

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --create-home app
USER app

EXPOSE 4000
CMD ["dagster", "code-server", "start", "-m", "fire_exposure.orchestration.definitions", "-h", "0.0.0.0", "-p", "4000"]
