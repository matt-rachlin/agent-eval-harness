# syntax=docker/dockerfile:1.7

# ---------- Stage 1: web-builder ----------
FROM node:22-alpine AS web-builder
WORKDIR /web

RUN corepack enable && corepack prepare pnpm@9.12.0 --activate

# Install dependencies first for better layer caching.
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

# Copy sources and build.
COPY web/ ./
RUN pnpm build


# ---------- Stage 2: python-builder ----------
FROM python:3.13-slim AS python-builder
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1

# Install uv from the official distroless image.
COPY --from=ghcr.io/astral-sh/uv:0.5.4 /uv /uvx /usr/local/bin/

# Build deps for any wheels that need compiling.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src/ ./src/

# Install the project + its runtime deps into the system Python.
RUN uv pip install --system --no-cache .


# ---------- Stage 3: runtime ----------
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    AEH_WEB_ROOT=/srv/web \
    AEH_DB_PATH=/data/aeh.duckdb

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system aeh \
    && useradd --system --gid aeh --home /app --shell /usr/sbin/nologin aeh \
    && mkdir -p /data /srv/web /app \
    && chown -R aeh:aeh /data /srv/web /app

# Bring over the installed Python environment.
COPY --from=python-builder /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=python-builder /usr/local/bin/aeh /usr/local/bin/aeh

# Bring over the prebuilt web assets.
COPY --from=web-builder --chown=aeh:aeh /web/dist /srv/web

WORKDIR /app
USER aeh

EXPOSE 8000 4318

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

ENTRYPOINT ["aeh", "serve", "--port", "8000", "--db", "/data/aeh.duckdb"]
