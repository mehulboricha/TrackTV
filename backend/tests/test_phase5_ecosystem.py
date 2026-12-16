import asyncio
from datetime import timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, SeasonCache, utcnow
import app.db.session as session_mod
import app.main as main_mod


def _setup_phase5_app(tmp_path: Path):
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
            db.add(
                MediaCache(
                    tmdb_id=1396,
                    media_type="tv",
                    imdb_id="tt0903747",
                    tvdb_id=81189,
                    payload_json=json.dumps(
                        {
                            "id": 1396,
                            "name": "Breaking Bad",
                            "seasons": [{"season_number": 1, "name": "S1", "episode_count": 7}],
                            "episode_run_time": [47],
                        }
                    ),
                    cached_at=now,
                    expires_at=exp,
                )
            )
            db.add(
                SeasonCache(
                    tmdb_id=1396,
                    season_number=1,
                    media_type="tv",
                    payload_json=json.dumps(
                        {
                            "season_number": 1,
                            "episodes": [
                                {"id": 1, "season_number": 1, "episode_number": 1, "name": "Pilot"},
                                {"id": 2, "season_number": 1, "episode_number": 2, "name": "Cat's in the Bag"},
                            ],
                        }
                    ),
                    cached_at=now,
                    expires_at=exp,
                )
            )
            db.add(
                MediaCache(
                    tmdb_id=550,
                    media_type="movie",
                    imdb_id="tt0137523",
                    payload_json=json.dumps({"id": 550, "title": "Fight Club", "runtime": 139}),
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


def test_jellyfin_plex_emby_scrobble_and_inventory_badges(tmp_path: Path):
    app, engine, cache_engine = _setup_phase5_app(tmp_path)
    try:
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            # 1) Create tokens for Jellyfin, Plex, Emby
            jf = client.post("/api/integrations/tokens", json={"server_type": "jellyfin", "name": "Home Jellyfin"}).json()
            px = client.post("/api/integrations/tokens", json={"server_type": "plex", "name": "Living Room Plex"}).json()
            em = client.post("/api/integrations/tokens", json={"server_type": "emby", "name": "Pi Emby"}).json()

            # 2) Jellyfin episode PlaybackStop scrobble -> marks Breaking Bad S01E01 watched & adds inventory badge
            jf_res = client.post(
                jf["webhook_path"],
                json={
                    "NotificationType": "PlaybackStop",
                    "PlayedToCompletion": True,
                    "ItemType": "Episode",
                    "SeriesName": "Breaking Bad",
                    "SeasonNumber": 1,
                    "EpisodeNumber": 1,
                    "ProviderIds": {"Tmdb": "1396"},
                },
            )
            assert jf_res.status_code == 200
            assert jf_res.json()["status"] == "matched"
            assert jf_res.json()["tmdb_id"] == 1396

            prog = client.get("/api/tracking/shows/1396/progress").json()
            assert prog["watched_regular_count"] == 1

            detail = client.get("/api/media/tv/1396").json()
            assert "jellyfin" in detail["in_media_server"]

            # 3) Plex multipart/form-data scrobble -> marks Fight Club completed & adds Plex inventory badge
            plex_payload = json.dumps(
                {
                    "event": "media.scrobble",
                    "Metadata": {
                        "type": "movie",
                        "title": "Fight Club",
                        "Guid": [{"id": "imdb://tt0137523"}],
                    },
                }
            )
            px_res = client.post(px["webhook_path"], data={"payload": plex_payload})
            assert px_res.status_code == 200
            assert px_res.json()["status"] == "matched"
            assert px_res.json()["tmdb_id"] == 550

            fc_detail = client.get("/api/media/movie/550").json()
            assert "plex" in fc_detail["in_media_server"]
            assert fc_detail["library_entry"]["status"] == "Completed"

            # 4) Emby episode scrobble -> marks Breaking Bad S01E02 watched
            em_res = client.post(
                em["webhook_path"],
                json={
                    "Event": "playback.stop",
                    "PlaybackInfo": {"PlayedToCompletion": True},
                    "Item": {
                        "Type": "Episode",
                        "SeriesName": "Breaking Bad",
                        "ParentIndexNumber": 1,
                        "IndexNumber": 2,
                        "ProviderIds": {"Tvdb": "81189"},
                    },
                },
            )
            assert em_res.status_code == 200
            assert em_res.json()["status"] == "matched"
            assert client.get("/api/tracking/shows/1396/progress").json()["watched_regular_count"] == 2

            # 5) Events log shows 3 matched scrobbles
            events = client.get("/api/integrations/events").json()
            assert len(events) == 3
            assert all(e["status"] == "matched" for e in events)
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
