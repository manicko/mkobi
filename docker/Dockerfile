# =============================================================================
# Optimized Multi-stage Dockerfile for mkobi
# FASTER builds: stable base, minimal layers, optimized caching
# Targets: dev (hot reload), test, prod (default), frontend-nginx (edge)
# =============================================================================

# -----------------------------------------------------------------------------
# Build reproducibility (stated, not idealized)
# -----------------------------------------------------------------------------
# What is pinned: every ``FROM`` below is digest-pinned, and the uv installer is
# downloaded to a file and checked against ``UV_INSTALLER_SHA256`` before it
# runs. Neither is a floating input.
#
# What floats: the four ``apt-get install`` blocks resolve the Debian archive
# as it exists at build time. The archive is signed and fetched over TLS, but
# the package versions are not pinned, so two builds of the same commit can
# carry different APT payload versions. Pinning them would require a maintained
# snapshot policy and would churn on every Debian point release, so it is
# deliberately not done here.
#
# Consequence: this file describes a reproducible *recipe*, not a bit-identical
# artefact. Reproducibility is recorded per build instead: CI prints each built
# image's ID to the run summary, and the dependency-maintenance workflow scans
# those exact local references and uploads the reports as a per-run artefact.
# A build is therefore identifiable and auditable after the fact even though it
# cannot be re-derived byte-for-byte.

# -----------------------------------------------------------------------------
# Stage: frontend-builder - Build React SPA inside Docker
# -----------------------------------------------------------------------------
# Pinned by digest (resolved from the registry on 2026-12-04 with
# ``docker buildx imagetools inspect node:24-alpine --format '{{.Manifest.Digest}}'``).
# The tag is kept alongside the digest for human readability only; the digest
# is what the build resolves, so a floating tag can never silently change the
# base. Digest pinning is not a bit-reproducible build: see the
# "Build reproducibility" note at the top of this file.
# Node 24 is the supported LTS line; Node 20 is EOL.
FROM node:24-alpine@sha256:c20202e30389495313c0525dea9595a486ff2b09dda6bdf40bf95706e2498a54 AS frontend-builder

WORKDIR /app/frontend

# Copy package files and source. node_modules is provided by a native BuildKit
# cache mount during the build instead of an immutable ~915 MB intermediate
# layer: a lockfile change updates the cache mount in place rather than
# retaining another large never-used layer. The npm cache mount keeps the
# download cache out of the image layer too.
COPY frontend/package*.json ./
COPY frontend/ ./
RUN --mount=type=cache,target=/root/.npm \
    --mount=type=cache,target=/app/frontend/node_modules,sharing=locked \
    npm ci && npm run build

# -----------------------------------------------------------------------------
# Stage: python-common - Shared Python runtime base for dev/test/prod
# -----------------------------------------------------------------------------
# Both the development/test ``base`` and the minimal ``prod-base`` derive from
# this stage so the pinned Python base, Debian mirror configuration, checksum
# verified uv installation, non-root user and workdir are built once and shared
# by the native BuildKit layer cache instead of being duplicated per image.
# Pinned by digest (resolved from the registry on 2026-10-05 with
# ``docker buildx imagetools inspect python:3.12-slim-bookworm --format '{{.Manifest.Digest}}'``).
# The tag is retained for human readability; the digest is the build input.
FROM python:3.12-slim-bookworm@sha256:54c85f3c47607a77f32adec749d3c81d1348bf25833671f512b26a9b6d778cb3 AS python-common

# Debian mirror policy (RULED: state it, do not invent it).
# Default: ``deb.debian.org``, the upstream Debian archive, which is correct for
# a host with unrestricted network access. This argument exists solely so an
# environment behind a regional mirror (a corporate proxy, an air-gapped
# network, a slow path to the Debian pool) can override it with a deliberate,
# recorded ``--build-arg DEBIAN_MIRROR=<host>``. Overriding it changes where
# package bytes are fetched from, so it is an operator decision that must be
# recorded next to the build invocation, not a value to be guessed here. It is
# never overridden by default and is not wired through compose's env surface.
ARG DEBIAN_MIRROR=deb.debian.org

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Configure Debian mirror
RUN rm -f /etc/apt/sources.list.d/*.sources && \
    echo "deb http://${DEBIAN_MIRROR}/debian bookworm main" > /etc/apt/sources.list && \
    echo "deb http://${DEBIAN_MIRROR}/debian-security bookworm-security main" >> /etc/apt/sources.list && \
    echo "deb http://${DEBIAN_MIRROR}/debian bookworm-updates main" >> /etc/apt/sources.list

# Install only curl here: the checksum-verified uv installer below needs it,
# and both base and prod-base inherit curl for their runtime healthchecks.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    curl

# Install uv via the official installer with an integrity check.
# UV_VERSION pins the *path* of the installer (the version whose script runs),
# not the script's integrity: a substituted response at that URL would still
# execute under a plain ``curl | sh``. The installer is therefore downloaded to
# a file, checked against UV_INSTALLER_SHA256, and only run on a match; a
# mismatch aborts the build. The checksum is pinned alongside the version and
# must be refreshed deliberately whenever UV_VERSION moves.
ARG UV_VERSION=0.11.16
ARG UV_INSTALLER_SHA256=b9f925505899533f36a3acfdf8684c661ff2d5c8735f759fca768367b5996123
RUN curl -LsSf "https://astral.sh/uv/${UV_VERSION}/install.sh" -o /tmp/uv-install.sh && \
    echo "${UV_INSTALLER_SHA256}  /tmp/uv-install.sh" | sha256sum -c - && \
    sh /tmp/uv-install.sh && \
    rm -f /tmp/uv-install.sh
ENV PATH="/root/.local/bin:${PATH}"

WORKDIR /app

# Create non-root user
RUN addgroup --system app && adduser --system --group app

# -----------------------------------------------------------------------------
# Stage: base - Stable Python 3.12 on Debian Bookworm (FAST mirrors)
# Includes build tools for dev/test stages
# -----------------------------------------------------------------------------
FROM python-common AS base

# Install system deps (build-essential and libpq-dev for compilation).
# BuildKit cache mounts keep apt archives and package lists out of the image
# layer and reusable across cache misses without a custom cache manager.
# curl is inherited from python-common.
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libmagic1

# -----------------------------------------------------------------------------
# Stage: prod-base - Minimal runtime base for production
# Contains only runtime dependencies (no build tools)
# -----------------------------------------------------------------------------
# Same pinned Python base, mirror policy and uv installation as ``base`` via
# ``python-common``; only the runtime package set differs.
FROM python-common AS prod-base

# Install only runtime dependencies (libpq5 and libmagic1 for the app,
# curl inherited from python-common for the healthcheck)
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    libmagic1

# Create data directories with proper permissions for non-root user
RUN mkdir -p /app/data/uploads /app/data/logs /app/data/tmp_uploads && \
    chown -R app:app /app/data

# -----------------------------------------------------------------------------
# Stage: dev - Development image
# Hot reload controlled via docker-compose.override.yml
# -----------------------------------------------------------------------------
FROM base AS dev

# Install locked dependencies before copying source: source edits never
# invalidate the dependency layer, and the native BuildKit cache mount keeps
# uv's package cache outside the image layer.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project

# Copy project source and install the project itself (editable).
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen

# Add venv to PATH so uvicorn/uvicorn are found
ENV PATH="/app/.venv/bin:${PATH}"

# Copy remaining files
COPY alembic/ ./alembic/
COPY alembic.ini ./

# Create data directories with proper permissions
RUN mkdir -p /app/data/uploads /app/data/logs /app/data/tmp_uploads && \
    chown -R app:app /app/data && \
    chown -R app:app /app/src

# Run as app user in dev mode
USER app

EXPOSE 8000

# Default CMD - override via docker-compose.override.yml for reload control
CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", "--port", "8000"]

# -----------------------------------------------------------------------------
# Stage: test - Testing environment
# -----------------------------------------------------------------------------
FROM base AS test

# Git is a test-only system dependency. The rollback conductor contract tests
# (tests/dashboard_packages/test_theiss_v2_live_rollback_stage.py) build a real
# scratch repository with `git init`/`add`/`commit`, so the default Linux runner
# must carry the binary or those cases fail at the subprocess spawn. The dev
# stage has no Git requirement (the shadow/checkout tooling runs on the host),
# and the production stage must stay Git-free, so the package is installed here
# and nowhere else. Same apt pattern as the ``base`` stage.
USER root
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt/lists,sharing=locked \
    apt-get update && apt-get install -y --no-install-recommends \
    git

# Install locked dependencies before source/tests for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
ENV PATH="/app/.venv/bin:${PATH}"

# Copy source and install the project itself (editable).
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen

COPY tests/ ./tests/
COPY alembic/ ./alembic/
COPY alembic.ini ./

# Compose files are asserted by tests/test_config.py (worker command and
# healthcheck wiring), so the test image carries them for inspection. The
# root-relative .dockerignore is carried for the build-efficiency regression
# test's context-hygiene assertions.
COPY docker/docker-compose.yml docker/docker-compose.override.yml ./docker/
COPY .dockerignore ./

RUN mkdir -p /app/data/uploads /app/data/logs /app/data/tmp_uploads && \
    chown -R app:app /app/data

USER app

ENV ENV=test \
    DATABASE__DBNAME=bidb_test

CMD ["pytest", "tests/", "-v"]

# -----------------------------------------------------------------------------
# Stage: frontend-nginx - The production edge, carrying the built SPA bundle
# -----------------------------------------------------------------------------
# Ruling B6 (OPS-003 / VAL-10-006): the bundle ships INSIDE the image. The
# nginx service no longer bind-mounts a host ``frontend/dist`` — that directory
# is git-ignored twice and unversioned, so what the edge served was whatever
# happened to be on the host. The artefacts are copied from the same
# ``frontend-builder`` stage the app image uses, so the edge and the app serve
# the identical build produced from this Dockerfile's pinned inputs.
#
# The base is the edge's own image, pinned by the same digest the compose file
# carries, so a rollback selects a real tag (mkobi/nginx:<tag>) that packages
# both the server and the bundle it serves.
FROM nginx:1.30.8-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3 AS frontend-nginx

# The bundle is served from the image's own document root, which is the only
# carrier in production. The build fails loudly if the frontend never produced
# an index.html, so an empty bundle cannot ship as a green image.
COPY --from=frontend-builder /app/frontend/dist /usr/share/nginx/html
# Defense in depth: the tracked git mode 100755 is the primary executable-mode
# contract because Compose bind-mounts the host file over this path; baking the
# script ensures the image layer is also executable on its own.
COPY --chmod=755 docker/nginx/entrypoint-render.sh /etc/nginx/entrypoint-render.sh
RUN test -f /usr/share/nginx/html/index.html || \
    (echo "frontend-builder produced no index.html; refusing to ship an empty bundle" >&2 && exit 1)

# -----------------------------------------------------------------------------
# Stage: prod - Production (DEFAULT target - faster rebuilds)
# -----------------------------------------------------------------------------
FROM prod-base AS prod

# Install only production dependencies before copying source: a source edit
# reuses this dependency layer. The BuildKit cache mount keeps uv's package
# cache outside the image layer.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
ENV PATH="/app/.venv/bin:${PATH}"

# Copy project source and install the project itself (editable).
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# Copy frontend build artifacts from frontend-builder stage
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

# Copy remaining files
COPY alembic/ ./alembic/
COPY alembic.ini ./

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

CMD ["uvicorn", "src.mkobi.main:app", "--host", "0.0.0.0", "--port", "8000"]
