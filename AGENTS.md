# TrackTV — Living Project Blueprint, Agent Guidelines & Rebuild Prompt

> **Purpose:** This file serves both as **`AGENTS.md`** (persistent instructions and architectural context for coding agents working on this repo) and as the complete **rebuild specification** — if the `tracktv` repository or workspace is ever lost, feed this entire document to an AI coding agent to regenerate **TrackTV** cleanly from scratch up to its latest verified state.
>
> **Living Maintenance Rule:** Update `AGENTS.md` automatically whenever architecture, schema/migrations, API routes, frontend UX conventions, env vars, or important operational quirks change, and push to `origin/main` when network permits.
>
> **Current Milestone:** v2.0.0 — Production Hardening, Dual-Port HTTPS, Extreme Caching, Adaptive Steering, LAN-Only Resilience & GitHub Polish
> **Last Updated:** 2026-12-26

---

## 1. Mission & Hard Guardrails

Build **TrackTV**, a self-hosted, privacy-first TV show, movie, miniseries, and anime tracker inspired by TV Time, targeting **macOS Apple Silicon (`arm64`)** for development and **Raspberry Pi 4 (`linux/arm64`)** for production via single-container Docker Compose.

### Non-Negotiable Guardrails
1. **Zero Bloat on Pi 4:** Single-container multi-stage Docker build (`node:22-alpine` builds the Vite static bundle -> `python:3.12-slim` runs a single `uvicorn` worker serving both `/api/*` and the compiled static SPA). Never run a separate Node SSR server in production.
2. **Minimal External API Calls & 175-Day TMDB Cap:** Normal browsing makes **zero** external API calls. All cached metadata (`media_cache`, `season_cache`, `person_cache`) and local WebP image files (`image_cache`) enforce a strict `<= 175-day` TTL (safely under TMDB's 6-month limit).
3. **Permanent, Portable User Data:** User profiles, libraries, episode logs, and custom lists live in permanent SQLite tables (`data/config/tracktv.db`) strictly decoupled from re-fetchable metadata and IMDb bulk caches (`data/cache/cache.db`).
4. **SD Card/SSD Wear & Clean Backups:** Mount `./data/config:/data/config` (critical backup volume: `tracktv.db`, `.secret_key`, `imports/`) separately from `./data/cache:/data/cache` (disposable cache volume: `cache.db`, `image_cache/`); mount `/tmp` as `tmpfs` (`64m`) in `docker-compose.yml`.

---

## 2. Repository Structure (Current State)

```text
tracktv/
├── .dockerignore
├── .env.example
├── .gitignore
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md
│   │   └── feature_request.md
│   └── workflows/
│       └── ci.yml
├── Dockerfile
├── LICENSE
├── README.md
├── AGENTS.md
├── docker-compose.yml
├── docker-compose.ghcr.yml
├── docs/
│   └── screenshots/
├── backend/
│   ├── alembic.ini
│   ├── pytest.ini
│   ├── requirements.txt
│   ├── alembic/
│   │   ├── env.py
│   │   └── versions/
│   │       ├── 0001_initial_schema.py
│   │       ├── 0002_multi_user_admin.py
│   │       ├── 0003_phase2_tracking.py
│   │       ├── 0004_phase3_importers_calendar_stats.py
│   │       ├── 0005_phase5_scrobble_ecosystem.py
│   │       ├── 0006_split_cache_db.py
│   │       ├── 0007_remove_up_next_status.py
│   │       ├── 0008_app_settings.py
│   │       └── 0009_hidden_titles.py
│   ├── app/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── main.py
│   │   ├── db/
│   │   │   ├── models.py
│   │   │   └── session.py
│   │   ├── schemas/
│   │   │   ├── auth.py
│   │   │   ├── hidden.py
│   │   │   ├── media.py
│   │   │   ├── phase3.py
│   │   │   ├── phase4.py
│   │   │   ├── phase5.py
│   │   │   └── tracking.py
│   │   ├── services/
│   │   │   ├── auth.py
│   │   │   ├── backup_service.py
│   │   │   ├── calendar_service.py
│   │   │   ├── hidden_title_service.py
│   │   │   ├── image_cache.py
│   │   │   ├── imdb_sync_service.py
│   │   │   ├── importer_service.py
│   │   │   ├── media_service.py
│   │   │   ├── recommendation_service.py
│   │   │   ├── scrobble_service.py
│   │   │   ├── stats_service.py
│   │   │   ├── tmdb_client.py
│   │   │   └── tracking_service.py
│   │   └── routers/
│   │       ├── admin.py
│   │       ├── auth.py
│   │       ├── health.py
│   │       ├── hidden.py
│   │       ├── images.py
│   │       ├── media.py
│   │       ├── phase3.py
│   │       ├── phase4.py
│   │       ├── phase5.py
│   │       └── tracking.py
    └── tests/
        ├── conftest.py
        ├── test_auth_and_admin.py
│       ├── test_hidden_and_upcoming.py
│       ├── test_phase2_tracking.py
│       ├── test_phase3_features.py
│       ├── test_phase4_recommendations.py
│       ├── test_phase5_ecosystem.py
│       └── test_tmdb_and_cache.py
└── frontend/
    ├── index.html
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── public/
    │   ├── favicon.ico
    │   ├── logo.png
    │   ├── manifest.webmanifest
    │   ├── sw.js
    │   └── icons/ (apple-touch-icon.png, favicon-32.png, icon-192.png, icon-512.png, icon-maskable.png)
    └── src/
        ├── App.tsx
        ├── index.css
        ├── main.tsx
        ├── api/client.ts
        ├── hooks/useKeyboardShortcuts.ts
        └── components/
            ├── AdminPage.tsx
            ├── CacheStatsPage.tsx
            ├── CalendarPage.tsx
            ├── DetailPage.tsx
            ├── EpisodeJournalModal.tsx
            ├── HiddenPage.tsx
            ├── HideButton.tsx
            ├── HomePage.tsx
            ├── ImporterPage.tsx
            ├── IntegrationsPage.tsx
            ├── LibraryPage.tsx
            ├── ListsPage.tsx
            ├── LoginPage.tsx
            ├── Logo.tsx
            ├── MediaCard.tsx
            ├── Navbar.tsx
            ├── PersonModal.tsx
            ├── ProfilePage.tsx
            ├── RecommendationsPage.tsx
            ├── ShortcutModal.tsx
            ├── StarRating.tsx
            ├── StatsPage.tsx
            ├── UpNextPage.tsx
            └── WatchlistWheelModal.tsx
```

---

## 3. Tech Stack & Packaging Specification

- **Backend Dependencies (`backend/requirements.txt`):** `fastapi==0.115.12`, `uvicorn[standard]==0.34.0`, `sqlalchemy==2.0.40`, `aiosqlite==0.21.0`, `alembic==1.15.2`, `pydantic==2.11.3`, `pydantic-settings==2.8.1`, `httpx==0.28.1`, `pillow==11.2.1`, `python-multipart==0.0.20`, `apscheduler==3.11.0`, `pytest==8.3.5`, `pytest-asyncio==0.26.0`.
- **Frontend Dependencies (`frontend/package.json`):** React 19, `react-router-dom` v7, `lucide-react`, Tailwind CSS v4 (`@tailwindcss/vite`), TypeScript 5.8, Vite 6.
- **SQLite Pragmas (applied on every connection in `backend/app/db/session.py` & `alembic/env.py`):**
  - `PRAGMA journal_mode=WAL;`
  - `PRAGMA synchronous=NORMAL;`
  - `PRAGMA foreign_keys=ON;`
  - `PRAGMA busy_timeout=5000;`
  - `PRAGMA cache_size=-16000;`
  - `PRAGMA temp_store=MEMORY;`
- **Environment Variables (`.env.example`):**
  - `TMDB_API_KEY` (supports both TMDB v3 API key query param and v4 Bearer token automatically)
  - `TMDB_RATE_LIMIT_RPS=10`
  - `DEFAULT_COUNTRY=IN`
  - `TZ=Asia/Kolkata`
  - `METADATA_TTL_DAYS=175` (validated `1..175`)
  - `WATCH_PROVIDERS_TTL_DAYS=14` (`1..30`)
  - `IMAGE_CACHE_MAX_MB=4096` (4 GB default)
  - `IMAGE_CACHE_TTL_DAYS=175` (`1..175`)
  - `IMDB_SYNC_INTERVAL_HOURS=24` (`1..168`)
  - `DATA_DIR=/data`, `CONFIG_DIR=/data/config`, `CACHE_DIR=/data/cache`, `PORT=4567`, `SECRET_KEY=` (auto-generated 32-byte key saved in `/data/config/.secret_key` if omitted).
- **Container Entrypoint:** `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 4567 --workers 1 --proxy-headers`.
- **Auth & Security (`0010_v2_core_hardening`):** First-Run Setup Wizard (or `ADMIN_INITIAL_PASSWORD`), per-IP/username login rate limiter, `token_version` session revocation, HTTPS-aware `Secure` cookies, non-root `1000:1000` container, `wal_checkpoint(TRUNCATE)` on shutdown, and toggleable nightly gzipped rolling backups (`/data/cache/backups/`) with one-click restore and delete.
- **Built-In Dual-Port HTTPS (`4568`):** Single-process `uvicorn` dual-port runner (`backend/app/server.py`), ECDSA P-256 Root CA + 395-day Apple-compliant leaf certs (`cert_service.py`), auto-renewal (`<30d`), Admin cert UI (with direct `.crt` / `.mobileconfig` download buttons), and all-user `.crt` / `.mobileconfig` trust guides.
- **Client/Server Performance & LAN-Only Mode:** `ImageMeta.last_accessed_at` LRU + 75% free-disk cap + `Semaphore(2)` Pillow bound + scheduled GC, pre-compressed `.gz` Vite assets, HTTP `304` on `/api/images/*`, `React.lazy` + `manualChunks`, Memory+IDB SWR cache + offline mutation queue, WAN fail-fast detection (`/api/connectivity`), and Track D adaptive session repulsion + steering nudges.
- **Domain Refactor & GHCR Releases:** Replaced `phase3/4/5` routers/schemas with domain modules (`importers`, `calendar`, `stats`, `recommendations`, `scrobble`, `certs`, `integrations`). `.github/workflows/release.yml` publishes multi-arch (`linux/arm64`, `linux/amd64`) images to `ghcr.io/mehulboricha/tracktv` (`provenance: false`, `sbom: false`).
  - **Multi-Arch GHCR Prune Rule:** In a multi-arch OCI index, only the top-level index carries tags (`latest`, `edge`, `v*.*.*`), while per-architecture child manifests (`linux/arm64`, `linux/amd64`) are untagged. Any GHCR prune step **must** first resolve `.manifests[]?.digest` for every retained tag via `docker buildx imagetools inspect --raw`, abort safely if the resolved child digest list is empty, preserve both tagged indexes and all referenced child digests, and verify every pushed tag and `@sha256:...` child manifest post-prune.
  - Use standalone `docker-compose` binary (not `docker compose`).
  - Use `/Library/Developer/CommandLineTools/usr/bin/git` inside sandboxed shells if `/usr/bin/git` fails on `xcode_select_link`.
  - Keep `.env` secrets (`TMDB_API_KEY`, etc.) intact and never print them in logs or responses.

---

## 4. Database Schema (Dual-Engine SQLAlchemy 2.0 + Alembic + FTS5)

### Permanent Config & User Database (`/data/config/tracktv.db` — `Base`, Managed by Alembic)
- `app_settings`: `key` (PK), `value`, `updated_at` — persistent runtime admin flags (`debug_mode`).
- `users`: `id`, `username` (unique), `display_name`, `avatar_color`, `pin_hash`, `password_hash`, `role` (`admin` | `member`), `is_active` (bool), `spoiler_shield` (bool), `preferred_country`, `created_at`.
  - **Default Admin Seeded on Startup:** username `"tracktv"`, password `"tracktv"`, role `"admin"`, display_name `"TrackTV Admin"` (seeded when no admin exists).
- `user_library`: `id`, `user_id` (FK `users.id` cascade), `tmdb_id`, `media_type` (`movie` | `tv`), `imdb_id`, `tvdb_id`, `title`, `poster_path`, `status` (`Watching` | `Plan to Watch` | `On Hold` | `Dropped` | `Completed`), `rating` (half-star `0.5–5.0`), `reaction_tag`, `rewatch_count`, `current_rewatch`, `notes`, `added_at`, `updated_at`. Unique `(user_id, tmdb_id, media_type)`.
- `episode_logs`: `id`, `user_id`, `tmdb_id`, `season_number`, `episode_number`, `watched_at`, `rewatch_number`, `rating`, `reaction_tag`, `favorite_character`, `notes`. Unique `(user_id, tmdb_id, season_number, episode_number, rewatch_number)`.
- `rewatch_cycles`: `id`, `user_id`, `tmdb_id`, `media_type`, `cycle_number`, `started_at`, `completed_at`, `rating`, `notes`. Unique `(user_id, tmdb_id, media_type, cycle_number)`.
- `custom_lists` & `custom_list_items`: user collections of movies/shows with ordering (`position`, `added_at`).
- `import_jobs`: resumable 5 req/s import queue state (`source_format`, `status`, `total_items`, `processed_items`, `imported_items`, `skipped_items`, `failed_items`, `checkpoint_index`, `payload_path`, `error_log_json`) with payloads stored under `/data/config/imports`.
- `notification_channels`: webhook alert destinations (`ntfy`, `telegram`, `discord`, `home_assistant`).
- `user_calendar_tokens`: revocable `ics_token` per user for `/api/calendar/feed/{token}.ics`.
- `media_server_tokens`: per-user revocable webhook tokens (`jellyfin`, `plex`, `emby`).
- `media_server_inventory`: `(user_id, tmdb_id, media_type, server_type)` powering **"In My Media Server"** badges.
- `scrobble_events`: audit log of incoming media server scrobbles (`matched`, `ignored`, `unmatched`).
- `hidden_titles`: permanent per-user dismissal list (`user_id`, `tmdb_id`, `media_type`, `title`, `poster_path`, `hidden_at`), unique `(user_id, tmdb_id, media_type)`; filtered from Discover trending and every Picks mode, managed via `/api/hidden*` and the `/hidden` page.

### Disposable Re-Fetchable Cache Database (`/data/cache/cache.db` — `CacheBase`, Auto-Initialized on Startup)
- `media_cache`: PK `(tmdb_id, media_type)`, `payload_json`, `etag`, `status`, `imdb_id`, `tvdb_id`, `cached_at`, `expires_at`.
- `season_cache`: PK `(tmdb_id, season_number)`, `media_type`, FK to `media_cache`, `payload_json`, `etag`, `cached_at`, `expires_at`.
- `watch_providers_cache`: PK `(tmdb_id, media_type, country_code)`, `payload_json`, `cached_at`, `expires_at` (14-day TTL).
- `person_cache`: PK `person_id`, `payload_json`, `etag`, `cached_at`, `expires_at`.
- `image_meta`: PK `file_key`, `dominant_hex`, `muted_hex`, `width`, `height`, `size_bytes`, `cached_at`, `expires_at`.
- `imdb_ratings`: `tconst` (PK), `average_rating`, `num_votes`, `updated_at` (streamed nightly from `title.ratings.tsv.gz`).
- `sync_state`: last-run status and metadata for `imdb_ratings_last_sync` and `tv_changes_last_sync`.
- `media_fts`: SQLite FTS5 virtual table (`tokenize='unicode61'`) indexing `title`, `original_title`, `overview`, `genres`, `year` with unindexed `tmdb_id`, `media_type`, `poster_path`, `vote_average`.

---

## 5. Core Backend Services & Caching Architecture

1. **`TMDBClient` (`backend/app/services/tmdb_client.py`):**
   - `TokenBucketRateLimiter`: async token bucket enforcing `TMDB_RATE_LIMIT_RPS`.
   - Singleflight request coalescing (`_inflight` dict of `asyncio.Future`) deduplicating concurrent API and image CDN calls.
   - Conditional `If-None-Match` `ETag` support handling `304 Not Modified` to refresh `cached_at`/`expires_at` without re-parsing JSON.
   - `429` handling honoring `Retry-After` + jittered exponential backoff + circuit breaker (`failure_threshold=5`, `cooldown_seconds=30`).
   - Automatic IPv4 fallback transport (`local_address="0.0.0.0"`) on `ConnectTimeout`/`ConnectError` (fixes broken IPv6 routes on mobile hotspots).
   - In-memory `TTLLRUCache`: 20-minute TTL (256 entries) for `/search/multi`, 6-hour TTL (32 entries) for `/trending`.

2. **`MediaService` (`backend/app/services/media_service.py`):**
   - Single-call enrichment: `append_to_response=credits,keywords,external_ids,recommendations,watch/providers`.
   - Extracts `imdb_id` & `tvdb_id` for external-app importer matching (`TV Time` `tvdb_id`, `IMDb` `tt...`, `Trakt`, `Letterboxd`).
   - Stale-While-Revalidate (SWR): serves expired (`>175d`) cache immediately as `stale_revalidating` and runs a background `ETag` revalidation task.
   - Cast Cross-Reference ("Where Have I Seen Them?"): joins `user_library` (scoped to `current_user.id`) with `media_cache` to surface shared actors/creators across titles in the user's library.
   - Binge-Time Calculator: computes total episodes, average runtime, total watch time label, `days_at_2h_per_day`, and `weekend_feasible`.
   - Dual-mode search: instant SQLite `media_fts` prefix matches (`0` API calls) + debounced TMDB search.

3. **`ImageCacheService` (`backend/app/services/image_cache.py`):**
   - Whitelisted sizes (`w92`, `w154`, `w185`, `w300`, `w342`, `w500`, `w780`, `w1280`, `original`) and strict filename regex preventing path traversal.
   - Converts/resizes via Pillow (`quality=82`, `method=4`) in `asyncio.to_thread` to `/data/cache/image_cache/{size}_{stem}.webp`.
   - Samples vibrant `dominant_hex` & `muted_hex` cinema accents stored in `image_meta`.
   - Enforces `IMAGE_CACHE_MAX_MB` LRU eviction (by `st_atime`) and 175-day max TTL (by `st_mtime`).

4. **Multi-User Auth, Admin Controls & Impersonation (`backend/app/services/auth.py`, `routers/auth.py`, `routers/admin.py`):**
   - Stdlib `hashlib.scrypt` password/PIN hashing + `HMAC-SHA256` signed `HttpOnly` cookie `tracktv_session` (also accepts `Authorization: Bearer`).
   - Auth endpoints:
     - `GET /api/auth/profiles` (active household profile picker)
     - `POST /api/auth/login` (supports password or 4–8 digit PIN)
     - `POST /api/auth/logout`
     - `GET /api/auth/me`, `PATCH /api/auth/me`
     - `POST /api/auth/stop-impersonate` (verifies cryptographic `imp_by` claim and restores original active admin session)
   - Admin endpoints (`require_admin`):
     - `GET /api/admin/users` (list all users + library/episode counts)
     - `POST /api/admin/users` (create user with password/PIN, role `admin`|`member`, avatar color, country)
     - `PATCH /api/admin/users/{user_id}` (edit user, reset password/PIN, suspend/activate, guard against self-lockout/last-admin demotion)
     - `DELETE /api/admin/users/{user_id}` (cannot delete self)
     - `POST /api/admin/users/{user_id}/impersonate` (issues signed impersonation cookie with `imp_by=admin.id`)
     - `GET /api/admin/cache-stats` (admin-only telemetry)
   - Public health endpoint: `GET /api/health`.

5. **Phase 2 Tracking, Up Next, Rewatches & Custom Lists (`backend/app/services/tracking_service.py`, `routers/tracking.py`):**
   - `GET /api/tracking/up-next`: Smart queue finding the next **already aired** unwatched regular episode per active (`Watching`) TV show; once every aired episode is watched it surfaces the next announced episode as `is_upcoming: true` with `next_episode_air_date` + `days_until_air` and no Mark Watched action. Returns progress % and `remaining_minutes` computed strictly over aired regular episodes (excluding future/TBA unaired episodes), plus user's `spoiler_shield` preference. Marking an episode watched keeps its card in place in the UI (the same show's next episode replaces it at the same index) until a manual refresh.
   - `GET /api/tracking/shows/{tmdb_id}/progress`: Watched logs for active `current_rewatch`, per-season progress counts, and all `rewatch_cycles`.
   - `POST /api/tracking/episodes/watch` & `DELETE /api/tracking/episodes/watch/{tmdb_id}/{season}/{ep}`: One-tap episode logging & auto-completion check.
   - `PATCH /api/tracking/episodes/log`: Half-star rating (`0.5–5.0`), mood reaction (`Mind-Blown`, `Cozy`, `Cried`, `Tense`, `Hilarious`, `Slow Burn`), `favorite_character`, and private notes.
   - `POST /api/tracking/episodes/mark-season` & `POST /api/tracking/episodes/mark-up-to`: Bulk season toggle and mark-up-to-episode from `S01E01`.
   - `GET/POST /api/tracking/rewatch/{media_type}/{tmdb_id}[/start|/complete]`: Multi-watch cycle tracking with separate completion dates.
   - `GET/POST/PATCH/DELETE /api/lists*`: Custom list management and item membership.

6. **Phase 3 Importers, Backups, IMDb Sync, Calendar, Webhooks & Analytics (`backend/app/routers/phase3.py`):**
   - `ImporterService` (`app/services/importer_service.py`): Throttled (5 req/s) resumable worker supporting TV Time GDPR (`.zip`/`.csv`/`.json` via `tvdb_id`), IMDb CSV (`Const`), Letterboxd (`.zip`/`.csv`), Trakt JSON, Simkl JSON, MyAnimeList (`.xml`/`.xml.gz`), and TrackTV JSON backups.
   - `backup_service.py`: `GET /api/backup/export.json` & Admin `GET /api/admin/backup/sqlite` (`sqlite3.Connection.backup()` online snapshot).
   - `imdb_sync_service.py`: Non-blocking conditional startup IMDb bulk sync (`24h` TTL via `imdb_sync_interval_hours`, `If-None-Match`/`If-Modified-Since` `304`, 1h error cooldown, async lock, IPv4 fallback) + APScheduler nightly (`03:15`) streaming gzip TSV loader for `title.ratings.tsv.gz` + daily (`04:00`) TMDB `/tv/changes` intersection refresh & status-change webhook alerts.
   - `calendar_service.py`: Local TZ calendar (`GET /api/calendar`), Next Airing Countdown, RFC 5545 `.ics` feed (`GET /api/calendar/feed/{token}.ics`), and `ntfy`/`Telegram`/`Discord`/`Home Assistant` webhooks + daily (`08:00`) airing alerts.
   - `stats_service.py`: `GET /api/stats/overview` returning Yearly Wrapped, total watch hours, 365-day activity heatmap, genre/decade/country/mood/rating breakdowns, binge velocity, longest streak, and completion vs. drop rates.

7. **Phase 4 Local Hybrid Recommendation Engine (`backend/app/services/recommendation_service.py`, `routers/phase4.py`):**
   - Pure-Python sparse TF-IDF & cosine similarity scorer (zero heavy ML binary wheels) over genres, TMDB keywords, cast, showrunners/directors, origin country, language, runtime bucket, and release decade.
   - Multi-signal weighting: boosts high ratings (`>=4★`), positive reaction tags, and rewatches; applies explicit negative vectors for `Dropped` shows and low ratings (`<=2.0★`).
   - `GET /api/recommendations`: Supports `mode=for_you|tonight`, `max_runtime`, `mood`, `language`, `min_rating`, `exclude_genres`, `from_watchlist=true`, plus temporary `exclude_ids` + `seed` refresh rotation (without touching `hidden_titles`), returning `match_percent` + up to 3 explainable `match_reasons` per card. Excludes all `user_library` statuses (`Watching`, `Plan to Watch`, `On Hold`, `Completed`, `Dropped`) unless `from_watchlist=true` on Tonight's Pick.
   - `GET /api/recommendations/blend`: Intersects two household users' taste vectors (harmonic balance + shared watchlist boost) for shared movie/show night picks; excludes `user_library` titles for both users, exposes `include_watchlist` (default `true`, toggled in UI), and supports `exclude_ids` + `seed` refresh rotation.
   - `GET /api/discover/trending`: Excludes all `user_library` statuses and `hidden_titles`, automatically fetching trending page 2 (via 6h LRU cache) or falling back to local `media_cache` if filtering leaves fewer than 18 items, and supports temporary `exclude_ids` + `seed` refresh rotation.

8. **Phase 5 Media Server Scrobbling, Franchise Timeline & PWA (`backend/app/services/scrobble_service.py`, `routers/phase5.py`):**
   - `POST /api/scrobble/{jellyfin|plex|emby}/{token}`: Accepts Jellyfin/Emby JSON and Plex `multipart/form-data` / form-urlencoded `payload`, resolves TMDB/IMDb/TVDB IDs, auto-logs episode/movie completions, records `media_server_inventory` (`in_media_server` badge on `MediaDetailResponse`), and logs `scrobble_events`.
   - `GET /api/media/movie/{tmdb_id}/collection`: Fetches & sorts TMDB `belongs_to_collection` parts chronologically with user library statuses.

 9. **Hidden Titles & Dismissal State (`backend/app/services/hidden_title_service.py`, `routers/hidden.py`):**
    - `GET/POST /api/hidden` & `DELETE /api/hidden/{media_type}/{tmdb_id}`: Per-user permanent hide/unhide of Discover or Picks cards (saves title/poster snapshot so the `/hidden` page can restore context even after the cache expires).
    - `HiddenTitleService.hidden_keys()` is consulted by `MediaService.get_trending()` (including the zero-API local fallback) and by `RecommendationService` for For You, Tonight, and Watch-Together Blend candidate generation, so hidden titles never return in Discover or any Picks mode until unhidden.

---

## 6. Frontend UX & Visual System

- **Aesthetic:** Midnight Screening Room (`#090A0F` canvas, `#11141D` elevated cards, `Instrument Serif` display titles, `Plus Jakarta Sans` UI, `JetBrains Mono` metrics, warm amber `#F59E0B` accent + adaptive backdrop color radial glow on detail pages).
- **Custom Brand Logo & Icons (`Logo.tsx`, `frontend/public/`):** Cropped `logo.png` (without `"LOCAL"` badge) plus generated `favicon.ico`, `favicon-32.png`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, and `icon-maskable.png`.
- **Two-Tier Command Navbar (`Navbar.tsx`):** Centered `max-w-2xl` Command Search bar (`All`/`TV Shows`/`Movies`/`Cached Only`, `↑`/`↓`/`Enter`, Recently Opened & Quick Jump) in Tier 1; spacious non-wrapping desktop navigation rail in Tier 2; mobile full-width search bar + fixed bottom nav bar.
- **URL Query Parameter State Sync (Browser Back/Forward + Deep Links):**
  - `HomePage.tsx` (`/`): `?type=tv|movie`
  - `RecommendationsPage.tsx` (`/picks`): `?tab=tonight|blend`
  - `LibraryPage.tsx` (`/library`): `?status=Watching|Plan+to+Watch|On+Hold|Completed|Dropped`
  - `StatsPage.tsx` (`/stats`): `?year=2026|2025|2024`
  - `CalendarPage.tsx` (`/calendar`): `?month=YYYY-MM` (memoized `cursor` via `useMemo` to avoid re-fetch loops)
  - `DetailPage.tsx` (`/:mediaType/:id`): `?season=N` (`replace: true` on season click; defaults to first incomplete regular season when omitted)
- **Keyboard Shortcuts:** `/` focuses search, `m` toggles library status on detail page, `Esc` closes dropdowns/modals, `?` opens shortcut cheat sheet.
- **Pages:**
  - `LoginPage.tsx`: Household profile cards + password/PIN login + default `tracktv`/`tracktv` hint.
  - `HomePage.tsx`: Spotlight hero + Discover grid (`All` / `TV Series` / `Movies`) + skeleton loaders; hero and every grid card expose a `HideButton` and re-fetch trending locally after dismissal. Its Up Next quick-mark strip also respects `is_upcoming` (countdown pill instead of mark action).
  - `DetailPage.tsx`: Adaptive backdrop glow, OTT streaming badges by country, Binge-Time Calculator, Cast Cross-Reference strip, `PersonModal`, lazy-loaded Seasons & Episodes explorer, Similar recommendations.
  - `LibraryPage.tsx`: Personal isolated library filtered by status.
  - `ProfilePage.tsx`: Self-service display name, avatar color, OTT country, password & PIN management.
  - `UpNextPage.tsx`: Smart Up Next queue, Spoiler Shield toggle + per-card reveal, remaining binge-time bar, one-tap Mark Watched, and "Surprise Me Tonight" picker; aired-only cards stay in place when marked (same index advances to the next episode), and announced episodes render an Upcoming badge + air date + days-left countdown with no mark action.
  - `EpisodeJournalModal.tsx` & `StarRating.tsx`: Half-star (`0.5–5.0`) ratings, mood reaction tags, cast-suggested favorite character picker, and private notes.
  - `ListsPage.tsx`: Custom lists overview & detail editor.
  - `ImporterPage.tsx`: Multi-format drag-and-drop importer with live polling progress + JSON & SQLite backup downloads.
  - `CalendarPage.tsx`: Next Airing Countdown strip, monthly release calendar grid, `.ics` feed copy/rotate, and webhook notification manager.
  - `StatsPage.tsx`: Yearly Wrapped summary card, 52-week CSS activity heatmap, and genre/decade/country/mood/rating breakdowns.
  - `RecommendationsPage.tsx` (`/picks`): Hybrid For You, Tonight's Pick filters (incl. Plan-to-Watch backlog toggle), Watch-Together Blend partner picker, Taste DNA strip, and Quick-Compare side-by-side modal; every Pick has a Hide control that persists the dismissal and refreshes the current mode, plus a "Hidden Picks" shortcut.
  - `IntegrationsPage.tsx` (`/integrations`): Jellyfin, Plex & Emby webhook generator + live scrobble log.
  - `WatchlistWheelModal.tsx`: Animated "Spin the Wheel" roulette picker in `LibraryPage.tsx`.
  - `HideButton.tsx`: Reusable confirm-then-dismiss control for Discover hero/cards; suppresses link navigation and calls `POST /api/hidden`.
  - `HiddenPage.tsx` (`/hidden`): Searchable grid of permanently dismissed titles with poster/year context and one-click Unhide; linked from the desktop/mobile nav, profile menu, and Picks header.
  - **App-Grade No-Zoom PWA (`index.html`, `index.css`, `main.tsx`, `manifest.webmanifest`, `sw.js`, `Navbar.tsx`):** `maximum-scale=1.0, user-scalable=no, viewport-fit=cover`, `touch-action: manipulation`, `overscroll-behavior: none`, `gesturestart`/multi-touch pinch block, `>=16px` mobile inputs to prevent iOS focus zoom, fixed mobile bottom navigation bar with "More" sheet, standalone Service Worker caching app shell + immutable WebP images, and desktop/mobile PWA install prompt.
  - `AdminPage.tsx`: Default-password security warning, Add User form, user roster with Edit/Reset, Suspend/Activate, Delete, **Impersonate** button, plus manual IMDb/TV-changes sync controls.
  - `CacheStatsPage.tsx`: Live hit ratio, outbound call count, coalescing/304 saves, circuit breaker state, SQLite row counts, and WebP disk quota meter.
  - **Impersonation Banner (`App.tsx`):** Persistent top banner when impersonating with one-click **Return to Admin**.

---

## 7. Importer Research Notes (Planned for Phase 3)

Researched real-world backup formats to ensure full feasibility in Phase 3:
- **TV Time GDPR ZIP:** Contains `tracking-prod-records*.csv` / `shows.json` / `movies.json` / `watchlist.csv` keyed primarily by `tvdb_id` + UTC timestamps -> matches `media_cache.tvdb_id` or TMDB `/find/{tvdb_id}?external_source=tvdb_id`.
- **IMDb CSV:** Columns `Const` (`tt...`), `Your Rating`, `Date Rated`, `Title`, `Title Type` -> matches `imdb_id` via TMDB `/find/{imdb_id}?external_source=imdb_id`.
- **Letterboxd ZIP:** `watched.csv`, `diary.csv`, `ratings.csv`, `watchlist.csv`, `reviews.csv`, custom lists.
- **Trakt Raw Export ZIP:** JSON files for watched history, ratings, watchlist (free for all Trakt users).
- **Simkl JSON/CSV & MyAnimeList `.xml.gz`:** `<anime>` nodes (`series_animedb_id`, `my_watched_episodes`, `my_score`, `my_status`).

---

## 8. Build & Verification Commands

```bash
# Build & run backend tests inside ARM64 container
docker-compose build
docker run --rm -e PYTHONPATH=/app -v "$(pwd)/backend/tests:/app/tests:ro" -v "$(pwd)/backend/pytest.ini:/app/pytest.ini:ro" tracktv-tracktv:latest python -m pytest -v /app/tests

# Start production single-container stack (port 4567)
docker-compose up -d --build
curl -sf http://127.0.0.1:4567/api/health
```

---

## 9. Phase History Changelog

- **Phase 1 (2026-12-16):** Scaffolded multi-stage ARM64 Dockerfile + Compose (`/data` + `/tmp` tmpfs), SQLite WAL + Alembic (`0001`, `0002`), centralized `TMDBClient` (token-bucket, singleflight, ETag `304`, `429` + circuit breaker, 20m search LRU), WebP image cache with 500MB LRU + accent sampling, SQLite FTS5 instant search, Cast Cross-Reference, Binge Calculator, OTT badges, multi-user scrypt/HMAC-cookie auth (`tracktv`/`tracktv` default admin), full Admin Controls + one-click User Impersonation, and bespoke React/Vite UI. Verified 6/6 pytest + live Docker Compose smoke checks.
- **Phase 2 (2026-12-16):** Added Alembic `0003_phase2_tracking` (`rewatch_cycles`, `user_library.current_rewatch`, `user_library.reaction_tag`), `TrackingService` & `/api/tracking/*` + `/api/lists/*` routers, Smart "Up Next" Queue with "Surprise Me Tonight" picker, global & per-episode Spoiler Shield, bulk Mark Season & Mark Up To Here, Rewatch Engine with separate completion timestamps, half-star (`0.5–5.0`) ratings, 6 reaction tags, cast-suggested favorite character picker, private notes, and Custom Lists UI. Verified 7/7 pytest + live Docker Compose migration & endpoint checks.
- **Phase 3 (2026-12-16):** Added Alembic `0004_phase3_importers_calendar_stats` + `apscheduler==3.11.0`, resumable 5 req/s multi-source importers (TV Time GDPR, IMDb CSV, Letterboxd, Trakt, Simkl, MyAnimeList XML, TrackTV JSON), portable JSON + online SQLite backups, streaming nightly IMDb `title.ratings.tsv.gz` sync + daily `/tv/changes` intersection refresh, local-TZ release calendar + Next Airing Countdown + RFC 5545 `.ics` feed + `ntfy`/`Telegram`/`Discord`/`Home Assistant` webhooks, and Yearly Wrapped + 52-week heatmap analytics. Verified 9/9 pytest + live Docker Compose smoke checks.
- **Phase 4 (2026-12-16):** Added pure-Python TF-IDF/cosine `RecommendationService` & `/api/recommendations*` router with positive/negative (`Dropped` / `<=2.0★`) multi-signal weighting, explainable match reasons, Tonight's Pick filters (`max_runtime`, `mood`, `language`, `min_rating`, `exclude_genres`, `from_watchlist`), Watch-Together household Blend, Taste DNA strip, and Quick-Compare modal (`RecommendationsPage.tsx`). Verified 10/10 pytest + live Docker Compose smoke checks.
- **Phase 5 (2026-12-16):** Added Alembic `0005_phase5_scrobble_ecosystem`, Jellyfin/Plex/Emby scrobble webhook pipeline + `"In My Media Server"` inventory badges + `/integrations` hub, Franchise Watch-Order Timeline for movie collections, `"Spin the Wheel"` watchlist picker, fixed mobile bottom navigation bar with More drawer, app-grade no-zoom PWA (`manifest.webmanifest`, `sw.js`, PNG/SVG icons, `user-scalable=no`, `touch-action: manipulation`, iOS gesture/focus-zoom prevention), and `GET`/`HEAD` SPA static serving. Verified 11/11 pytest + live Docker Compose smoke checks.
- **Port & GitHub Polish (2026-12-16):** Standardized default port to `4567` globally (`Dockerfile`, `docker-compose.yml`, `.env.example`, `vite.config.ts`), and added `README.md`, `LICENSE`, `.dockerignore`, `.github/workflows/ci.yml`, and `.github/ISSUE_TEMPLATE/*`.
- **Storage Split & 4 GB Image Cache (2026-12-16):** Set `IMAGE_CACHE_MAX_MB=4096` (4 GB) as default across code, Compose, and `.env*`; split SQLite and storage into `./data/config` (`tracktv.db`, `.secret_key`, `imports/`) and `./data/cache` (`cache.db`, `image_cache/`) with Alembic `0006_split_cache_db` and two separate Docker Compose volume mounts so `data/cache` is safely wipeable/excludable from scheduled backups.
- **Header & Command Search Redesign (2026-12-19):** Redesigned `Navbar.tsx` into a two-tier Cinema header on desktop (`TrackTV` brand + generous `max-w-2xl` centered Command Search bar + utility/profile controls in Tier 1; spacious non-wrapping navigation rail in Tier 2) and a full-width search bar row on mobile; added instant search filter tabs (`All`, `TV Shows`, `Movies`, `Cached Only`), `↑`/`↓`/`Enter` keyboard navigation, and Recently Opened + Quick Jump panel on empty focus. Also added per-key `WeakValueDictionary` async locks in `MediaService` and `ImageCacheService` to prevent `UNIQUE constraint failed` races when `DetailPage` fires concurrent cold fetches.
- **Library Status & Completion Rules (2026-12-19):** Removed `"Up Next"` from library statuses (kept the `/up-next` queue fed by `"Watching"` shows, with Alembic `0007_remove_up_next_status` migrating existing `"Up Next"` rows to `"Watching"`); enforced strict TV completion rules blocking `Completed` unless the series is `Ended` or `Canceled` and every regular season (`>= 1`, excluding Specials/Bonus) has all episodes watched; auto-moves new/paused/dropped TV series to `"Watching"` whenever an episode is marked watched; added confirmation modal in `DetailPage.tsx` (and optional `episode_number` in `POST /api/tracking/episodes/mark-up-to`) prompting to mark earlier regular episodes & seasons when marking a later episode or season (excluding Specials/Bonus).
- **Cinema Polish, Performance, Startup IMDb & Admin Debug Mode (2026-12-19):** Replaced SVG wordmark logo with custom cropped `logo.png` + generated full app/PWA/Apple icon set (removing `"LOCAL"` badge); hardened no-zoom app behavior across mobile touch and macOS trackpad/keyboard; removed technical jargon copy across pages and gated cache/SWR/FTS5 telemetry behind a persistent Admin-only `debug_mode` (`app_settings` + Alembic `0008_app_settings`); synced `Discover` & `Picks` tabs to URL query params for flawless browser Back/Forward navigation; balanced `HomePage` trending grid via `ResizeObserver` so rows never leave a single orphan card at any viewport; upgraded `Up Next` "Surprise Me Tonight" to an interactive Spotlight Modal; defaulted `DetailPage` TV season selector to the user's current unwatched regular season; made TMDB/IMDb rating pills clickable external links; added conditional non-blocking startup IMDb bulk sync (`24h` TTL + `If-None-Match`/`If-Modified-Since` `304` + 1h error cooldown + async lock), IPv4 fallback on `ConnectTimeout`/`ConnectError` in `TMDBClient` & IMDb sync for mobile hotspots, FastAPI `GZipMiddleware`, and client CPU/GPU optimizations (removed `blur-3xl`/per-card `backdrop-blur-md`, parallelized detail+progress load, added `decoding="async"` & `content-visibility: auto`).
- **URL Query Sync Across All Tabbed Views & `AGENTS.md` (2026-12-20):** Extended `useSearchParams` state persistence to `LibraryPage` (`?status=`), `StatsPage` (`?year=`), `CalendarPage` (`?month=`, memoized to avoid re-fetch loops), and `DetailPage` (`?season=`); renamed `REBUILD_PROMPT.md` to `AGENTS.md` with complete rebuild instructions, environment quirks, and auto-update convention.
- **Aired-Only Up Next, Stable Queue & Hidden Titles (2026-12-20):** `GET /api/tracking/up-next` now returns only already-aired unwatched episodes per show and, once all aired episodes are watched, surfaces the next announced episode as `is_upcoming` with `air_date` + `days_until_air` and a "Not Aired Yet" action area (no Mark Watched action); upcoming cards reuse the show backdrop when no episode still exists so image layout stays identical to aired cards. `UpNextPage`/`HomePage` keep the marked card in place at the same index instead of reordering the queue until refresh. Added permanent per-user `hidden_titles` (Alembic `0009_hidden_titles`), `/api/hidden*` hide/list/unhide APIs, `HiddenTitleService`, and `HideButton` controls on Discover hero/cards and every Picks card so dismissed titles never return in trending, For You, Tonight, or Blend. Added a searchable `/hidden` management page with prominent poster/title context and a full-width one-click Unhide action. Verified 12/12 pytest + live Docker Compose migration/build/API smoke checks.
