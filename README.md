# TrackTV

**TrackTV** is a self-hosted, privacy-first TV show, movie, miniseries, and anime tracker inspired by TV Time—engineered for low-memory **Raspberry Pi 4 (`linux/arm64`)** and **Apple Silicon macOS (`arm64`)** deployments with zero-waste TMDB caching, multi-user household profiles, and a local TF-IDF recommendation engine.

---

## Highlights

- **Single-Container ARM64 Architecture:** Multi-stage Docker build compiles the React + Vite + Tailwind frontend and serves both `/api/*` and static SPA/PWA assets from a single Python 3.12 + FastAPI + Uvicorn worker (`SQLite` in `WAL` mode, `/tmp` on `tmpfs` to reduce SD card wear).
- **Strict 175-Day TMDB Caching & Rate-Limiting:**
  - Permanent user tables (`users`, `user_library`, `episode_logs`, `rewatch_cycles`, `custom_lists`, `imdb_ratings`) are strictly decoupled from cached metadata (`media_cache`, `season_cache`, `watch_providers_cache`, `person_cache`).
  - Single-call enrichment (`append_to_response=credits,keywords,external_ids,recommendations,watch/providers`), conditional `ETag` `304` Stale-While-Revalidate, singleflight request coalescing, token-bucket rate limiter (`10 req/s` default), `429` `Retry-After` backoff + circuit breaker, SQLite FTS5 instant local search, and a 500 MB LRU WebP image proxy with adaptive cinema backdrop accent sampling.
- **Multi-User Household Profiles & Admin Console:**
  - Scrypt-hashed passwords/PINs, HMAC-SHA256 `HttpOnly` cookies, household profile switcher, Admin User Management (create, edit, reset credentials, suspend, delete), and **one-click Admin Impersonation** with instant *Return to Admin*.
- **TV Time-Inspired Tracking UX:**
  - Smart **Up Next** queue with one-tap Mark Watched, bulk **Mark Season** and **Mark Up To Here**, toggleable **Spoiler Shield**, **Rewatch Engine** with separate completion dates, half-star (`0.5–5.0`) ratings, 6 mood reactions, cast-suggested favorite character journal, Custom Lists, and **Spin the Wheel** watchlist picker.
- **Importers, Backups, Calendar, Webhooks & Analytics:**
  - Resumable 5 req/s background importer supporting **TV Time GDPR**, **IMDb CSV**, **Letterboxd**, **Trakt JSON**, **Simkl**, **MyAnimeList XML**, and **TrackTV JSON** backups.
  - One-click JSON export + Admin online SQLite snapshot (`sqlite3.backup()`).
  - Nightly streaming IMDb `title.ratings.tsv.gz` bulk sync & daily `/tv/changes` refresh for active returning series.
  - Local-timezone Release Calendar, **Next Airing Countdown**, RFC 5545 `.ics` subscription feed, and **ntfy / Telegram / Discord / Home Assistant** webhooks.
  - **Stats & Yearly Wrapped** with 52-week watch activity heatmap.
- **Local Hybrid Recommendation Engine:**
  - Pure-Python sparse TF-IDF & cosine similarity with positive/negative signal weighting (`Dropped` & `<=2.0★` penalties), explainable match reasons, **Tonight's Pick** filters, **Watch-Together Blend**, and **Quick-Compare**.
- **Ecosystem & App-Grade No-Zoom PWA:**
  - **Jellyfin, Plex, and Emby** scrobble webhooks with **"In My Media Server"** inventory badges, Franchise Watch-Order timelines, fixed mobile bottom navigation, and no-zoom PWA behavior (`user-scalable=no`, `touch-action: manipulation`, standalone manifest & service worker).

---

## Quick Start

### 1. Configure Environment
```bash
cp .env.example .env
```
Add your TMDB v3 API key or v4 Read Access Token to `TMDB_API_KEY` inside `.env`.

### 2. Build & Start (Port `4567`)
```bash
docker compose up -d --build
# or if using standalone docker-compose binary:
docker-compose up -d --build
```

Open **`http://localhost:4567`** (or `http://<raspberry-pi-ip>:4567`).

### 3. Default Admin Login
- **Username:** `tracktv`
- **Password:** `tracktv`

> Change the default password after signing in via **Profile & Security**, and create individual member/admin profiles under **Admin Controls**.

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `TMDB_API_KEY` | *(empty)* | TMDB v3 API key or v4 Bearer token |
| `PORT` | `4567` | Host & container port |
| `TMDB_RATE_LIMIT_RPS` | `10` | Max outbound TMDB requests per second |
| `DEFAULT_COUNTRY` | `IN` | Default ISO 3166-1 country for OTT Watch Providers |
| `TZ` | `Asia/Kolkata` | Local timezone for release calendar, `.ics`, and nightly cron jobs |
| `METADATA_TTL_DAYS` | `175` | Max metadata cache TTL (capped at 175 days) |
| `WATCH_PROVIDERS_TTL_DAYS` | `14` | Watch providers TTL (`1–30` days) |
| `IMAGE_CACHE_MAX_MB` | `500` | Max WebP image cache disk cap (LRU eviction) |
| `IMAGE_CACHE_TTL_DAYS` | `175` | Max image cache TTL (capped at 175 days) |
| `SECRET_KEY` | *(auto)* | Session signing key (auto-persisted to `/data/.secret_key` if empty) |

---

## Keyboard Shortcuts

- `/` — Focus global instant search (FTS5 + TMDB)
- `m` — Quick-toggle library/watch status on detail pages
- `Esc` — Close search dropdown or modal overlays
- `?` — Open keyboard shortcut reference

---

## Testing

Run the full backend test suite inside the built container:

```bash
docker run --rm -e PYTHONPATH=/app \
  -v "$(pwd)/backend/tests:/app/tests:ro" \
  -v "$(pwd)/backend/pytest.ini:/app/pytest.ini:ro" \
  tracktv-tracktv:latest python -m pytest -v /app/tests
```

Check container health:

```bash
curl -sf http://127.0.0.1:4567/api/health
```

---

## Rebuild Prompt

See [REBUILD_PROMPT.md](REBUILD_PROMPT.md) for the complete, living architectural specification capable of regenerating the entire project from scratch.

---

## License

[MIT](LICENSE)
