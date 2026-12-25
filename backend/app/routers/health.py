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
from app.db.session import get_cache_db, get_db
from app.schemas.media import CacheStatsResponse, HealthResponse
from app.services.auth import require_admin

router = APIRouter(tags=["health"])


def _check_dir_writable(target: Path) -> bool:
    try:
        target.mkdir(parents=True, exist_ok=True)
        probe = target / ".health_probe"
        probe.write_text("ok")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return os.access(target, os.W_OK)


@router.get("/api/health", response_model=HealthResponse)
async def health_check(
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
    settings: Settings = Depends(get_settings),
) -> HealthResponse:
    wal_mode = False
    try:
        cfg_journal = (await db.execute(text("PRAGMA journal_mode;"))).scalar_one_or_none()
        cache_journal = (await cache_db.execute(text("PRAGMA journal_mode;"))).scalar_one_or_none()
        wal_mode = str(cfg_journal).lower() == "wal" and str(cache_journal).lower() == "wal"
    except Exception:
        wal_mode = False

    data_writable = _check_dir_writable(settings.resolved_config_dir) and _check_dir_writable(
        settings.resolved_cache_dir
    )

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
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CacheStatsResponse:
    tmdb_client = request.app.state.tmdb_client
    image_cache = request.app.state.image_cache

    counts: dict[str, int] = {}
    for name, model in (
        ("users", User),
        ("user_library", UserLibrary),
        ("episode_logs", EpisodeLog),
    ):
        counts[name] = int((await db.execute(select(func.count()).select_from(model))).scalar_one())

    for name, model in (
        ("media_cache", MediaCache),
        ("season_cache", SeasonCache),
        ("watch_providers_cache", WatchProvidersCache),
        ("person_cache", PersonCache),
        ("image_meta", ImageMeta),
    ):
        counts[name] = int((await cache_db.execute(select(func.count()).select_from(model))).scalar_one())

    return CacheStatsResponse(
        tmdb_client=await tmdb_client.stats_snapshot(),
        database_counts=counts,
        image_cache=await image_cache.disk_stats(),
    )


@router.get("/api/connectivity")
async def get_connectivity(request: Request) -> dict:
    offline = request.app.state.tmdb_client.is_wan_offline
    return {"wan_online": not offline, "local_mode": offline}


@router.post("/api/connectivity/check")
async def check_connectivity(request: Request) -> dict:
    online = await request.app.state.tmdb_client.probe_wan_connectivity(force=True)
    return {"wan_online": online, "local_mode": not online}
