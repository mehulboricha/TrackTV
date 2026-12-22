import asyncio
import json
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, SeasonCache, utcnow
import app.db.session as session_mod
import app.main as main_mod


def _setup_app(tmp_path: Path):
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

    today = date.today()
    yesterday = (today - timedelta(days=1)).isoformat()
    tomorrow = (today + timedelta(days=3)).isoformat()

    async def _seed():
        async with test_cache_session() as db:
            now = utcnow()
            exp = now + timedelta(days=100)
            show_payload = {
                "id": 77777,
                "name": "Upcoming Test Show",
                "status": "Returning Series",
                "episode_run_time": [45],
                "number_of_seasons": 1,
                "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 3}],
                "genres": [{"name": "Drama"}],
                "vote_average": 8.0,
            }
            db.add(
                MediaCache(
                    tmdb_id=77777, media_type="tv", payload_json=json.dumps(show_payload),
                    status="Returning Series", cached_at=now, expires_at=exp,
                )
            )
            db.add(
                SeasonCache(
                    tmdb_id=77777, season_number=1, media_type="tv",
                    payload_json=json.dumps({
                        "season_number": 1,
                        "episodes": [
                            {"id": 77701, "season_number": 1, "episode_number": 1, "name": "Aired One", "air_date": yesterday, "runtime": 45},
                            {"id": 77702, "season_number": 1, "episode_number": 2, "name": "Future One", "air_date": tomorrow, "runtime": 45},
                            {"id": 77703, "season_number": 1, "episode_number": 3, "name": "TBA One", "air_date": None, "runtime": 45},
                        ],
                    }),
                    cached_at=now, expires_at=exp,
                )
            )
            db.add(
                MediaCache(
                    tmdb_id=88888, media_type="tv",
                    payload_json=json.dumps({
                        "id": 88888,
                        "name": "Second Aired Show",
                        "status": "Returning Series",
                        "episode_run_time": [40],
                        "number_of_seasons": 1,
                        "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 2}],
                        "genres": [{"name": "Drama"}],
                        "vote_average": 7.5,
                    }),
                    status="Returning Series", cached_at=now, expires_at=exp,
                )
            )
            db.add(
                SeasonCache(
                    tmdb_id=88888, season_number=1, media_type="tv",
                    payload_json=json.dumps({
                        "season_number": 1,
                        "episodes": [
                            {"id": 88801, "season_number": 1, "episode_number": 1, "name": "Ep 1", "air_date": yesterday, "runtime": 40},
                            {"id": 88802, "season_number": 1, "episode_number": 2, "name": "Ep 2", "air_date": yesterday, "runtime": 40},
                        ],
                    }),
                    cached_at=now, expires_at=exp,
                )
            )
            for tid, title in ((601, "Alpha Movie"), (602, "Beta Movie")):
                db.add(
                    MediaCache(
                        tmdb_id=tid, media_type="movie",
                        payload_json=json.dumps({
                            "id": tid, "title": title, "release_date": "2020-01-01",
                            "runtime": 100, "genres": [{"name": "Drama"}],
                            "credits": {"cast": [], "crew": []}, "vote_average": 7.0,
                        }),
                        status="Released", cached_at=now, expires_at=exp,
                    )
                )
            await db.commit()

    asyncio.run(_seed())
    settings = Settings(config_dir=cfg_dir, cache_dir=cache_dir, tmdb_api_key="", default_country="IN")
    app = main_mod.create_app(custom_settings=settings)
    app.dependency_overrides[session_mod.get_db] = override_get_db
    app.dependency_overrides[session_mod.get_cache_db] = override_get_cache_db
    return app, engine, cache_engine


def test_upcoming_episodes_and_hidden_titles(tmp_path: Path):
    app, engine, cache_engine = _setup_app(tmp_path)
    try:
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            # Add show to Watching; only the aired episode should surface
            assert client.post(
                "/api/library",
                json={"tmdb_id": 77777, "media_type": "tv", "title": "Upcoming Test Show", "status": "Watching"},
            ).status_code == 200
            queue = client.get("/api/tracking/up-next").json()
            assert len(queue["items"]) == 1
            item = queue["items"][0]
            assert item["next_episode"] == 1
            assert item["is_upcoming"] is False
            assert item["total_episodes"] == 1
            assert item["remaining_minutes"] == 45

            # After watching ep1, the unaired ep2 surfaces as Upcoming with countdown
            assert client.post(
                "/api/tracking/episodes/watch",
                json={"tmdb_id": 77777, "season_number": 1, "episode_number": 1},
            ).status_code == 200
            queue = client.get("/api/tracking/up-next").json()
            assert len(queue["items"]) == 1
            item = queue["items"][0]
            assert item["next_episode"] == 2
            assert item["is_upcoming"] is True
            assert item["days_until_air"] == 3
            assert item["total_episodes"] == 1
            assert item["remaining_minutes"] == 0

            # Recommendations include both movies before hiding
            recs = client.get("/api/recommendations").json()
            ids = {r["tmdb_id"] for r in recs["results"]}
            assert 601 in ids and 602 in ids

            # Hide one movie
            assert client.post(
                "/api/hidden",
                json={"tmdb_id": 601, "media_type": "movie", "title": "Alpha Movie"},
            ).status_code == 201

            recs = client.get("/api/recommendations").json()
            ids = {r["tmdb_id"] for r in recs["results"]}
            assert 601 not in ids and 602 in ids

            # Trending fallback (TMDB unconfigured) also excludes hidden title
            trending = client.get("/api/discover/trending").json()
            assert 601 not in {r["tmdb_id"] for r in trending["results"]}

            hidden = client.get("/api/hidden").json()
            assert len(hidden) == 1
            assert hidden[0]["title"] == "Alpha Movie"

            # Unhide restores it
            assert client.delete("/api/hidden/movie/601").status_code == 204
            recs = client.get("/api/recommendations").json()
            assert 601 in {r["tmdb_id"] for r in recs["results"]}

            # Most recently watched aired show moves to the top of Up Next
            assert client.post(
                "/api/library",
                json={"tmdb_id": 88888, "media_type": "tv", "title": "Second Aired Show", "status": "Watching"},
            ).status_code == 200
            assert client.post(
                "/api/tracking/episodes/watch",
                json={"tmdb_id": 88888, "season_number": 1, "episode_number": 1},
            ).status_code == 200
            # Add a third aired show later so 88888 is no longer top, then watch 88888 again
            assert client.post(
                "/api/library",
                json={"tmdb_id": 88888, "media_type": "tv", "title": "Second Aired Show", "status": "Plan to Watch"},
            ).status_code == 200
            # Unwatch ep1 on 77777 so both 77777 and 88888 are aired, then watch 88888 ep1 -> 88888 is #1
            assert client.delete("/api/tracking/episodes/watch/77777/1/1").status_code == 200
            assert client.post(
                "/api/tracking/episodes/watch",
                json={"tmdb_id": 88888, "season_number": 1, "episode_number": 1},
            ).status_code == 200
            ordered = client.get("/api/tracking/up-next").json()["items"]
            assert [i["tmdb_id"] for i in ordered[:2]] == [88888, 77777]
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
