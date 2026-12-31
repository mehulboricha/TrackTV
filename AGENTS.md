# TrackTV — Agent Context & Regeneration Blueprint

> **Maintenance Protocol:**
> 1. **Read `AGENTS.md` before making non-trivial changes** to preserve architecture, schemas, and invariants.
> 2. **Automatically update the relevant sections of `AGENTS.md`** whenever features, architecture, schemas/migrations, dependencies, configs, deployment steps, or important bug fixes change—without needing to be asked—and push to `origin/main` when network permits.

---

## 1. Project Overview & Guardrails

**TrackTV** is a self-hosted, privacy-first TV show, movie, miniseries, and anime tracker inspired by TV Time, built for **macOS Apple Silicon (`arm64`)** development and **Raspberry Pi 4 (`linux/arm64`)** production via single-container Docker Compose.

### Non-Negotiable Guardrails
1. **Zero Bloat on Pi 4:** Single-container multi-stage Docker build (`node:22-alpine` builds the Vite static bundle -> `python:3.12-slim` runs a single-process Python runner serving FastAPI `/api/*` and static SPA assets). Never run a separate Node SSR server in production.
2. **Minimal External API Calls & 175-Day TMDB Cap:** Normal browsing makes **zero** external API calls. All cached metadata (`media_cache`, `season_cache`, `person_cache`) and local WebP images (`image_cache`) enforce a strict `<= 175-day` TTL (`watch_providers_cache` uses `14` days, `1..30`).
3. **Permanent, Portable User Data:** User profiles, libraries, episode logs, lists, scrobble tokens, and hidden titles live in `/data/config/tracktv.db` (alongside `certs/` and `.secret_key`), strictly decoupled from disposable re-fetchable caches and temporary staging files in `/data/cache/cache.db`, `/data/cache/image_cache/`, `/data/cache/imports/`, and `/data/cache/backups/`.
4. **SD Card/SSD Wear & Clean Mounts:** Mount `./data/config:/data/config` (critical backup volume) separately from `./data/cache:/data/cache` (disposable cache + rolling backups), and mount `/tmp` as `tmpfs` (`64m`, `noexec,nosuid`).
5. **Secret Hygiene:** Never commit, log, or expose `.env` secrets, `TMDB_API_KEY`, `SECRET_KEY`, `ca.key`, `server.key`, or personal IPs/hostnames.
6. **Local-Only Frontend Assets & Fonts:** Never load fonts, scripts, or UI assets from external CDNs (no Google Fonts, no external JS/CSS CDNs). All fonts (`@fontsource/plus-jakarta-sans`, `@fontsource/instrument-serif`, `@fontsource/jetbrains-mono`) and static assets must be self-hosted locally inside the Vite bundle for zero-leak privacy, LAN-only resilience, and offline PWA support.

---

## 2. Tech Stack & Dependencies

- **Backend (`backend/requirements.txt`, Python 3.12):**
  - `fastapi==0.168.4`, `uvicorn[standard]==0.58.0`, `python-multipart==0.0.37`
  - `sqlalchemy[asyncio]==2.1.10`, `aiosqlite==0.22.1`, `alembic==1.20.1`
  - `pydantic==2.14.4`, `pydantic-settings==2.16.4`
  - `httpx==0.29.0`, `pillow==13.0.0`, `apscheduler==3.11.4`, `cryptography==50.0.0`
  - Tests: `pytest==9.2.0`, `pytest-asyncio==1.5.0`
- **Frontend (`frontend/package.json`, Node 22 / Vite 6):**
  - `react@^19.1.0`, `react-dom@^19.1.0`, `react-router-dom@^7.5.3`, `lucide-react@^0.577.0`
  - `@fontsource/plus-jakarta-sans`, `@fontsource/instrument-serif`, `@fontsource/jetbrains-mono` (self-hosted local fonts)
  - `typescript@^5.8.3`, `vite@^6.3.5`, `tailwindcss@^4.1.4`, `@tailwindcss/vite@^4.1.4`
- **SQLite Pragmas (`backend/app/db/session.py` & `backend/alembic/env.py`):**
  - `PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON; PRAGMA busy_timeout=5000; PRAGMA cache_size=-16000; PRAGMA temp_store=MEMORY;`
  - Shutdown executes `PRAGMA wal_checkpoint(TRUNCATE)`.

---

## 3. Architecture & File Map

```text
tracktv/
├── .dockerignore, .editorconfig, .env.example, .gitattributes, .gitignore
├── CONTRIBUTING.md, LICENSE, README.md, SECURITY.md
├── AGENTS.md
├── Dockerfile                     # Multi-stage: node:22-alpine + gzip -> python:3.12-slim non-root 1000:1000
├── docker-compose.yml             # Local build; ports 4567 & 4568; /data/config, /data/cache, /tmp tmpfs
├── docker-compose.ghcr.yml        # Prebuilt ghcr.io/mehulboricha/tracktv:latest compose
├── .github/
│   ├── dependabot.yml
│   ├── ISSUE_TEMPLATE/ (bug_report.yml, feature_request.yml, config.yml)
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/
│       └── ci.yml                 # Backend ruff/pytest/audit, frontend tsc/build/audit, verify-amd64/arm64 + live smoke test + Trivy, publish-ghcr (`:latest`/`:edge`) + safe OCI prune
├── backend/
│   ├── alembic.ini, pytest.ini, requirements.txt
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
│   │       ├── 0009_hidden_titles.py
│   │       ├── 0010_v2_core_hardening.py
│   │       └── 0011_v2_1_features.py
│   ├── app/
│   │   ├── config.py              # Pydantic Settings, runtime profile auto-tuning (`detect_runtime_profile`), paths
│   │   ├── main.py                # FastAPI app, lifespan (APScheduler, IMDb startup, WAL checkpoint), static/SPA
│   │   ├── server.py              # Single-process dual-port uvicorn runner (HTTP 4567 + hot-reloadable HTTPS 4568)
│   │   ├── db/
│   │   │   ├── models.py          # Dual DeclarativeBase: Base (config) & CacheBase (cache)
│   │   │   └── session.py         # Async engines, WAL pragmas, DB init, FTS5 setup
│   │   ├── schemas/               # auth, calendar, hidden, importers, media, recommendations, scrobble, stats, tracking
│   │   ├── services/
│   │   │   ├── auth.py            # scrypt hashing, HMAC-SHA256 cookies, token_version, login rate-limiter
│   │   │   ├── backup_service.py  # JSON export, online sqlite3.Connection.backup(), rolling gzipped backups + restore/delete
│   │   │   ├── calendar_service.py# Local-TZ calendar, .ics feed, ntfy/Telegram/Discord/HA webhooks
│   │   │   ├── cert_service.py    # ECDSA P-256 Root CA + 395-day Apple-compliant leaf certs + .mobileconfig
│   │   │   ├── hidden_title_service.py
│   │   │   ├── image_cache.py     # WebP resize (Semaphore(3)), dominant/muted hex, last_accessed_at LRU, 75% disk cap
│   │   │   ├── imdb_sync_service.py # Conditional 24h startup + nightly 03:15 gzip TSV loader + /tv/changes
│   │   │   ├── importer_service.py# Resumable 5 req/s queue (TV Time, IMDb, Letterboxd, Trakt, Simkl, MAL, JSON)
│   │   │   ├── integrations_service.py # Jellyfin/Plex/Emby pull sync, Sonarr/Radarr/Overseerr, optional AI curator
│   │   │   ├── media_service.py   # Single-call enrichment (+videos), SWR, Cast Cross-Ref, Binge Calc, FTS5 search
│   │   │   ├── recommendation_service.py # Pure-Python TF-IDF/cosine, MMR diversity, Track D steering, Blend
│   │   │   ├── scrobble_service.py# Jellyfin/Plex/Emby webhook receiver & media_server_inventory
│   │   │   ├── stats_service.py   # Yearly Wrapped, 52-week heatmap, streaks, breakdowns
│   │   │   ├── tmdb_client.py     # TokenBucket, singleflight, ETag 304, 404 negative cache, daily telemetry, URL redaction, circuit breaker, IPv4 fallback, WAN status
│   │   │   ├── tracking_service.py# Batched Up Next, Waiting for Season, historical logs, completion rules, rewatches
│   │   │   └── user_cache.py      # Per-user in-memory micro-cache + ETag generation & write invalidation
│   │   └── routers/               # admin, auth, calendar, certs, health, hidden, images, importers, integrations, media, recommendations, scrobble, stats, tracking
│   └── tests/                     # conftest.py + 8 test modules (auth, hidden/upcoming, phase2-5, tmdb/cache, v2)
└── frontend/
    ├── index.html, package.json, tsconfig.json, vite.config.ts
    ├── public/
    │   ├── apple-touch-icon.png, apple-touch-icon-precomposed.png, favicon.ico, logo.png
    │   ├── manifest.webmanifest   # Standalone PWA manifest + shortcuts
    │   ├── sw.js                  # Service Worker (tracktv-pwa-v5): shell + manifest + /api/images/* CacheFirst
    │   └── icons/                 # apple-touch-icon.png, favicon-32.png, icon-192.png, icon-512.png, icon-maskable.png
    └── src/
        ├── App.tsx, index.css, main.tsx
        ├── api/
        │   ├── cache.ts           # Memory LRU + IndexedDB SWR cache, offline mutation queue, haptic/badge helpers
        │   └── client.ts          # Typed API client, dedupeInflight, cachedGet, queueableMutate
        ├── hooks/useKeyboardShortcuts.ts
        └── components/            # AdminPage, CacheStatsPage, CalendarPage, CommandPaletteModal, DetailPage, EpisodeJournalModal, HideButton, HomePage, ImporterPage, IntegrationsPage, LibraryPage, ListsPage, LoginPage, Logo, MediaCard, Navbar, PersonModal, ProfilePage, RecommendationsPage, ShortcutModal, StarRating, StatsPage, UpNextPage, WatchlistWheelModal
```

### Module Communication
- `server.py` creates one `asyncio` event loop running HTTP (`4567`) and, when certs exist (or hot-reloaded by `/api/certs/generate`), HTTPS (`4568`) sharing a single `FastAPI` instance (`main.py`).
- `main.py` serves `/api/*`, serves pre-compressed `.gz` Vite assets when `Accept-Encoding: gzip` is present, and falls back to `static/index.html` for client-side routes.
- Frontend `client.ts` deduplicates concurrent GETs (`dedupeInflight`), serves true SWR from `Memory LRU + IndexedDB` (`cache.ts`) with `ETag` / `If-None-Match` (`304`) revalidation and strict `mutatingFetch`/`queueableMutate` invalidation, prefetches `MediaCard` details on hover + top `Up Next` items on idle, and flushes offline check-ins/ratings (`offline_queue`) on reconnect and authenticated boot.

---

## 4. Data Models & Contracts

### Permanent Database (`/data/config/tracktv.db` — `Base`, Alembic-managed)
- `app_settings`: `key` (PK), `value`, `updated_at` (`debug_mode`, `backups_enabled`).
- `users`: `id`, `username` (unique), `display_name`, `avatar_color`, `pin_hash`, `password_hash`, `role` (`admin`|`member`), `is_active`, `token_version` (int, default `1`), `spoiler_shield`, `preferred_country`, `created_at`.
- `user_library`: `id`, `user_id` (FK), `tmdb_id`, `media_type` (`movie`|`tv`), `imdb_id`, `tvdb_id`, `title`, `poster_path`, `status` (`Watching`|`Plan to Watch`|`On Hold`|`Dropped`|`Completed`), `rating` (`0.5–5.0`), `reaction_tag`, `rewatch_count`, `current_rewatch`, `include_specials`, `notes`, `added_at`, `updated_at`. Unique `(user_id, tmdb_id, media_type)`.
- `episode_logs`: `id`, `user_id`, `tmdb_id`, `season_number`, `episode_number`, `watched_at` (nullable for undated historical backfills), `rewatch_number`, `rating`, `reaction_tag`, `favorite_character`, `notes`. Unique `(user_id, tmdb_id, season_number, episode_number, rewatch_number)`.
- `rewatch_cycles`: `id`, `user_id`, `tmdb_id`, `media_type`, `cycle_number`, `started_at`, `completed_at`, `rating`, `notes`.
- `hidden_titles`: `user_id`, `tmdb_id`, `media_type`, `title`, `poster_path`, `hidden_at`. Unique `(user_id, tmdb_id, media_type)`.
- `custom_lists` (`is_shared` bool, `rule_json` JSON for dynamic Smart Lists) & `custom_list_items` (`position`, `added_at`).
- `household_nudges`: `id`, `from_user_id` (FK), `to_user_id` (FK), `tmdb_id`, `media_type`, `title`, `poster_path`, `note`, `is_mystery`, `status` (`pending`|`accepted`|`dismissed`), `created_at`.
- `import_jobs`, `notification_channels`, `user_calendar_tokens`, `media_server_tokens` (`jellyfin`|`plex`|`emby`|`generic`), `media_server_inventory`, `scrobble_events`.

### Disposable Cache Database (`/data/cache/cache.db` — `CacheBase`)
- `media_cache` (`(tmdb_id, media_type)` PK, `etag`, `status`, `imdb_id`, `tvdb_id`, `cached_at`, `expires_at`), `season_cache`, `watch_providers_cache`, `person_cache`, `image_meta` (incl. `dominant_hex`, `muted_hex`, `last_accessed_at`), `imdb_ratings` (`tconst` PK), `sync_state`, `media_fts` (SQLite FTS5 `unicode61`).

### Key API Contracts
- **Health & Connectivity:** `GET /api/health` (public), `GET /api/connectivity` (WAN status + active probe).
- **Auth & Setup:** `GET /api/auth/setup-status`, `POST /api/auth/setup` (First-Run Setup Wizard when `users` is empty), `GET /api/auth/profiles`, `POST /api/auth/login` (password, rate-limited), `POST /api/auth/logout`, `GET/PATCH /api/auth/me`, `POST /api/auth/stop-impersonate`.
- **Admin & Backups:** `GET/POST/PATCH/DELETE /api/admin/users*`, `POST /api/admin/users/{id}/impersonate`, `GET/PATCH /api/admin/settings` (`debug_mode`, `backups_enabled`, `https_only`, `cache_max_mb`, `metadata_ttl_days`, `watch_providers_ttl_days`, `image_cache_ttl_days`, `backup_retention_count`, `tmdb_rate_limit_rps`, `tmdb_api_key`), `POST /api/admin/cache-gc`, `GET /api/admin/cache-stats`, `GET /api/admin/backups`, `POST /api/admin/backups/run`, `POST /api/admin/backups/{filename}/restore`, `DELETE /api/admin/backups/{filename}`, `GET /api/admin/backup/sqlite`.
- **Certs:** `GET /api/certs/info`, `GET /api/certs/ca.crt`, `GET /api/certs/tracktv-ca.mobileconfig` (accessible to **all** users, admin and non-admin); `GET /api/certs/status`, `POST /api/certs/generate` (`require_admin`).
- **Media, Tracking & Discovery:** `GET /api/media/{type}/{id}`, `GET /api/media/tv/{id}/season/{n}`, `GET /api/media/search`, `GET /api/discover/trending`, `GET /api/images/{size}/{file}`, `GET /api/tracking/up-next` (returns `items` + `waiting_for_season`), `POST /api/tracking/episodes/watch` (`watched_with_user_ids` co-watch sync), `POST /api/tracking/episodes/mark-season`, `POST /api/tracking/episodes/mark-up-to`, `PATCH /api/tracking/episodes/log`, `GET /api/library/streaming-arrivals`, `GET /api/lists/{id}/arr-feed`, `GET/POST/PATCH /api/household/nudges*`, `GET/POST /api/hidden*`, `GET /api/recommendations*` (`for_you`, `tonight`, `blend`, `ai_curate`, `starter-deck`).
- **Ecosystem:** `POST /api/scrobble/{jellyfin|plex|emby|generic}/{token}`, `/api/integrations/*`, `/api/importers/*`, `/api/calendar*`, `/api/stats/overview`.

### URL Query Sync Contracts
- `HomePage` (`/`): `?type=tv|movie`
- `RecommendationsPage` (`/picks`): `?tab=tonight|blend`
- `LibraryPage` (`/library`): `?status=Watching|Plan+to+Watch|On+Hold|Completed|Dropped`
- `StatsPage` (`/stats`): `?year=YYYY`
- `CalendarPage` (`/calendar`): `?month=YYYY-MM`
- `DetailPage` (`/:mediaType/:id`): `?season=N&episode=E` (`episode` triggers smooth scroll + amber highlight to `#ep-N-E`).

---

## 5. Configuration & Deployment

### Environment Variables (`.env.example`)
- `DEFAULT_COUNTRY=IN`, `TZ=Asia/Kolkata`
- `CONFIG_DIR=/data/config`, `CACHE_DIR=/data/cache`
- `HOST_HTTP_PORT=4567`, `HOST_HTTPS_PORT=4568` (Docker host publish ports), `HTTP_PORT=4567`, `HTTPS_PORT=4568` (container listen ports)
- `PUID=1000`, `PGID=1000`, `LOG_LEVEL=WARNING`, `MEMORY_PROFILE=auto` (`auto` | `low` | `standard`; `low` reduces SQLite mmap/cache, LRU caps, and worker threads for hosts without cgroup memory limits)
- `tmdb_api_key` (v3 key or v4 token), cache cap (`cache_max_mb=4096` unified across `image_cache/` + `cache.db`), TTLs (`metadata_ttl_days=175`, `watch_providers_ttl_days=14`, `image_cache_ttl_days=175`), `tmdb_rate_limit_rps=10.0`, and `backup_retention_count=14` are persisted in `app_settings` and managed live in the Admin UI.

### Build, Test & Run Commands
- **Start/Rebuild Container (standalone binary):** `docker-compose up -d --build`
- **Health Check:** `curl -sf http://127.0.0.1:4567/api/health`
- **Backend Tests inside Container:**
  `docker cp backend/tests tracktv:/app/_tmp_tests && docker exec -e PYTHONPATH=/app tracktv python -m pytest /app/_tmp_tests -q`
- **Pre-Push Local Docker & Smoke Check Rule:** Before pushing changes to `main`, run `docker-compose up -d --build` (or `docker build` + temporary-volume boot smoke test), verify `curl -sf http://127.0.0.1:4567/api/health` returns HTTP `200`, and verify container logs have zero `ERROR`/`CRITICAL`/`Traceback` lines.
- **GHCR Multi-Arch Prune Rule (`.github/workflows/ci.yml`):** In a multi-arch OCI index, only the top-level index has tags (`latest`, `edge`); per-architecture child manifests (`linux/arm64`, `linux/amd64`) are untagged. Any GHCR prune script **must** resolve `.manifests[]?.digest` for every retained tag via `docker buildx imagetools inspect --raw`, abort if empty, preserve both tagged indexes and all referenced child digests, and verify every tag + `@sha256:...` child post-prune.
- **Lean Public Repo Policy:** Keep the repository lean—no GitHub Releases, no Git tags, no tag rulesets, no artificial starter issues, and no boilerplate `CODE_OF_CONDUCT.md` / `CHANGELOG.md` / `.github/release.yml` files.

---

## 6. Design Decisions & Invariants

- **Auth & Security:** Setup Wizard replaces default `tracktv`/`tracktv` seeding on fresh installs (unless `ADMIN_INITIAL_PASSWORD` is set). Per-IP/username login rate limiter protects passwords. Admin can edit any user's username (re-issuing the session cookie on self-edit); changing username, password, role, or `is_active` increments `token_version` to revoke existing HMAC cookies immediately. Cookies use `SameSite=Lax` and `Secure` over HTTPS.
- **Dual-Port HTTPS:** ECDSA P-256 Root CA (`ca.crt`/`ca.key`, 10y) + 395-day Apple-compliant leaf (`server.crt`/`server.key`) in `/data/config/certs/` (`0600` on keys; private keys are never exposed via API). Auto-renews leaf `< 30` days before expiry.
- **Library & Up Next Rules:** `"Up Next"` is not a library status (migrated to `"Watching"` in `0007`). Series cannot be marked `Completed` unless `status` is `Ended` or `Canceled` and all regular seasons (`>= 1`, excluding Specials unless `include_specials` is enabled for Up Next interleaving) are watched. Marking an episode watched moves a TV show to `"Watching"`. Marking a later episode/season prompts to mark earlier regular episodes/seasons. Up Next shows only aired unwatched episodes, then surfaces announced episodes as `is_upcoming` (or groups returning shows with no announced date into *Caught Up · Waiting for New Season*).
- **Backups:** Rolling gzipped SQLite snapshots live in `/data/cache/backups/` (toggleable via `backups_enabled` in Admin Settings; one-click Restore creates a pre-restore safety snapshot first; per-backup Delete enforces path-traversal checks).
- **Adaptive Recommendations (Track D) & LAN-Only Resilience (Track E):** Refresh on `/picks` applies session-scoped repulsion vectors away from skipped batches without mutating `hidden_titles`, with pivot explanation + session history backtrack + nudges. `TMDBClient` fails fast into Local-Only Mode when WAN is unreachable, serving cached/FTS5 data and pausing background syncs cleanly until WAN recovers.

---

## 7. Solved Gotchas & Edge Cases

1. **Mobile Hotspot IPv6 Timeouts:** `TMDBClient` and `imdb_sync_service` automatically retry with IPv4 transport (`local_address="0.0.0.0"`) on `ConnectTimeout`/`ConnectError`.
2. **`st_atime` LRU Trap on Pi 4:** `noatime`/`relatime` mounts break `st_atime` LRU. `ImageCacheService` tracks `last_accessed_at` in `image_meta` (throttled to <= 1 write/24h per image) and caps cache at `min(IMAGE_CACHE_MAX_MB, 75% free space)`.
3. **iOS Home Screen `"T"` Monogram:** iOS/macOS WebKit probes `/apple-touch-icon.png` and `/apple-touch-icon-precomposed.png` at root; SPA fallback previously returned `text/html`. Both PNGs are now served at root (`frontend/public/`) and cached by `sw.js` (`tracktv-pwa-v4`).
4. **HomePage "Up Next" Pop-In Lag:** `HomePage.tsx` now initializes `upNextItems` synchronously from `getMemCached`, hydrates from `getIdbCached`, and reserves a skeleton strip via `localStorage` hint (`tracktv_has_upnext_<id>`) to eliminate layout shift.
5. **macOS Sandbox Tooling:** Use `/Library/Developer/CommandLineTools/usr/bin/git` inside sandboxed shells if `/usr/bin/git` fails on `xcode_select_link`; use standalone `docker-compose` (not `docker compose`); and if the Docker daemon is not running, automatically run `colima start` before `docker-compose` / `docker` commands.
6. **Concurrent Cold Fetch Races:** `MediaService` and `ImageCacheService` use per-key `WeakValueDictionary` async locks to prevent `UNIQUE constraint failed` when `DetailPage` fires concurrent requests.

---

## 8. Current Status & Pending Work

- **Status:** TrackTV **v2.0.0** is feature-complete, running in single-container Docker (`4567` HTTP / `4568` HTTPS), verified (`13 passed` in `test_v2_features.py`, live `/api/health` ok), and synced with `origin/main` (including mobile Up Next layout polish, instant Home Up Next hydration, episode auto-scroll, and root `apple-touch-icon` PWA fix).
- **Pending:** None.
- **Public Repo & Screenshots:** Lean public repo (`README.md`, YAML issue forms, OCI Dockerfile labels, CI `permissions`/`concurrency`, synthetic demo screenshots in `docs/screenshots/`, and `docs/assets/social-preview.png`).
