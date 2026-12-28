# TrackTV

[![TrackTV CI](https://github.com/mehulboricha/TrackTV/actions/workflows/ci.yml/badge.svg)](https://github.com/mehulboricha/TrackTV/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)
![Platform](https://img.shields.io/badge/Platform-ARM64%20%7C%20AMD64-0ea5e9)

**TrackTV** is a self-hosted, privacy-first TV show, movie, miniseries, and anime tracker inspired by TV Time—engineered for low-memory **Raspberry Pi 4 (`linux/arm64`)** and **Apple Silicon macOS (`arm64`)** deployments with zero-waste TMDB caching, built-in LAN HTTPS (`4568`), offline-capable PWA, multi-user household profiles, and an adaptive local TF-IDF recommendation engine.

---

## Screenshots

### Discover & Quick Up Next
![TrackTV Discover](docs/screenshots/discover.png)

| Up Next Queue | Screening Room (Detail) |
| --- | --- |
| ![Up Next](docs/screenshots/up-next.png) | ![Detail](docs/screenshots/detail.png) |

| Local AI Picks ("For You") | Personal Library |
| --- | --- |
| ![Picks](docs/screenshots/picks.png) | ![Library](docs/screenshots/library.png) |

| Stats & Yearly Wrapped | Custom Lists |
| --- | --- |
| ![Stats](docs/screenshots/stats.png) | ![Lists](docs/screenshots/lists.png) |

<details>
<summary>Mobile PWA View</summary>

<p align="center">
  <img src="docs/screenshots/mobile-discover.png" alt="TrackTV Mobile Discover" width="340" />
</p>

</details>

---

## Highlights

- **Single-Container ARM64 Architecture:** Multi-stage Docker build compiles the React + Vite + Tailwind frontend and serves both `/api/*` and static SPA/PWA assets from a single Python 3.12 + FastAPI + Uvicorn worker (`SQLite` in `WAL` mode, `/tmp` on `tmpfs` to reduce SD card wear).
- **Strict 175-Day TMDB Caching & Rate-Limiting:**
  - Permanent user tables (`users`, `user_library`, `episode_logs`, `rewatch_cycles`, `custom_lists`, `notification_channels`, `media_server_tokens`, `import_jobs`, etc.) live in `/data/config/tracktv.db` and are strictly decoupled from re-fetchable cache tables (`media_cache`, `season_cache`, `watch_providers_cache`, `person_cache`, `image_meta`, `imdb_ratings`, `sync_state`, `media_fts`), which live in `/data/cache/cache.db`.
  - Two separate Docker volume mounts keep critical data ready for scheduled backups (`./data/config:/data/config`) while disposable caches (`./data/cache:/data/cache`) can be cleared at any time without data loss.
  - Single-call enrichment (`append_to_response=credits,keywords,external_ids,recommendations,watch/providers`), conditional `ETag` `304` Stale-While-Revalidate, singleflight request coalescing, token-bucket rate limiter (`10 req/s` default), `429` `Retry-After` backoff + circuit breaker, SQLite FTS5 instant local search, and a **4 GB (`4096 MB`)** LRU WebP image proxy with adaptive cinema backdrop accent sampling.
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

### 1. Clone & Configure Environment
```bash
git clone https://github.com/mehulboricha/TrackTV.git
cd TrackTV
cp .env.example .env
```
Add your TMDB v3 API key or v4 Read Access Token to `TMDB_API_KEY` inside `.env`.

### 2A. Pull Prebuilt Multi-Arch Image from GHCR (Recommended for Raspberry Pi 4)
Prebuilt `linux/arm64` and `linux/amd64` images are published to `ghcr.io/mehulboricha/tracktv` (`:latest`, `:2.0.0`, and rolling `:edge` from `main`):

```bash
docker compose -f docker-compose.ghcr.yml pull
docker compose -f docker-compose.ghcr.yml up -d
```

### 2B. Or Build From Source (Port `4567` HTTP / `4568` HTTPS)
```bash
docker compose up -d --build
# or if using standalone docker-compose binary:
docker-compose up -d --build
```

Open **`http://localhost:4567`** (or `http://<raspberry-pi-ip>:4567`).

### 3. First-Run Setup Wizard
On a fresh install, TrackTV launches a **First-Run Setup Wizard** to create your private administrator profile (or set `ADMIN_INITIAL_PASSWORD` in `.env` for headless deployments).

### 4. Built-In LAN HTTPS (Port `4568`) & Installable PWA
1. Sign in as Admin and open **Admin Controls → HTTPS & Local CA Certificates**.
2. Enter your LAN IP / `.local` hostname / Tailscale domain and click **Generate HTTPS Certificate**.
3. Download `tracktv-ca.crt` (Mac/Windows/Android) or `tracktv-ca.mobileconfig` (iPhone/iPad) directly from the **Admin Controls → HTTPS & Local CA Certificates** card (or from **Profile & Security → Install & Trust HTTPS Certificate** / the login screen).
4. Access TrackTV at **`https://<your-host>:4568`** to unlock full PWA installation, App Badging, and offline check-in queueing!

### 5. LAN-Only Resilience
When your Internet (WAN) goes down while your LAN stays up, TrackTV automatically switches to **Local-Only Mode**—keeping your Library, Up Next, Check-Ins, Stats, Calendar, Lists, and local Jellyfin/Plex/Emby scrobbling 100% functional, while pausing background syncs cleanly until Internet returns.

---

## Storage & Backups

TrackTV separates permanent user state from re-fetchable caches across two volume mounts:

- `./data/config:/data/config` — **Back this up!** Contains `tracktv.db` (users, libraries, episode logs, rewatches, custom lists, webhook tokens, import jobs), `.secret_key`, and `imports/`.
- `./data/cache:/data/cache` — **Safe to exclude from backups or wipe anytime.** Contains `cache.db` (TMDB metadata cache, FTS5 search index, IMDb bulk ratings, sync state), `image_cache/` (4 GB WebP cache), and `backups/` (toggleable rolling SQLite snapshots). Deleted cache files are automatically recreated/re-fetched on demand.

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `TMDB_API_KEY` | *(empty)* | TMDB v3 API key or v4 Bearer token |
| `PORT` | `4567` | Host & container HTTP port |
| `HTTPS_PORT` | `4568` | Built-in LAN HTTPS port |
| `ADMIN_INITIAL_PASSWORD` | *(empty)* | Optional headless initial admin password (skips Setup Wizard) |
| `BACKUP_RETENTION_COUNT` | `14` | Number of nightly gzipped SQLite snapshots kept in `/data/cache/backups/` (toggleable in Admin) |
| `PUID` / `PGID` | `1000` | Non-root container UID/GID |
| `TMDB_RATE_LIMIT_RPS` | `10` | Max outbound TMDB requests per second |
| `DEFAULT_COUNTRY` | `IN` | Default ISO 3166-1 country for OTT Watch Providers |
| `TZ` | `Asia/Kolkata` | Local timezone for release calendar, `.ics`, and nightly cron jobs |
| `METADATA_TTL_DAYS` | `175` | Max metadata cache TTL (capped at 175 days) |
| `WATCH_PROVIDERS_TTL_DAYS` | `14` | Watch providers TTL (`1–30` days) |
| `IMAGE_CACHE_MAX_MB` | `4096` | Max WebP image cache disk cap in MB (4 GB default, LRU eviction) |
| `IMAGE_CACHE_TTL_DAYS` | `175` | Max image cache TTL (capped at 175 days) |
| `CONFIG_DIR` | `/data/config` | Critical database, `.secret_key`, and imports directory |
| `CACHE_DIR` | `/data/cache` | Re-fetchable SQLite cache DB and WebP image cache directory |
| `SECRET_KEY` | *(auto)* | Session signing key (auto-persisted to `/data/config/.secret_key` if empty) |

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

## Project Blueprint & Agent Guide

See [AGENTS.md](AGENTS.md) for the complete, living architectural specification and rebuild guide capable of regenerating the entire project from scratch.

---

## Attribution & License

- **TMDB:** This product uses the TMDB API but is not endorsed or certified by TMDB. Artwork and metadata are provided by [The Movie Database (TMDB)](https://www.themoviedb.org/).
- **IMDb:** Ratings dataset courtesy of [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/).
- **License:** [MIT](LICENSE) — see [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md), and [CHANGELOG.md](CHANGELOG.md).
