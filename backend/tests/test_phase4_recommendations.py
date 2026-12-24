import asyncio
from datetime import timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, utcnow
import app.db.session as session_mod
import app.main as main_mod


def _setup_phase4_app(tmp_path: Path):
    cfg_dir = tmp_path / "config"
    cache_dir = tmp_path / "cache"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = cfg_dir / "tracktv.db"
    cache_db_path = cache_dir / "cache.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    cache_engine = create_async_engine(f"sqlite+aiosqlite:///{cache_db_path}", future=True)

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

    async def _seed():
        async with test_cache_session() as db:
            now = utcnow()
            exp = now + timedelta(days=100)
            titles = [
                # Seed positive show: Dark (Sci-Fi Mystery Time Travel)
                (
                    70523,
                    "tv",
                    {
                        "id": 70523,
                        "name": "Dark",
                        "first_air_date": "2017-12-01",
                        "origin_country": ["DE"],
                        "original_language": "de",
                        "episode_run_time": [52],
                        "genres": [{"name": "Sci-Fi & Fantasy"}, {"name": "Mystery"}],
                        "keywords": {"results": [{"name": "time travel"}, {"name": "paradox"}]},
                        "credits": {
                            "cast": [{"id": 1001, "name": "Louis Hofmann"}],
                            "crew": [{"id": 2001, "name": "Baran bo Odar", "job": "Creator"}],
                        },
                        "vote_average": 8.4,
                    },
                ),
                # Seed negative show: Slasher Gore (Horror)
                (
                    90001,
                    "movie",
                    {
                        "id": 90001,
                        "title": "Slasher Nightmare",
                        "release_date": "2021-10-31",
                        "origin_country": ["US"],
                        "original_language": "en",
                        "runtime": 105,
                        "genres": [{"name": "Horror"}],
                        "keywords": {"results": [{"name": "slasher"}, {"name": "gore"}]},
                        "credits": {"cast": [{"id": 9099, "name": "Scream Actor"}], "crew": []},
                        "vote_average": 5.2,
                    },
                ),
                # Candidate 1 (Strong positive match): 1899 (same creator + Mystery + Sci-Fi)
                (
                    90669,
                    "tv",
                    {
                        "id": 90669,
                        "name": "1899",
                        "first_air_date": "2022-11-17",
                        "origin_country": ["DE"],
                        "original_language": "de",
                        "episode_run_time": [50],
                        "genres": [{"name": "Sci-Fi & Fantasy"}, {"name": "Mystery"}],
                        "keywords": {"results": [{"name": "time travel"}, {"name": "ship"}]},
                        "credits": {
                            "cast": [{"id": 1001, "name": "Louis Hofmann"}],
                            "crew": [{"id": 2001, "name": "Baran bo Odar", "job": "Creator"}],
                        },
                        "vote_average": 7.6,
                    },
                ),
                # Candidate 2 (Short Cozy Movie): Paddington
                (
                    116149,
                    "movie",
                    {
                        "id": 116149,
                        "title": "Paddington",
                        "release_date": "2014-11-24",
                        "origin_country": ["GB"],
                        "original_language": "en",
                        "runtime": 95,
                        "genres": [{"name": "Comedy"}, {"name": "Family"}],
                        "keywords": {"results": [{"name": "friendship"}]},
                        "credits": {"cast": [], "crew": []},
                        "vote_average": 7.1,
                    },
                ),
                # Candidate 3 (Horror, should be ranked below 1899 and excluded when excluding Horror)
                (
                    90002,
                    "movie",
                    {
                        "id": 90002,
                        "title": "Slasher Returns",
                        "release_date": "2023-10-31",
                        "origin_country": ["US"],
                        "original_language": "en",
                        "runtime": 150,
                        "genres": [{"name": "Horror"}],
                        "keywords": {"results": [{"name": "slasher"}, {"name": "gore"}]},
                        "credits": {"cast": [{"id": 9099, "name": "Scream Actor"}], "crew": []},
                        "vote_average": 5.5,
                    },
                ),
            ]
            for tid, mtype, payload in titles:
                db.add(
                    MediaCache(
                        tmdb_id=tid,
                        media_type=mtype,
                        payload_json=json.dumps(payload),
                        cached_at=now,
                        expires_at=exp,
                    )
                )
            await db.commit()

    asyncio.run(_seed())
    settings = Settings(config_dir=cfg_dir, cache_dir=cache_dir, tmdb_api_key="", default_country="IN")
    app = main_mod.create_app(custom_settings=settings)
    app.dependency_overrides[session_mod.get_db] = override_get_db
    app.dependency_overrides[session_mod.get_cache_db] = override_get_cache_db
    return app, engine, cache_engine


def test_recommendations_signals_tonight_filters_and_blend(tmp_path: Path):
    app, engine, cache_engine = _setup_phase4_app(tmp_path)
    try:
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            # Seed positive signal (Dark 5.0★ + Mind-Blown) & negative signal (Slasher Nightmare Dropped 1.0★)
            assert client.post(
                "/api/library",
                json={
                    "tmdb_id": 70523,
                    "media_type": "tv",
                    "title": "Dark",
                    "status": "Watching",
                    "rating": 5.0,
                    "reaction_tag": "Mind-Blown",
                },
            ).status_code == 200
            assert client.post(
                "/api/library",
                json={
                    "tmdb_id": 90001,
                    "media_type": "movie",
                    "title": "Slasher Nightmare",
                    "status": "Dropped",
                    "rating": 1.0,
                },
            ).status_code == 200

            # 1) Hybrid For You -> 1899 must rank #1 with explainable reasons, Slasher Returns at bottom
            recs = client.get("/api/recommendations").json()
            assert recs["taste_summary"]["positive_titles_count"] == 1
            assert recs["taste_summary"]["negative_titles_count"] == 1
            assert recs["results"][0]["tmdb_id"] == 90669
            assert len(recs["results"][0]["match_reasons"]) >= 1
            assert any("Dark" in r or "Mystery" in r or "Baran bo Odar" in r for r in recs["results"][0]["match_reasons"])
            assert recs["results"][-1]["tmdb_id"] == 90002

            # 2) Tonight's Pick filter: mood=Cozy, max_runtime=100 -> returns Paddington
            tonight = client.get(
                "/api/recommendations",
                params={"mode": "tonight", "mood": "Cozy", "max_runtime": 100, "exclude_genres": "Horror"},
            ).json()
            assert len(tonight["results"]) == 1
            assert tonight["results"][0]["tmdb_id"] == 116149

            # 3) Watch-Together Blend with partner user
            partner = client.post(
                "/api/admin/users",
                json={"username": "sam", "display_name": "Sam", "password": "sampass", "role": "member"},
            ).json()
            partner_id = partner["id"]

            # Put Paddington on both users' Plan to Watch watchlists -> boosted to #1 in blend!
            assert client.post(
                "/api/library",
                json={"tmdb_id": 116149, "media_type": "movie", "title": "Paddington", "status": "Plan to Watch"},
            ).status_code == 200
            client.post("/api/auth/logout")
            assert client.post("/api/auth/login", json={"username": "sam", "password": "sampass"}).status_code == 200
            assert client.post(
                "/api/library",
                json={"tmdb_id": 116149, "media_type": "movie", "title": "Paddington", "status": "Plan to Watch"},
            ).status_code == 200

            # Switch back to tracktv and blend with Sam
            client.post("/api/auth/logout")
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200
            blend = client.get("/api/recommendations/blend", params={"partner_user_id": partner_id}).json()
            assert blend["mode"] == "blend"
            assert blend["partner_display_name"] == "Sam"
            assert blend["results"][0]["tmdb_id"] == 116149
            assert blend["results"][0]["in_watchlist"] is True
            assert blend["results"][0]["partner_in_watchlist"] is True
            assert "On BOTH watchlists!" in blend["results"][0]["match_reasons"]

            # 4) Plan to Watch is excluded from For You, Tonight (without from_watchlist), Discover, and Blend when include_watchlist=false
            for_you_ids = {r["tmdb_id"] for r in client.get("/api/recommendations").json()["results"]}
            assert 116149 not in for_you_ids
            tonight_ids = {r["tmdb_id"] for r in client.get("/api/recommendations", params={"mode": "tonight"}).json()["results"]}
            assert 116149 not in tonight_ids
            from_wl_ids = {
                r["tmdb_id"]
                for r in client.get("/api/recommendations", params={"mode": "tonight", "from_watchlist": True}).json()["results"]
            }
            assert 116149 in from_wl_ids
            blend_no_wl = {
                r["tmdb_id"]
                for r in client.get(
                    "/api/recommendations/blend",
                    params={"partner_user_id": partner_id, "include_watchlist": False},
                ).json()["results"]
            }
            assert 116149 not in blend_no_wl
            trending_ids = {r["tmdb_id"] for r in client.get("/api/discover/trending").json()["results"]}
            assert 116149 not in trending_ids and 63463 not in trending_ids and 90001 not in trending_ids

            # 5) Refresh rotation (exclude_ids + seed) swaps recommendations without permanently hiding
            refreshed = client.get(
                "/api/recommendations",
                params={"exclude_ids": "tv:90669", "seed": 1, "limit": 1},
            ).json()["results"]
            assert len(refreshed) == 1 and refreshed[0]["tmdb_id"] != 90669
            assert client.get("/api/hidden").json() == []
            trending_refreshed = client.get(
                "/api/discover/trending",
                params={"exclude_ids": "movie:90002", "seed": 1},
            ).json()["results"]
            assert trending_refreshed and client.get("/api/hidden").json() == []
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
