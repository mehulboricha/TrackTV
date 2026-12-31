# syntax=docker/dockerfile:1

# --- Stage 1: Build Vite + React + TypeScript + Tailwind static bundle ---
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build && \
    BUILD_ID=$(date +%s) && \
    sed -i "s/__BUILD_ID__/${BUILD_ID}/g" dist/sw.js && \
    find dist/assets -type f \( -name "*.js" -o -name "*.css" -o -name "*.svg" \) -exec gzip -9 -k {} +


# --- Stage 2: Lean Python 3.12 ARM64 runtime ---
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.source="https://github.com/mehulboricha/TrackTV" \
      org.opencontainers.image.description="Self-hosted, privacy-first TV show, movie, miniseries & anime tracker for Raspberry Pi 4 and macOS" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MALLOC_ARENA_MAX=2 \
    DATA_DIR=/data \
    CONFIG_DIR=/data/config \
    CACHE_DIR=/data/cache

WORKDIR /app

# Install Python dependencies
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source & Alembic migrations
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY backend/app ./app

# Copy compiled frontend static bundle from Stage 1
COPY --from=frontend-builder /build/frontend/dist ./static

# Prepare non-root user and persistent config/cache mount directories
RUN groupadd -g 1000 tracktv && useradd -u 1000 -g 1000 -m -s /bin/sh tracktv && \
    mkdir -p /data/config/certs /data/cache/backups /data/cache/image_cache /data/cache/imports && \
    chown -R 1000:1000 /app /data

USER 1000:1000

EXPOSE 4567 4568

# Single-process dual-port runner (HTTP 4567 + HTTPS 4568) for SQLite WAL safety and minimal Pi 4 RAM
CMD ["sh", "-c", "python -m app.services.pre_migrate_backup && alembic upgrade head && python -m app.server"]
