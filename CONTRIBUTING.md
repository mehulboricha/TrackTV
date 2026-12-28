# Contributing to TrackTV

Thank you for contributing to **TrackTV**!

## Codebase Map

- `backend/app/main.py` & `server.py` — FastAPI app, APScheduler jobs, static/SPA serving, single-process dual-port (`4567`/`4568`) runner
- `backend/app/db/` — Dual SQLAlchemy bases (`Base` in `/data/config/tracktv.db`, `CacheBase` in `/data/cache/cache.db`) + FTS5 setup
- `backend/app/services/` — Core domain logic (`tmdb_client`, `media_service`, `tracking_service`, `recommendation_service`, `cert_service`, `backup_service`, `image_cache`, `user_cache`, etc.)
- `backend/app/routers/` & `schemas/` — Domain API routers and Pydantic v2 schemas
- `backend/alembic/versions/` — Forward-only SQLite migrations (`0001`–`0010`)
- `frontend/src/api/` — Typed API client, Memory + IndexedDB SWR cache, and offline mutation queue
- `frontend/src/components/` — React 19 + Tailwind v4 pages and modals

## Local Development Setup

### Option A: Docker Compose (Recommended)
```bash
cp .env.example .env
# Optional: add TMDB_API_KEY in .env for live metadata fetches
docker compose up -d --build
```

### Option B: Direct Backend + Vite Dev Server
```bash
# Backend
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
DATA_DIR=../data uvicorn app.main:app --reload --port 4567

# Frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

## Running Checks Before Opening a PR
- **Backend lint & tests:**
  ```bash
  ruff check --config backend/ruff.toml backend/app
  cd backend && DATA_DIR=/tmp/tracktv-test python -m pytest -v tests
  ```
- **Frontend type-check & production build:**
  ```bash
  cd frontend && npx tsc --noEmit && npm run build
  ```

## Guardrails
- Keep the production footprint lean for **Raspberry Pi 4 (`linux/arm64`)** — single-container, single Uvicorn worker, no heavy ML binary wheels, and no separate Node SSR server.
- Never commit `.env`, `data/`, SQLite databases, or private keys (`*.key`, `*.pem`, `*.crt`).
- Preserve the `<= 175-day` TMDB metadata and image cache TTL cap.
- For UI changes, attach before/after screenshots (Desktop `1440×900` and Mobile `390×844`) and update `AGENTS.md` / `CHANGELOG.md` as appropriate.
