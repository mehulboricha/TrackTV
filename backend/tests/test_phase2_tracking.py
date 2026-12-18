import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, SeasonCache, utcnow
import app.db.session as session_mod
import app.main as main_mod


def _setup_app(tmp_path: Path):
    import asyncio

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

    # Seed cached TV show (2 seasons x 2 episodes = 4 regular eps) + 1 movie
    async def _seed_cache():
        async with test_cache_session() as db:
            now = utcnow()
            exp = now.replace(year=now.year + 1)
            show_payload = {
                "id": 1396,
                "name": "Breaking Bad",
                "first_air_date": "2008-01-20",
                "status": "Ended",
                "episode_run_time": [47],
                "number_of_seasons": 2,
                "number_of_episodes": 4,
                "seasons": [
                    {"season_number": 0, "name": "Specials", "episode_count": 3},
                    {"season_number": 1, "name": "Season 1", "episode_count": 2},
                    {"season_number": 2, "name": "Season 2", "episode_count": 2},
                ],
                "credits": {"cast": [{"id": 17419, "name": "Bryan Cranston", "character": "Walter White"}]},
                "vote_average": 9.0,
            }
            db.add(
                MediaCache(
                    tmdb_id=1396,
                    media_type="tv",
                    payload_json=json.dumps(show_payload),
                    status="Ended",
                    cached_at=now,
                    expires_at=exp,
                )
            )
            for s_num in (1, 2):
                db.add(
                    SeasonCache(
                        tmdb_id=1396,
                        season_number=s_num,
                        media_type="tv",
                        payload_json=json.dumps(
                            {
                                "season_number": s_num,
                                "name": f"Season {s_num}",
                                "episodes": [
                                    {
                                        "id": s_num * 100 + 1,
                                        "season_number": s_num,
                                        "episode_number": 1,
                                        "name": f"S{s_num} Ep 1",
                                        "overview": "First ep",
                                        "air_date": "2020-01-01",
                                        "runtime": 45,
                                    },
                                    {
                                        "id": s_num * 100 + 2,
                                        "season_number": s_num,
                                        "episode_number": 2,
                                        "name": f"S{s_num} Ep 2",
                                        "overview": "Second ep",
                                        "air_date": "2020-01-08",
                                        "runtime": 50,
                                    },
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
                    payload_json=json.dumps(
                        {
                            "id": 550,
                            "title": "Fight Club",
                            "release_date": "1999-10-15",
                            "runtime": 139,
                            "vote_average": 8.4,
                        }
                    ),
                    status="Released",
                    cached_at=now,
                    expires_at=exp,
                )
            )
            # Ongoing returning show with 1 season x 2 eps -> cannot be Completed manually or automatically
            db.add(
                MediaCache(
                    tmdb_id=94997,
                    media_type="tv",
                    payload_json=json.dumps(
                        {
                            "id": 94997,
                            "name": "House of the Dragon",
                            "first_air_date": "2022-08-21",
                            "status": "Returning Series",
                            "episode_run_time": [60],
                            "number_of_seasons": 1,
                            "number_of_episodes": 2,
                            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 2}],
                            "vote_average": 8.4,
                        }
                    ),
                    status="Returning Series",
                    cached_at=now,
                    expires_at=exp,
                )
            )
            db.add(
                SeasonCache(
                    tmdb_id=94997,
                    season_number=1,
                    media_type="tv",
                    payload_json=json.dumps(
                        {
                            "season_number": 1,
                            "episodes": [
                                {"id": 9101, "season_number": 1, "episode_number": 1, "name": "E1", "air_date": "2022-08-21"},
                                {"id": 9102, "season_number": 1, "episode_number": 2, "name": "E2", "air_date": "2022-08-28"},
                            ],
                        }
                    ),
                    cached_at=now,
                    expires_at=exp,
                )
            )
            # Canceled show with 1 season x 1 ep -> allowed to complete once regular season watched
            db.add(
                MediaCache(
                    tmdb_id=1899,
                    media_type="tv",
                    payload_json=json.dumps(
                        {
                            "id": 1899,
                            "name": "1899",
                            "first_air_date": "2022-11-17",
                            "status": "Canceled",
                            "episode_run_time": [50],
                            "number_of_seasons": 1,
                            "number_of_episodes": 1,
                            "seasons": [
                                {"season_number": 0, "name": "Specials", "episode_count": 1},
                                {"season_number": 1, "name": "Season 1", "episode_count": 1},
                            ],
                            "vote_average": 7.6,
                        }
                    ),
                    status="Canceled",
                    cached_at=now,
                    expires_at=exp,
                )
            )
            db.add(
                SeasonCache(
                    tmdb_id=1899,
                    season_number=1,
                    media_type="tv",
                    payload_json=json.dumps(
                        {
                            "season_number": 1,
                            "episodes": [
                                {"id": 18991, "season_number": 1, "episode_number": 1, "name": "The Ship", "air_date": "2022-11-17"},
                            ],
                        }
                    ),
                    cached_at=now,
                    expires_at=exp,
                )
            )
            await db.commit()

    asyncio.run(_seed_cache())
    settings = Settings(config_dir=cfg_dir, cache_dir=cache_dir, tmdb_api_key="", default_country="IN")
    app = main_mod.create_app(custom_settings=settings)
    app.dependency_overrides[session_mod.get_db] = override_get_db
    app.dependency_overrides[session_mod.get_cache_db] = override_get_cache_db
    return app, engine, cache_engine


def test_up_next_bulk_watch_rewatch_reactions_and_lists(tmp_path: Path):
    import asyncio

    app, engine, cache_engine = _setup_app(tmp_path)
    try:
        with TestClient(app) as client:
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            # Reject "Up Next" status (removed from library statuses)
            up_next_rejected = client.post(
                "/api/library",
                json={"tmdb_id": 1396, "media_type": "tv", "title": "Breaking Bad", "status": "Up Next"},
            )
            assert up_next_rejected.status_code == 422

            # Reject manual Completed on Ended show before all regular seasons are watched
            early_complete = client.post(
                "/api/library",
                json={"tmdb_id": 1396, "media_type": "tv", "title": "Breaking Bad", "status": "Completed"},
            )
            assert early_complete.status_code == 400

            # 1) Watching an episode of a new series automatically puts it in Watching (even without /api/library first!)
            assert client.post(
                "/api/tracking/episodes/watch",
                json={
                    "tmdb_id": 1396,
                    "season_number": 1,
                    "episode_number": 1,
                    "rating": 4.5,
                    "reaction_tag": "Mind-Blown",
                    "favorite_character": "Walter White",
                    "notes": "Pilot hooked me!",
                },
            ).status_code == 200
            lib_after_first_ep = client.get("/api/library").json()
            assert lib_after_first_ep[0]["status"] == "Watching"

            # Still rejects manual Completed while S1E2 & S2 remain unwatched
            assert client.post(
                "/api/library",
                json={"tmdb_id": 1396, "media_type": "tv", "title": "Breaking Bad", "status": "Completed"},
            ).status_code == 400

            q1 = client.get("/api/tracking/up-next").json()
            assert q1["spoiler_shield"] is True
            assert len(q1["items"]) == 1
            assert q1["items"][0]["next_season"] == 1
            assert q1["items"][0]["next_episode"] == 2
            assert q1["items"][0]["total_episodes"] == 4

            # Reject invalid non-half-star rating
            bad = client.patch(
                "/api/tracking/episodes/log",
                json={"tmdb_id": 1396, "season_number": 1, "episode_number": 1, "rating": 4.3},
            )
            assert bad.status_code == 422

            # 3) Bulk Mark Season 1 -> advances Up Next to S02E01
            ms = client.post(
                "/api/tracking/episodes/mark-season",
                json={"tmdb_id": 1396, "season_number": 1, "watched": True},
            )
            assert ms.status_code == 200
            assert ms.json()["watched_regular_count"] == 2
            q3 = client.get("/api/tracking/up-next").json()
            assert q3["items"][0]["next_season"] == 2
            assert q3["items"][0]["next_episode"] == 1

            # 4) Mark Up To Here (S02E02) -> completes entire show & records completion timestamp
            mut = client.post(
                "/api/tracking/episodes/mark-up-to",
                json={"tmdb_id": 1396, "season_number": 2, "episode_number": 2},
            )
            assert mut.status_code == 200
            prog = mut.json()
            assert prog["watched_regular_count"] == 4
            assert prog["rewatch_cycles"][0]["completed_at"] is not None
            lib = client.get("/api/library").json()
            assert lib[0]["status"] == "Completed"
            assert client.get("/api/tracking/up-next").json()["items"] == []

            # 5) Start Rewatch -> cycle_number=1, preserves cycle 0 logs, Up Next returns to S01E01
            rw = client.post("/api/tracking/rewatch/tv/1396/start")
            assert rw.status_code == 200
            assert len(rw.json()) == 2
            assert rw.json()[0]["cycle_number"] == 1

            q_rw = client.get("/api/tracking/up-next").json()
            assert len(q_rw["items"]) == 1
            assert q_rw["items"][0]["rewatch_number"] == 1
            assert q_rw["items"][0]["next_season"] == 1
            assert q_rw["items"][0]["next_episode"] == 1

            # 6) Movie completion + rewatch cycle
            assert client.post(
                "/api/tracking/rewatch/movie/550/complete",
                json={"rating": 5.0, "notes": "First watch"},
            ).status_code == 200
            assert client.post("/api/tracking/rewatch/movie/550/start").status_code == 200
            m_cycles = client.post(
                "/api/tracking/rewatch/movie/550/complete",
                json={"rating": 4.5, "notes": "Rewatch #1"},
            ).json()
            assert len(m_cycles) == 2
            assert m_cycles[0]["cycle_number"] == 1
            assert m_cycles[0]["completed_at"] is not None

            # 7) Custom Lists CRUD
            lst = client.post(
                "/api/lists",
                json={"name": "Weekend Mind-Benders", "description": "Top twists"},
            ).json()
            list_id = lst["id"]
            added = client.post(f"/api/lists/{list_id}/items", json={"tmdb_id": 550, "media_type": "movie"}).json()
            assert len(added["items"]) == 1
            assert added["items"][0]["title"] == "Fight Club"

            lists = client.get("/api/lists").json()
            assert len(lists) == 1
            assert lists[0]["item_count"] == 1

            removed = client.delete(f"/api/lists/{list_id}/items/movie/550").json()
            assert removed["items"] == []
            assert client.delete(f"/api/lists/{list_id}").status_code == 204
            # 8) Returning Series: test full-season catch-up (season_number=1 with episode_number omitted) keeps Watching & rejects Completed
            assert client.post(
                "/api/tracking/episodes/mark-up-to",
                json={"tmdb_id": 94997, "season_number": 1},
            ).status_code == 200
            hotd_prog = client.get("/api/tracking/shows/94997/progress").json()
            assert hotd_prog["watched_regular_count"] == 2
            hotd_lib = next(x for x in client.get("/api/library").json() if x["tmdb_id"] == 94997)
            assert hotd_lib["status"] == "Watching"
            assert client.post(
                "/api/library",
                json={"tmdb_id": 94997, "media_type": "tv", "status": "Completed"},
            ).status_code == 400
            assert client.post("/api/tracking/rewatch/tv/94997/complete", json={}).status_code == 400

            # 9) Canceled show with regular season watched (ignoring Specials season 0!) completes properly
            assert client.post(
                "/api/tracking/episodes/watch",
                json={"tmdb_id": 1899, "season_number": 1, "episode_number": 1},
            ).status_code == 200
            c_lib = next(x for x in client.get("/api/library").json() if x["tmdb_id"] == 1899)
            assert c_lib["status"] == "Completed"
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
