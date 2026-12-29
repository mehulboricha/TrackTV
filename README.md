<div align="center">
  <img src="frontend/public/logo.png" alt="TrackTV Logo" width="84" />
  <h1>TrackTV</h1>
  <p><strong>Self-hosted, privacy-first TV show, movie, miniseries &amp; anime tracker inspired by TV Time.</strong></p>

  <p>
    <a href="https://github.com/mehulboricha/TrackTV/actions/workflows/ci.yml"><img src="https://github.com/mehulboricha/TrackTV/actions/workflows/ci.yml/badge.svg" alt="TrackTV CI" /></a>
    <a href="https://github.com/mehulboricha/TrackTV/actions/workflows/release.yml"><img src="https://github.com/mehulboricha/TrackTV/actions/workflows/release.yml/badge.svg" alt="TrackTV Release" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-amber.svg" alt="License: MIT" /></a>
    <img src="https://img.shields.io/badge/Platform-ARM64%20%7C%20AMD64-0ea5e9" alt="Platform: ARM64 | AMD64" />
  </p>

  <p>
    <a href="#highlights">Features</a> ·
    <a href="#screenshots">Screenshots</a> ·
    <a href="#quick-start">Quick Start</a> ·
    <a href="#configuration">Configuration</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="#faq">FAQ</a> ·
    <a href="#contributing">Contributing</a>
  </p>
</div>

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

| Stats & Yearly Wrapped | Release Calendar |
| --- | --- |
| ![Stats](docs/screenshots/stats.png) | ![Calendar](docs/screenshots/calendar.png) |

| Custom Lists | |
| --- | --- |
| ![Lists](docs/screenshots/lists.png) | |

<details>
<summary>Mobile PWA Views (Discover, Up Next &amp; Detail)</summary>

<p align="center">
  <img src="docs/screenshots/mobile-discover.png" alt="TrackTV Mobile Discover" width="220" />
  &nbsp;&nbsp;
  <img src="docs/screenshots/mobile-up-next.png" alt="TrackTV Mobile Up Next" width="220" />
  &nbsp;&nbsp;
  <img src="docs/screenshots/mobile-detail.png" alt="TrackTV Mobile Detail" width="220" />
</p>

</details>

---

## Why TrackTV?

Most media trackers either lock your watch history in a third-party cloud, hammer external APIs on every page load, or require heavy multi-container stacks that struggle on low-power hardware. **TrackTV** runs inside a **single lean ARM64/AMD64 container** built for Raspberry Pi 4 and Apple Silicon—keeping your watch history permanently in SQLite, caching TMDB metadata and WebP artwork locally for up to 175 days, and giving your household a fast, offline-capable PWA with built-in LAN HTTPS.

---

## Highlights

- **Single-Container ARM64 Architecture:** Multi-stage Docker build compiles the React 19 + Vite + Tailwind CSS v4 frontend and serves both `/api/*` and pre-compressed `.gz` SPA/PWA assets from a single non-root Python 3.12 + FastAPI + Uvicorn process (`SQLite` in `WAL` mode, `/tmp` on `tmpfs`).
- **Zero-Waste 175-Day TMDB Caching & Storage Split:**
  - Permanent user state (`users`, `user_library`, `episode_logs`, `rewatch_cycles`, `custom_lists`, `hidden_titles`, `notification_channels`, `media_server_tokens`, `import_jobs`) lives in `/data/config/tracktv.db`.
  - Disposable re-fetchable caches (`media_cache`, `season_cache`, `watch_providers_cache`, `person_cache`, `image_meta`, `imdb_ratings`, `sync_state`, `media_fts`) live in `/data/cache/cache.db` alongside the **4 GB (`4096 MB`)** LRU WebP image cache and toggleable rolling SQLite backups.
  - Single-call enrichment (`append_to_response=credits,keywords,external_ids,recommendations,watch/providers,videos`), conditional `ETag` `304` Stale-While-Revalidate, singleflight coalescing, token-bucket rate limiting (`10 req/s` default), `429` `Retry-After` backoff, and SQLite FTS5 local search.
- **TV Time-Inspired Tracking UX:**
  - Smart **Up Next** queue (aired-only episodes + upcoming countdowns + *Caught Up · Waiting for New Season* drawer), bulk **Mark Season** and **Mark Up To Here** (with optional undated historical logging), toggleable **Spoiler Shield**, **Rewatch Engine**, half-star (`0.5–5.0`) ratings, 6 mood reactions, cast-suggested MVP journal, Custom Lists, and **Spin the Wheel** watchlist picker.
- **Multi-User Household Profiles & Security:**
  - First-Run Setup Wizard (or headless `ADMIN_INITIAL_PASSWORD`), scrypt-hashed passwords/PINs, login brute-force rate limiter, `token_version` session revocation, HMAC-SHA256 `HttpOnly` cookies, Admin User Management, and **one-click Admin Impersonation**.
- **Built-In LAN HTTPS (Port `4568`) & Offline-Capable PWA:**
  - Generates an ECDSA P-256 Local Root CA + Apple-compliant 395-day leaf cert with `.crt` and `.mobileconfig` downloads for all household users, unlocking standalone PWA installation, App Badging, Memory + IndexedDB SWR caching, and an offline check-in mutation queue.
- **Local Hybrid Recommendation Engine:**
  - Pure-Python sparse TF-IDF & cosine similarity with MMR diversity re-ranking, adaptive session-scoped Refresh steering, **Tonight's Pick** filters, **Watch-Together Blend**, and **Quick-Compare**.
- **Importers, Calendar, Webhooks & Media Servers:**
  - Resumable 5 req/s importer (**TV Time GDPR**, **IMDb CSV**, **Letterboxd**, **Trakt**, **Simkl**, **MyAnimeList XML**, **TrackTV JSON**), nightly IMDb `title.ratings.tsv.gz` bulk sync, local-TZ Release Calendar + `.ics` feed, **ntfy / Telegram / Discord / Home Assistant** webhooks, **Jellyfin / Plex / Emby** scrobbling & pull sync, and optional **Jellyseerr / Overseerr / Sonarr / Radarr** requests.

---

## Quick Start

### 1. Clone & Configure
```bash
git clone https://github.com/mehulboricha/TrackTV.git
cd TrackTV
cp .env.example .env
```
Add your TMDB v3 API key or v4 Read Access Token to `TMDB_API_KEY` inside `.env`.

### 2A. Pull Prebuilt Multi-Arch Image from GHCR (Recommended for Raspberry Pi 4)
```bash
docker compose -f docker-compose.ghcr.yml pull
docker compose -f docker-compose.ghcr.yml up -d
```

### 2B. Or Build From Source
```bash
docker compose up -d --build
# or if using standalone docker-compose:
docker-compose up -d --build
```

Open **`http://localhost:4567`** (or `http://<raspberry-pi-ip>:4567`) to complete the **First-Run Setup Wizard**.

### 3. Enable Built-In LAN HTTPS (`4568`) & PWA Install
1. Sign in as Admin and open **Admin Controls → HTTPS & Local CA Certificates**.
2. Enter your LAN IP, `.local` hostname, or Tailscale domain and click **Generate HTTPS Certificate**.
3. Download `tracktv-ca.crt` (macOS/Windows/Android) or `tracktv-ca.mobileconfig` (iOS/iPadOS) from Admin Controls, **Profile & Security**, or the Login screen.
4. Open **`https://<your-host>:4568`** and add TrackTV to your Home Screen / Dock.

---

## Configuration

| Variable | Default | Required | Description |
| --- | --- | --- | --- |
| `TMDB_API_KEY` | *(empty)* | Recommended | TMDB v3 API key or v4 Bearer token for live metadata & artwork |
| `TMDB_RATE_LIMIT_RPS` | `10` | No | Max outbound TMDB requests per second |
| `DEFAULT_COUNTRY` | `IN` | No | Default ISO 3166-1 country for OTT Watch Providers |
| `TZ` | `Asia/Kolkata` | No | Local timezone for release calendar, `.ics`, and nightly jobs |
| `METADATA_TTL_DAYS` | `175` | No | Max metadata cache TTL (capped at 175 days) |
| `WATCH_PROVIDERS_TTL_DAYS` | `14` | No | Watch providers cache TTL (`1–30` days) |
| `IMAGE_CACHE_MAX_MB` | `4096` | No | Max WebP image cache cap in MB (LRU + 75% free-disk ceiling) |
| `IMAGE_CACHE_TTL_DAYS` | `175` | No | Max WebP image cache TTL (capped at 175 days) |
| `DATA_DIR` | `/data` | No | Root data directory inside container |
| `CONFIG_DIR` | `/data/config` | No | Permanent `tracktv.db`, `.secret_key`, `certs/`, and `imports/` |
| `CACHE_DIR` | `/data/cache` | No | Disposable `cache.db`, `image_cache/`, and `backups/` |
| `PORT` | `4567` | No | Host & container HTTP port |
| `HTTPS_PORT` | `4568` | No | Built-in LAN HTTPS port |
| `PUID` / `PGID` | `1000` | No | Non-root container UID/GID |
| `BACKUP_RETENTION_COUNT` | `14` | No | Rolling nightly gzipped SQLite snapshots kept in `/data/cache/backups/` |
| `LOG_LEVEL` | `INFO` | No | Uvicorn / application log level |
| `ADMIN_INITIAL_PASSWORD` | *(empty)* | No | Optional headless initial admin password (skips Setup Wizard) |
| `SECRET_KEY` | *(auto)* | No | HMAC cookie signing key (auto-persisted to `/data/config/.secret_key`) |

---

## Architecture

```mermaid
flowchart LR
  Client["Web / Installed PWA<br/>(Memory LRU + IndexedDB SWR + Offline Queue)"]
  Server["Single Python Process (server.py)<br/>HTTP :4567 & HTTPS :4568"]
  ConfigDB[("/data/config/tracktv.db<br/>Users, Library, Logs, Lists, Certs")]
  CacheDB[("/data/cache/cache.db + image_cache/<br/>175d TMDB Cache, FTS5, IMDb, WebP, Backups")]
  TMDB["TMDB API + IMDb Datasets<br/>(TokenBucket, Singleflight, ETag 304)"]

  Client <-->|"REST + ETag 304 + GZip"| Server
  Server <--> ConfigDB
  Server <--> CacheDB
  Server -.->|"Only on Cache Miss / >175d / Nightly Sync"| TMDB
```

- **Keyboard Shortcuts:** `/` focuses instant search, `m` toggles library status on detail pages, `Esc` closes overlays, `?` opens the shortcut reference.
- **Project Blueprint:** See [AGENTS.md](AGENTS.md) for the complete architectural specification and regeneration blueprint.

---

## FAQ

<details>
<summary>How do I update TrackTV without losing data?</summary>

Your permanent data lives in `./data/config:/data/config`. Pull or rebuild and restart:
```bash
docker compose -f docker-compose.ghcr.yml pull && docker compose -f docker-compose.ghcr.yml up -d
```
Alembic migrations run automatically on container startup.

</details>

<details>
<summary>Which folder should I back up?</summary>

Back up **`./data/config`** (`tracktv.db`, `.secret_key`, `certs/`). Everything inside **`./data/cache`** (`cache.db`, `image_cache/`, `backups/`) is disposable and automatically recreated on demand. You can also toggle nightly gzipped SQLite snapshots or trigger one-click backups/restores from **Admin Controls**.

</details>

<details>
<summary>What happens if my Internet goes down while my LAN is up?</summary>

TrackTV detects WAN loss immediately and enters **Local-Only Mode**: your Library, Up Next, Check-Ins, Stats, Calendar, Lists, and local Jellyfin/Plex/Emby scrobbling continue working cleanly, and background TMDB/IMDb syncs pause until connectivity returns.

</details>

<details>
<summary>How do I run tests locally?</summary>

```bash
ruff check --config backend/ruff.toml backend/app
cd backend && DATA_DIR=/tmp/tracktv-test python -m pytest -v tests
cd ../frontend && npx tsc --noEmit && npm run build
```

</details>

---

## Contributing

Contributions are welcome! Check [CONTRIBUTING.md](CONTRIBUTING.md) for the codebase map, dev setup, and PR guidelines, and [SECURITY.md](SECURITY.md) for responsible vulnerability reporting.

## Attribution & License

- **TMDB:** This product uses the TMDB API but is not endorsed or certified by TMDB. Artwork and metadata are provided by [The Movie Database (TMDB)](https://www.themoviedb.org/).
- **IMDb:** Ratings dataset courtesy of [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/).
- **License:** [MIT](LICENSE) — see [SECURITY.md](SECURITY.md) and [CONTRIBUTING.md](CONTRIBUTING.md).
