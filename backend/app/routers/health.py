import os
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db.models import (
    EpisodeLog,
    ImageMeta,
    MediaCache,
    PersonCache,
    SeasonCache,
    User,
    UserLibrary,
    WatchProvidersCache,
)
from app.db.session import get_db
from app.schemas.media import CacheStatsResponse, HealthResponse
from app.services.auth import require_admin

router = APIRouter(tags=["health"])


@router.get("/api/health", response_model=HealthResponse)
async def health_check(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    wal_mode = False
    try:
        journal = (await db.execute(text("PRAGMA journal_mode;"))).scalar_one_or_none()
        wal_mode = str(journal).lower() == "wal"
    except Exception:
        wal_mode = False

    data_writable = False
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        probe = settings.data_dir / ".health_probe"
        probe.write_text("ok")
        probe.unlink(missing_ok=True)
        data_writable = True
    except OSError:
        data_writable = os.access(settings.data_dir, os.W_OK)

    status = "ok" if (wal_mode and data_writable) else "degraded"
    return HealthResponse(
        status=status,
        app=settings.app_name,
        version=settings.app_version,
        sqlite_wal=wal_mode,
        data_dir_writable=data_writable,
        tmdb_configured=settings.tmdb_configured,
        default_country=settings.default_country,
    )


@router.get("/api/admin/cache-stats", response_model=CacheStatsResponse)
async def cache_stats(
    request: Request,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> CacheStatsResponse:
    tmdb_client = request.app.state.tmdb_client
    image_cache = request.app.state.image_cache

    counts: dict[str, int] = {}
    for name, model in (
        ("users", User),
        ("user_library", UserLibrary),
        ("episode_logs", EpisodeLog),
        ("media_cache", MediaCache),
        ("season_cache", SeasonCache),
        ("watch_providers_cache", WatchProvidersCache),
        ("person_cache", PersonCache),
        ("image_meta", ImageMeta),
    ):
        counts[name] = int((await db.execute(select(func.count()).select_from(model))).scalar_one())

    return CacheStatsResponse(
        tmdb_client=await tmdb_client.stats_snapshot(),
        database_counts=counts,
        image_cache=await image_cache.disk_stats(),
    )
