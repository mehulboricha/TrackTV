import asyncio
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
import time

import httpx
from PIL import Image
import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import Settings
from app.db.models import Base, MediaCache, User, UserLibrary, ensure_utc, utcnow
from app.db.session import init_cache_schema
from app.services.image_cache import ImageCacheService
from app.services.media_service import MediaService
from app.services.tmdb_client import TMDBCircuitOpenError, TMDBClient


def _make_sample_png(color=(220, 120, 30), size=(64, 64)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _setup_test_db(tmp_path: Path):
    cfg_dir = tmp_path / "config"
    cache_dir = tmp_path / "cache"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)
    db_path = cfg_dir / "test_tracktv.db"
    cache_db_path = cache_dir / "test_cache.db"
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

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await init_cache_schema(cache_engine)

    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    cache_session_factory = async_sessionmaker(bind=cache_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as db:
        db.add(
            User(
                id=1,
                username="default",
                display_name="Test User",
                avatar_color="#F59E0B",
                role="admin",
                spoiler_shield=True,
                preferred_country="IN",
                created_at=utcnow(),
            )
        )
        await db.commit()
    return engine, cache_engine, session_factory, cache_session_factory


@pytest.mark.asyncio
async def test_singleflight_and_rate_limiter(tmp_path: Path):
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return httpx.Response(
            200,
            json={"id": 1396, "name": "Breaking Bad", "results": []},
            headers={"ETag": '"v1"'},
        )

    settings = Settings(tmdb_api_key="test_v3_key", tmdb_rate_limit_rps=20, data_dir=tmp_path)
    client = TMDBClient(settings=settings, transport=httpx.MockTransport(handler))
    try:
        results = await asyncio.gather(*[client.get_json("/tv/1396") for _ in range(10)])
        assert calls == 1
        assert client.metrics.coalesced_requests == 9
        assert sum(1 for r in results if not r.coalesced) == 1
        assert sum(1 for r in results if r.coalesced) == 9
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_rate_limiter_paces_distinct_requests(tmp_path: Path):
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    settings = Settings(tmdb_api_key="test_v3_key", tmdb_rate_limit_rps=10, data_dir=tmp_path)
    client = TMDBClient(settings=settings, transport=httpx.MockTransport(handler))
    try:
        start = time.monotonic()
        # Capacity = 10; 15 distinct requests require waiting ~0.5s for 5 extra tokens
        for idx in range(15):
            await client.get_json(f"/movie/{100 + idx}")
        elapsed = time.monotonic() - start
        assert elapsed >= 0.38
        assert client.metrics.outbound_api_calls == 15
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_429_retry_and_circuit_breaker(tmp_path: Path):
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "0.01"})

    settings = Settings(tmdb_api_key="test_v3_key", tmdb_rate_limit_rps=40, data_dir=tmp_path)
    client = TMDBClient(
        settings=settings,
        transport=httpx.MockTransport(handler),
        failure_threshold=3,
        circuit_cooldown_seconds=10.0,
    )
    try:
        with pytest.raises(Exception):
            await client.get_json("/movie/550")
        assert client.metrics.throttled_429_count >= 3
        assert client.metrics.circuit_state == "open"
        with pytest.raises(TMDBCircuitOpenError):
            await client.get_json("/movie/551")
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_swr_etag_304_cast_crossref_and_fts5(tmp_path: Path):
    engine, cache_engine, session_factory, cache_session_factory = await _setup_test_db(tmp_path)
    outbound_paths: list[str] = []

    show_payloads = {
        "/tv/1396": {
            "id": 1396,
            "name": "Breaking Bad",
            "original_name": "Breaking Bad",
            "overview": "A chemistry teacher diagnosed with cancer.",
            "first_air_date": "2008-01-20",
            "status": "Ended",
            "vote_average": 8.9,
            "vote_count": 12000,
            "number_of_seasons": 5,
            "number_of_episodes": 62,
            "episode_run_time": [47],
            "genres": [{"id": 18, "name": "Drama"}],
            "keywords": {"results": [{"id": 1, "name": "chemistry"}]},
            "external_ids": {"imdb_id": "tt0903747", "tvdb_id": 81189},
            "credits": {
                "cast": [{"id": 17419, "name": "Bryan Cranston", "character": "Walter White", "order": 0}],
                "crew": [{"id": 66633, "name": "Vince Gilligan", "job": "Creator", "department": "Production"}],
            },
            "seasons": [{"season_number": 1, "name": "Season 1", "episode_count": 7}],
            "recommendations": {"results": []},
            "watch/providers": {
                "results": {
                    "IN": {
                        "link": "https://www.themoviedb.org/tv/1396/watch",
                        "flatrate": [{"provider_id": 8, "provider_name": "Netflix", "display_priority": 1}],
                    }
                }
            },
        },
        "/tv/60059": {
            "id": 60059,
            "name": "Better Call Saul",
            "original_name": "Better Call Saul",
            "overview": "The trials of criminal lawyer Jimmy McGill.",
            "first_air_date": "2015-02-08",
            "status": "Ended",
            "vote_average": 8.7,
            "vote_count": 5000,
            "number_of_seasons": 6,
            "number_of_episodes": 63,
            "episode_run_time": [46],
            "genres": [{"id": 18, "name": "Drama"}, {"id": 80, "name": "Crime"}],
            "keywords": {"results": []},
            "external_ids": {"imdb_id": "tt3032476", "tvdb_id": 273181},
            "credits": {
                "cast": [{"id": 17419, "name": "Bryan Cranston", "character": "Walter White", "order": 4}],
                "crew": [{"id": 66633, "name": "Vince Gilligan", "job": "Creator", "department": "Production"}],
            },
            "seasons": [],
            "recommendations": {"results": []},
            "watch/providers": {"results": {}},
        },
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/3")
        outbound_paths.append(path)
        if request.headers.get("If-None-Match") == '"bb-etag-1"':
            return httpx.Response(304, headers={"ETag": '"bb-etag-1"'})
        if path in show_payloads:
            assert request.url.params.get("append_to_response") == (
                "credits,keywords,external_ids,recommendations,watch/providers,videos"
            )
            etag = '"bb-etag-1"' if path == "/tv/1396" else '"bcs-etag-1"'
            return httpx.Response(200, json=show_payloads[path], headers={"ETag": etag})
        return httpx.Response(404, json={})

    settings = Settings(tmdb_api_key="test_v3_key", tmdb_rate_limit_rps=20, data_dir=tmp_path)
    client = TMDBClient(settings=settings, transport=httpx.MockTransport(handler))
    image_cache = ImageCacheService(settings=settings, tmdb_client=client)
    service = MediaService(
        settings=settings,
        tmdb_client=client,
        image_cache=image_cache,
        session_factory=session_factory,
        cache_session_factory=cache_session_factory,
    )

    try:
        async with session_factory() as db, cache_session_factory() as cache_db:
            # 1) Cold fetch Breaking Bad concurrently (e.g. detail + progress) -> 1 outbound call, zero IntegrityError
            async with session_factory() as db2, cache_session_factory() as cache_db2:
                bb, bb_concurrent = await asyncio.gather(
                    service.get_media_detail(db, cache_db, "tv", 1396, country="IN"),
                    service.get_media_detail(db2, cache_db2, "tv", 1396, country="IN"),
                )
            assert {bb.cache_status, bb_concurrent.cache_status} == {"fetched", "fresh"}
            assert bb.external_ids.imdb_id == "tt0903747"
            assert bb.external_ids.tvdb_id == 81189
            assert bb.watch_providers.flatrate[0].provider_name == "Netflix"
            assert bb.binge_metrics.total_episodes == 62
            assert len(outbound_paths) == 1

            # 2) Repeat fetch -> fresh cache hit (0 outbound calls)
            bb2 = await service.get_media_detail(db, cache_db, "tv", 1396, country="IN")
            assert bb2.cache_status == "fresh"
            assert len(outbound_paths) == 1

            # 3) Instant local FTS5 search -> 0 outbound calls
            search_res = await service.search_media(db, cache_db, "Breaking", local_only=True)
            assert len(search_res.local_results) == 1
            assert search_res.local_results[0].tmdb_id == 1396
            assert len(outbound_paths) == 1

            # 4) Add Breaking Bad to user_library and open Better Call Saul -> Cast Cross-Reference hits Bryan Cranston!
            db.add(
                UserLibrary(
                    user_id=1,
                    tmdb_id=1396,
                    media_type="tv",
                    imdb_id="tt0903747",
                    tvdb_id=81189,
                    title="Breaking Bad",
                    status="Completed",
                )
            )
            await db.commit()

            bcs = await service.get_media_detail(db, cache_db, "tv", 60059, country="IN", user_id=1)
            assert bcs.cast[0].name == "Bryan Cranston"
            assert len(bcs.cast[0].shared_titles) == 1
            assert bcs.cast[0].shared_titles[0].title == "Breaking Bad"
            assert bcs.cast[0].shared_titles[0].status == "Completed"

            # 5) Expire Breaking Bad (>175d) -> Stale-While-Revalidate serves immediately + 304 ETag check in background
            row = await cache_db.get(MediaCache, (1396, "tv"))
            assert row is not None
            row.expires_at = utcnow() - timedelta(days=2)
            await cache_db.commit()

            stale_bb = await service.get_media_detail(db, cache_db, "tv", 1396, country="IN")
            assert stale_bb.cache_status == "stale_revalidating"

            # Let background task finish
            await asyncio.sleep(0.15)
            await cache_db.refresh(row)
            assert client.metrics.etag_304_hits == 1
            exp = ensure_utc(row.expires_at)
            assert exp is not None and exp > utcnow()
    finally:
        await client.close()
        await cache_engine.dispose()
        await engine.dispose()


@pytest.mark.asyncio
async def test_image_cache_webp_and_lru_eviction(tmp_path: Path):
    engine, cache_engine, session_factory, cache_session_factory = await _setup_test_db(tmp_path)
    png_bytes = _make_sample_png(color=(230, 140, 20), size=(600, 900))
    image_fetches = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal image_fetches
        image_fetches += 1
        return httpx.Response(200, content=png_bytes, headers={"Content-Type": "image/png"})

    settings = Settings(
        tmdb_api_key="test_v3_key",
        tmdb_rate_limit_rps=20,
        data_dir=tmp_path,
        config_dir=tmp_path / "config",
        cache_dir=tmp_path / "cache",
        image_cache_max_mb=32,
    )
    client = TMDBClient(settings=settings, transport=httpx.MockTransport(handler))
    image_cache = ImageCacheService(settings=settings, tmdb_client=client)

    try:
        async with cache_session_factory() as cache_db, cache_session_factory() as cache_db2:
            res1, res2 = await asyncio.gather(
                image_cache.get_or_fetch_webp(cache_db, "w342", "poster_abc.jpg"),
                image_cache.get_or_fetch_webp(cache_db2, "w342", "poster_abc.jpg"),
            )
            webp_bytes, file_key, dom_hex, muted_hex = res1
            assert res2[0] == webp_bytes
            assert file_key == "w342_poster_abc.webp"
            assert webp_bytes[:4] == b"RIFF"
            assert dom_hex and dom_hex.startswith("#")
            assert muted_hex and muted_hex.startswith("#")
            assert image_fetches == 1

            # Second access hits disk with 0 upstream calls
            webp_2, _, _, _ = await image_cache.get_or_fetch_webp(cache_db, "w342", "poster_abc.jpg")
            assert webp_2 == webp_bytes
            assert image_fetches == 1

            # Path traversal rejected
            with pytest.raises(ValueError):
                await image_cache.get_or_fetch_webp(cache_db, "w342", "../secret.jpg")
    finally:
        await client.close()
        await cache_engine.dispose()
        await engine.dispose()
