import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from cryptography import x509
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, utcnow
import app.db.session as session_mod
import app.main as main_mod
from app.services.auth import login_rate_limiter


def _setup_v2_app(tmp_path: Path, initial_pw: str = ""):
    cfg_dir = tmp_path / "config"
    cache_dir = tmp_path / "cache"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(f"sqlite+aiosqlite:///{cfg_dir}/tracktv.db", future=True)
    cache_engine = create_async_engine(f"sqlite+aiosqlite:///{cache_dir}/cache.db", future=True)

    @event.listens_for(engine.sync_engine, "connect")
    def _pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    @event.listens_for(cache_engine.sync_engine, "connect")
    def _cache_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.close()

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await session_mod.init_cache_schema(cache_engine)

    asyncio.run(_init())
    test_session = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    test_cache_session = async_sessionmaker(bind=cache_engine, class_=AsyncSession, expire_on_commit=False)
    session_mod.AsyncSessionLocal = test_session
    session_mod.CacheSessionLocal = test_cache_session
    session_mod.cache_engine = cache_engine
    main_mod.AsyncSessionLocal = test_session
    main_mod.CacheSessionLocal = test_cache_session
    main_mod.cache_engine = cache_engine

    async def override_get_db():
        async with test_session() as s:
            yield s

    async def override_get_cache_db():
        async with test_cache_session() as s:
            yield s

    async def _seed_cache():
        async with test_cache_session() as db:
            now = utcnow()
            exp = now + timedelta(days=100)
            for tid, title, genres in (
                (101, "Dark Thriller", [{"name": "Thriller"}, {"name": "Crime"}]),
                (102, "Light Comedy", [{"name": "Comedy"}, {"name": "Family"}]),
            ):
                db.add(
                    MediaCache(
                        tmdb_id=tid,
                        media_type="movie",
                        payload_json=json.dumps(
                            {
                                "id": tid,
                                "title": title,
                                "release_date": "2022-01-01",
                                "runtime": 95,
                                "genres": genres,
                                "vote_average": 7.8,
                                "credits": {"cast": [], "crew": []},
                            }
                        ),
                        status="Released",
                        cached_at=now,
                        expires_at=exp,
                    )
                )
            await db.commit()

    asyncio.run(_seed_cache())
    settings = Settings(
        config_dir=cfg_dir,
        cache_dir=cache_dir,
        tmdb_api_key="",
        default_country="IN",
        admin_initial_password=initial_pw,
    )
    app = main_mod.create_app(custom_settings=settings)
    app.dependency_overrides[session_mod.get_db] = override_get_db
    app.dependency_overrides[session_mod.get_cache_db] = override_get_cache_db
    return app, engine, cache_engine, settings


def test_v2_setup_token_version_certs_backups_and_connectivity(tmp_path: Path):
    login_rate_limiter._failures.clear()
    login_rate_limiter._lockouts.clear()
    app, engine, cache_engine, settings = _setup_v2_app(tmp_path, initial_pw="")
    try:
        with TestClient(app) as client:
            # 1) Fresh DB requires First-Run Setup Wizard
            assert client.get("/api/auth/setup-status").json()["needs_setup"] is True
            setup = client.post(
                "/api/auth/setup",
                json={
                    "username": "owner",
                    "display_name": "Owner",
                    "password": "secret-password",
                    "preferred_country": "IN",
                },
            )
            assert setup.status_code == 201
            old_token = setup.json()["access_token"]
            assert client.get("/api/auth/setup-status").json()["needs_setup"] is False

            # 2) Password change bumps token_version -> old Bearer token is immediately revoked
            upd = client.patch(
                "/api/auth/me",
                json={"current_password": "secret-password", "new_password": "new-secret-password"},
            )
            assert upd.status_code == 200
            client.post("/api/auth/logout")
            assert (
                client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code
                == 401
            )

            # Re-login with new password
            assert (
                client.post(
                    "/api/auth/login",
                    json={"username": "owner", "password": "new-secret-password"},
                ).status_code
                == 200
            )

            # 3) Root CA + 395-day Apple-compliant Leaf Cert + .mobileconfig
            cert_res = client.post(
                "/api/certs/generate",
                json={"hosts": ["https://192.168.1.50:4568", "tracktv.local"]},
            )
            assert cert_res.status_code == 200
            cdata = cert_res.json()
            assert cdata["ca_exists"] is True
            assert cdata["server_exists"] is True
            assert "192.168.1.50" in cdata["sans"]
            assert "tracktv.local" in cdata["sans"]
            assert "localhost" in cdata["sans"]

            leaf = x509.load_pem_x509_certificate((settings.certs_dir / "server.crt").read_bytes())
            validity_days = (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days
            assert 390 <= validity_days <= 398

            assert client.get("/api/certs/ca.crt").status_code == 200
            mc = client.get("/api/certs/tracktv-ca.mobileconfig")
            assert mc.status_code == 200 and b"com.apple.security.root" in mc.content

            # 4) Rolling SQLite backup (under cache/backups), toggle ON/OFF, and delete
            assert settings.backups_dir == settings.resolved_cache_dir / "backups"
            assert client.get("/api/admin/settings").json()["backups_enabled"] is True
            assert client.patch("/api/admin/settings", json={"backups_enabled": False}).json()["backups_enabled"] is False
            assert client.patch("/api/admin/settings", json={"backups_enabled": True}).json()["backups_enabled"] is True

            bk = client.post("/api/admin/backups/run")
            assert bk.status_code == 201
            bk_name = bk.json()["filename"]
            assert (settings.backups_dir / bk_name).exists()
            assert len(client.get("/api/admin/backups").json()) >= 1
            assert client.delete(f"/api/admin/backups/{bk_name}").status_code == 204
            assert not (settings.backups_dir / bk_name).exists()

            # 5) Track D steering + Connectivity endpoint
            recs = client.get(
                "/api/recommendations",
                params={"exclude_ids": "movie:101", "seed": 1, "steer": "lighter"},
            )
            assert recs.status_code == 200
            assert recs.json()["pivot_reason"] is not None
            assert client.get("/api/connectivity").status_code == 200

            # 6) user_cache ETag / 304 Not Modified & write invalidation (Issue #22)
            un1 = client.get("/api/tracking/up-next")
            assert un1.status_code == 200
            etag_un1 = un1.headers.get("etag")
            assert etag_un1
            un_304 = client.get("/api/tracking/up-next", headers={"If-None-Match": etag_un1})
            assert un_304.status_code == 304

            st1 = client.get("/api/stats/overview")
            assert st1.status_code == 200
            etag_st1 = st1.headers.get("etag")
            assert etag_st1
            st_304 = client.get("/api/stats/overview", headers={"If-None-Match": etag_st1})
            assert st_304.status_code == 304

            # Mutate library -> invalidates user_cache & rotates ETag
            lib_res = client.post(
                "/api/library",
                json={"tmdb_id": 101, "media_type": "movie", "title": "Test Movie", "status": "Completed"},
            )
            assert lib_res.status_code == 200
            st2 = client.get("/api/stats/overview", headers={"If-None-Match": etag_st1})
            assert st2.status_code == 200
            assert st2.headers.get("etag") != etag_st1

            # Security headers + URL secret redaction + Import Preview & TV Time Export
            assert st2.headers.get("x-content-type-options") == "nosniff"
            assert st2.headers.get("x-frame-options") == "DENY"
            from app.services.tmdb_client import redact_url_for_log

            assert "[REDACTED]" in redact_url_for_log("https://api.themoviedb.org/3/movie/550?api_key=secret123&language=en")
            csv_bytes = b"tvdb_id,series_name,season_number,episode_number,updated_at,status\n81189,Breaking Bad,1,1,2026-03-01 12:00:00,watching\n"
            prev = client.post(
                "/api/imports/preview",
                data={"source_format": "tvtime_gdpr"},
                files={"file": ("tracking.csv", csv_bytes, "text/csv")},
            )
            assert prev.status_code == 200
            assert prev.json()["total_items"] == 1
            exp_csv = client.get("/api/imports/export/tvtime.csv")
            assert exp_csv.status_code == 200
            assert "tvdb_id,series_name" in exp_csv.text

            # v2.1: Smart List + *arr JSON feed
            sl = client.post(
                "/api/lists",
                json={
                    "name": "Top Movies",
                    "rule": {"media_type": "movie", "min_rating": 1.0, "sort_by": "rating"},
                },
            )
            assert sl.status_code == 201
            sl_id = sl.json()["id"]
            assert sl.json()["rule"]["media_type"] == "movie"
            sl_detail = client.get(f"/api/lists/{sl_id}")
            assert sl_detail.status_code == 200
            arr_feed = client.get(f"/api/lists/{sl_id}/arr-feed")
            assert arr_feed.status_code == 200
            assert isinstance(arr_feed.json(), list)

            # v2.1: Generic Scrobble Webhook
            tok = client.post("/api/integrations/tokens", json={"server_type": "generic", "name": "Kodi"})
            assert tok.status_code in (200, 201)
            raw_token = tok.json()["webhook_token"]
            scrob = client.post(
                f"/api/scrobble/generic/{raw_token}",
                json={"action": "stop", "progress": 95, "media_type": "movie", "title": "Test Movie", "tmdb_id": 101},
            )
            assert scrob.status_code == 200
            assert scrob.json()["status"] == "matched"

            # v2.1: Starter Deck & Streaming Arrivals
            deck = client.get("/api/recommendations/starter-deck")
            assert deck.status_code == 200
            assert isinstance(deck.json(), list)
            arrivals = client.get("/api/library/streaming-arrivals")
            assert arrivals.status_code == 200
            assert isinstance(arrivals.json(), list)

            # Unified cache & retention settings via Admin UI + manual Cache GC
            cfg_upd = client.patch(
                "/api/admin/settings",
                json={"cache_max_mb": 2048, "metadata_ttl_days": 120, "watch_providers_ttl_days": 7, "backup_retention_count": 7},
            )
            assert cfg_upd.status_code == 200
            assert cfg_upd.json()["cache_max_mb"] == 2048
            assert cfg_upd.json()["metadata_ttl_days"] == 120
            gc_res = client.post("/api/admin/cache-gc")
            assert gc_res.status_code == 200
            assert gc_res.json()["image_cache"]["max_mb"] == 2048

            # HTTPS-Only Mode: redirects HTTP -> HTTPS (307), keeps /api/health & CA cert downloads accessible
            ho_on = client.patch("/api/admin/settings", json={"https_only": True})
            assert ho_on.status_code == 200
            assert ho_on.json()["https_only"] is True
            assert client.get("/api/health").status_code == 200
            assert client.get("/api/certs/ca.crt").status_code == 200
            redir = client.get("/api/auth/me", follow_redirects=False)
            assert redir.status_code == 307
            assert redir.headers["location"].startswith("https://")
            ho_off = client.patch("/api/admin/settings", json={"https_only": False}, headers={"X-Forwarded-Proto": "https"})
            assert ho_off.status_code == 200
            assert ho_off.json()["https_only"] is False

            # Admin UI TMDB API key management (masked hint, never returns raw key)
            tk_set = client.patch("/api/admin/settings", json={"tmdb_api_key": "demo_tmdb_key_9876"})
            assert tk_set.status_code == 200
            assert tk_set.json()["tmdb_configured"] is True
            assert tk_set.json()["tmdb_key_source"] == "ui"
            assert tk_set.json()["tmdb_key_hint"] == "••••9876"
            assert "demo_tmdb_key_9876" not in tk_set.text
            tk_clr = client.patch("/api/admin/settings", json={"tmdb_api_key": ""})
            assert tk_clr.status_code == 200
            assert tk_clr.json()["tmdb_key_source"] in ("env", "none")

            # Admin cache-clear endpoint
            cc = client.post("/api/admin/cache-clear", json={"scope": "images"})
            assert cc.status_code == 200
            assert cc.json()["scope"] == "images"
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
