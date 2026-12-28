# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-26
### Added
- **Built-In Dual-Port HTTPS (Port `4568`) & Local CA Manager:** Single-process HTTP (`4567`) + HTTPS (`4568`) serving, ECDSA P-256 Root CA + Apple-compliant 395-day leaf certs, auto-renewal, Admin cert UI with direct `.crt` / `.mobileconfig` download buttons, and all-user OS trust guides.
- **Production Hardening:** First-Run Admin Setup Wizard (or `ADMIN_INITIAL_PASSWORD`), `token_version` session revocation, login/PIN brute-force rate limiter, HTTPS-aware `Secure` cookies, non-root `1000:1000` container, `wal_checkpoint(TRUNCATE)` on shutdown, and toggleable nightly gzipped rolling SQLite backups (`/data/cache/backups/`) + one-click restore & delete.
- **Image Cache & GC:** Replaced `st_atime` with DB-backed `last_accessed_at` (24h throttled), 75% free-disk safety ceiling, bounded Pillow concurrency (`Semaphore(2)`), and scheduled cache GC.
- **UX & Ecosystem Upgrades:** Nullable/editable `watched_at` for historical watches, *"Caught Up · Waiting for New Season"* drawer, zero-API trailers modal, per-show Season 0 Specials toggle, spoiler-safe *"Also in Household"* social strip, shared household lists, active Jellyfin/Plex/Emby pull sync, optional Jellyseerr/Overseerr/`*arr` Request buttons, and optional AI Deep-Cut Curator.
- **Recommendation Math & Track D Steering:** Media-type aware vectors, recency decay, binge-velocity boost, `-0.25x` hidden-title penalty, MMR diversity re-ranking, adaptive session repulsion on Refresh, pivot reason badge, 1-tap steering nudges, and batch backtrack.
- **LAN-Only / Offline PWA Mode:** Fail-fast WAN detection, calm connectivity banner, IndexedDB SWR cache + offline mutation queue, pre-compressed `.gz` Vite assets, `React.lazy` route splitting, App Badging API, and SW update toast.
- **Domain Refactor & GitHub Polish:** Split `phase3/4/5` routers/schemas into domain modules (`importers`, `calendar`, `stats`, `recommendations`, `scrobble`), added `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, prebuilt `docker-compose.ghcr.yml`, and multi-arch `ghcr.io/mehulboricha/tracktv` publishing (`release.yml` for `v*.*.*` tags, `main` → `:edge`, `workflow_dispatch`, and automatic single-latest GHCR cleanup preserving active `arm64`/`amd64` child manifests).

## [1.0.0] - 2026-12-20
### Added
- Initial TrackTV release: TMDB proxy & 175-day SQLite/WebP caching, multi-user auth & impersonation, TV Time tracking & Up Next, importers, calendar/webhooks, Stats & Yearly Wrapped, TF-IDF Picks, and Jellyfin/Plex/Emby scrobbling.
