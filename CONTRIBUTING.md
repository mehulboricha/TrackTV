# Contributing to TrackTV

Thank you for contributing to **TrackTV**!

## Development Setup
1. Fork and clone `https://github.com/mehulboricha/TrackTV.git`.
2. Copy `.env.example` to `.env` and add your TMDB API key (optional for running tests).
3. Run locally with Docker Compose:
   ```bash
   docker compose up -d --build
   ```

## Guardrails
- Keep the production footprint lean for **Raspberry Pi 4 (`linux/arm64`)** — single-container, single Uvicorn worker, no heavy ML binary wheels, and no separate Node SSR server.
- Never commit `.env`, `data/`, SQLite databases, or private keys (`*.key`, `*.pem`, `*.crt`).
- Preserve the `<= 175-day` TMDB metadata and image cache TTL cap.
- Update `AGENTS.md` and `CHANGELOG.md` for architectural or user-facing changes.

## Running Checks
- **Backend:** `pytest -v backend/tests` and `ruff check backend/app`
- **Frontend:** `cd frontend && npx tsc --noEmit && npm run build`
