# syntax=docker/dockerfile:1

# --- Stage 1: Build Vite + React + TypeScript + Tailwind static bundle ---
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm install --no-audit --no-fund

COPY frontend/ ./
RUN npm run build


# --- Stage 2: Lean Python 3.12 ARM64 runtime ---
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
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

# Prepare persistent config and disposable cache mount directories
RUN mkdir -p /data/config /data/cache/image_cache

EXPOSE 4567

# Single Uvicorn worker for SQLite WAL safety and minimal Raspberry Pi 4 RAM
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 4567 --workers 1 --proxy-headers"]
