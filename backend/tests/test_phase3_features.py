import asyncio
from datetime import date, timedelta
import gzip
from io import BytesIO
import json
from pathlib import Path
import time
import zipfile

from fastapi.testclient import TestClient
import httpx
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, SeasonCache, utcnow
import app.db.session as session_mod
import app.main as main_mod
from app.services.imdb_sync_service import maybe_sync_imdb_on_startup, run_imdb_bulk_sync
from app.services.importer_service import parse_import_payload


def _setup_phase3_app(tmp_path: Path):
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

    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()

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
                    status="Returning Series",
                    payload_json=json.dumps(
                        {
                            "id": 1396,
                            "name": "Breaking Bad",
                            "first_air_date": "2008-01-20",
                            "origin_country": ["US"],
                            "genres": [{"id": 18, "name": "Drama"}, {"id": 80, "name": "Crime"}],
                            "episode_run_time": [47],
                            "external_ids": {"imdb_id": "tt0903747", "tvdb_id": 81189},
                            "seasons": [{"season_number": 1, "name": "S1", "episode_count": 2}],
                            "next_episode_to_air": {
                                "season_number": 1,
                                "episode_number": 2,
                                "name": "Upcoming Ep",
                                "air_date": tomorrow_str,
                            },
                            "vote_average": 8.9,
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
                                {
                                    "id": 101,
                                    "season_number": 1,
                                    "episode_number": 1,
                                    "name": "Pilot",
                                    "air_date": today_str,
                                    "runtime": 58,
                                },
                                {
                                    "id": 102,
                                    "season_number": 1,
                                    "episode_number": 2,
                                    "name": "Upcoming Ep",
                                    "air_date": tomorrow_str,
                                    "runtime": 48,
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
                    imdb_id="tt0137523",
                    status="Released",
                    payload_json=json.dumps(
                        {
                            "id": 550,
                            "title": "Fight Club",
                            "release_date": "1999-10-15",
                            "origin_country": ["US"],
                            "genres": [{"id": 18, "name": "Drama"}],
                            "runtime": 139,
                            "external_ids": {"imdb_id": "tt0137523"},
                            "vote_average": 8.4,
                        }
                    ),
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
    return app, engine, cache_engine, test_cache_session, settings


def test_multi_format_parsers():
    # 1) TV Time GDPR CSV
    tvtime_csv = b"tvdb_id,series_name,season_number,episode_number,updated_at,status\n81189,Breaking Bad,1,1,2026-01-10 20:00:00,watching\n"
    fmt, entries = parse_import_payload("auto", "tracking-prod-records-v2.csv", tvtime_csv)
    assert fmt == "tvtime_gdpr"
    assert entries[0].tvdb_id == 81189
    assert len(entries[0].episodes) == 1

    # 2) IMDb CSV
    imdb_csv = b"Const,Your Rating,Date Rated,Title,Title Type,Year\ntt0137523,9,2026-02-01,Fight Club,movie,1999\n"
    fmt, entries = parse_import_payload("auto", "ratings.csv", imdb_csv)
    assert fmt == "imdb_csv"
    assert entries[0].imdb_id == "tt0137523"
    assert entries[0].rating == 4.5

    # 3) Letterboxd ZIP
    lb_buf = BytesIO()
    with zipfile.ZipFile(lb_buf, "w") as zf:
        zf.writestr("watched.csv", "Date,Name,Year,Letterboxd URI\n2026-01-01,Fight Club,1999,https://boxd.it/x\n")
        zf.writestr("ratings.csv", "Date,Name,Year,Letterboxd URI,Rating\n2026-01-01,Fight Club,1999,https://boxd.it/x,4.5\n")
    fmt, entries = parse_import_payload("auto", "letterboxd-export.zip", lb_buf.getvalue())
    assert fmt == "letterboxd"
    assert entries[0].rating == 4.5

    # 4) Trakt JSON
    trakt = json.dumps([{"movie": {"title": "Fight Club", "year": 1999, "ids": {"tmdb": 550, "imdb": "tt0137523"}}}]).encode()
    fmt, entries = parse_import_payload("auto", "watched-movies.json", trakt)
    assert fmt == "trakt_json"
    assert entries[0].tmdb_id == 550

    # 5) Simkl JSON
    simkl = json.dumps({"movies": [{"status": "completed", "rating": 8, "movie": {"title": "Fight Club", "ids": {"imdb": "tt0137523"}}}]}).encode()
    fmt, entries = parse_import_payload("auto", "simkl_backup.json", simkl)
    assert fmt == "simkl"
    assert entries[0].rating == 4.0

    # 6) MyAnimeList XML.gz
    mal_xml = gzip.compress(
        b"<myanimelist><anime><series_title>Death Note</series_title><series_type>TV</series_type><my_watched_episodes>12</my_watched_episodes><my_score>9</my_score><my_status>Watching</my_status></anime></myanimelist>"
    )
    fmt, entries = parse_import_payload("auto", "animelist.xml.gz", mal_xml)
    assert fmt == "mal_xml"
    assert entries[0].watched_episode_count == 12
    assert entries[0].rating == 4.5


def test_phase3_import_backup_imdb_calendar_webhooks_and_stats(tmp_path: Path):
    app, engine, cache_engine, test_cache_session, settings = _setup_phase3_app(tmp_path)
    webhook_hits: list[str] = []

    async def mock_webhook_handler(request: httpx.Request) -> httpx.Response:
        webhook_hits.append(str(request.url))
        return httpx.Response(200, json={"ok": True})

    try:
        with TestClient(app) as client:
            app.state.calendar_service.webhook_transport = httpx.MockTransport(mock_webhook_handler)
            assert client.post("/api/auth/login", json={"username": "tracktv", "password": "tracktv"}).status_code == 200

            # 1) Upload TV Time + IMDb imports and wait for background worker
            tvtime_csv = b"tvdb_id,series_name,season_number,episode_number,updated_at,status\n81189,Breaking Bad,1,1,2026-03-01 12:00:00,watching\n"
            up = client.post(
                "/api/imports/upload",
                data={"source_format": "tvtime_gdpr"},
                files={"file": ("tracking-prod-records-v2.csv", tvtime_csv, "text/csv")},
            )
            assert up.status_code == 202
            job_id = up.json()["id"]

            imdb_csv = b"Const,Your Rating,Date Rated,Title,Title Type,Year\ntt0137523,9,2026-03-02,Fight Club,movie,1999\n"
            up2 = client.post(
                "/api/imports/upload",
                data={"source_format": "imdb_csv"},
                files={"file": ("ratings.csv", imdb_csv, "text/csv")},
            )
            assert up2.status_code == 202
            job2_id = up2.json()["id"]

            for _ in range(40):
                j1 = client.get(f"/api/imports/jobs/{job_id}").json()
                j2 = client.get(f"/api/imports/jobs/{job2_id}").json()
                if j1["status"] == "completed" and j2["status"] == "completed":
                    break
                time.sleep(0.05)

            assert j1["imported_items"] == 1
            assert j2["imported_items"] == 1
            lib = client.get("/api/library").json()
            assert len(lib) == 2

            # 2) Nightly IMDb bulk TSV sync -> populates imdb_ratings & shows up in MediaDetail
            tsv_gz = gzip.compress(b"tconst\taverageRating\tnumVotes\ntt0903747\t9.5\t2200000\ntt0137523\t8.8\t2400000\n")
            loaded = asyncio.run(run_imdb_bulk_sync(settings, test_cache_session, raw_gz_bytes=tsv_gz))
            assert loaded == 2
            # Verify startup IMDb check skips when recently synced within interval
            skipped_res = asyncio.run(maybe_sync_imdb_on_startup(settings, test_cache_session, delay_seconds=0))
            assert skipped_res is None
            sync_stat = client.get("/api/admin/sync/status").json()
            assert sync_stat["imdb_ratings_count"] == 2

            bb_detail = client.get("/api/media/tv/1396").json()
            assert bb_detail["imdb_rating"] == 9.5
            assert bb_detail["imdb_votes"] == 2200000

            # 3) Portable JSON backup & Admin SQLite backup
            jb = client.get("/api/backup/export.json")
            assert jb.status_code == 200
            assert jb.json()["tracktv_backup_version"] == 1
            assert len(jb.json()["library"]) == 2
            assert len(jb.json()["episode_logs"]) == 1

            sb = client.get("/api/admin/backup/sqlite")
            assert sb.status_code == 200
            assert sb.content[:15] == b"SQLite format 3"

            # 4) Release Calendar + .ics Feed
            cal = client.get("/api/calendar").json()
            assert len(cal["events"]) >= 2
            assert len(cal["upcoming_countdown"]) >= 1

            tok = client.get("/api/calendar/token").json()
            ics = client.get(tok["feed_path"])
            assert ics.status_code == 200
            assert "BEGIN:VCALENDAR" in ics.text
            assert "Breaking Bad S01E02" in ics.text

            # 5) Webhook channel + test delivery
            ch = client.post(
                "/api/notifications/channels",
                json={"provider": "ntfy", "name": "My Phone", "config": {"server_url": "https://ntfy.sh", "topic": "tracktv_test"}},
            ).json()
            tst = client.post(f"/api/notifications/channels/{ch['id']}/test")
            assert tst.status_code == 200
            assert any("ntfy.sh/tracktv_test" in h for h in webhook_hits)

            # 6) Stats & Yearly Wrapped
            st = client.get("/api/stats/overview").json()
            assert st["wrapped"]["total_hours"] > 0
            assert st["wrapped"]["total_episodes"] == 1
            assert st["wrapped"]["total_movies"] == 1
            assert len(st["heatmap"]) >= 365
            assert len(st["genres"]) >= 1
    finally:
        asyncio.run(cache_engine.dispose())
        asyncio.run(engine.dispose())
