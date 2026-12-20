import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db.models import NotificationChannel, User, utcnow
from app.db.session import AsyncSessionLocal, CacheSessionLocal, cache_engine, init_cache_schema
from app.routers import admin, auth, health, hidden, images, media, phase3, phase4, phase5, tracking
from app.services.auth import get_or_create_secret_key, hash_secret
from app.services.calendar_service import CalendarService
from app.services.hidden_title_service import HiddenTitleService
from app.services.image_cache import ImageCacheService
from app.services.imdb_sync_service import (
    maybe_sync_imdb_on_startup,
    run_imdb_bulk_sync,
    run_returning_tv_changes_sync,
)
from app.services.importer_service import ImporterService
from app.services.media_service import MediaService
from app.services.recommendation_service import RecommendationService
from app.services.scrobble_service import ScrobbleService
from app.services.tmdb_client import TMDBClient
from app.services.tracking_service import TrackingService


async def _ensure_default_admin(settings: Settings) -> None:
    async with AsyncSessionLocal() as db:
        existing_admin = (
            await db.execute(select(User).where(User.role == "admin").limit(1))
        ).scalar_one_or_none()
        if existing_admin is not None:
            return

        existing_tracktv = (
            await db.execute(select(User).where(User.username == "tracktv"))
        ).scalar_one_or_none()
        if existing_tracktv is not None:
            existing_tracktv.role = "admin"
            existing_tracktv.is_active = True
            if not existing_tracktv.password_hash:
                existing_tracktv.password_hash = hash_secret("tracktv")
            await db.commit()
            return

        db.add(
            User(
                username="tracktv",
                display_name="TrackTV Admin",
                avatar_color="#F59E0B",
                password_hash=hash_secret("tracktv"),
                role="admin",
                is_active=True,
                spoiler_shield=True,
                preferred_country=settings.default_country,
                created_at=utcnow(),
            )
        )
        await db.commit()


def create_app(custom_settings: Settings | None = None, tmdb_transport=None) -> FastAPI:
    settings = custom_settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.resolved_config_dir.mkdir(parents=True, exist_ok=True)
        settings.resolved_cache_dir.mkdir(parents=True, exist_ok=True)
        settings.image_cache_dir.mkdir(parents=True, exist_ok=True)
        settings.imports_dir.mkdir(parents=True, exist_ok=True)
        await init_cache_schema(cache_engine)
        await _ensure_default_admin(settings)

        secret_key = get_or_create_secret_key(settings)
        tmdb_client = TMDBClient(settings=settings, transport=tmdb_transport)
        image_cache = ImageCacheService(settings=settings, tmdb_client=tmdb_client)
        media_service = MediaService(
            settings=settings,
            tmdb_client=tmdb_client,
            image_cache=image_cache,
            session_factory=AsyncSessionLocal,
            cache_session_factory=CacheSessionLocal,
        )
        tracking_service = TrackingService(media_service=media_service)
        hidden_title_service = HiddenTitleService()
        importer_service = ImporterService(
            settings=settings,
            media_service=media_service,
            session_factory=AsyncSessionLocal,
            cache_session_factory=CacheSessionLocal,
        )
        calendar_service = CalendarService(settings=settings)
        recommendation_service = RecommendationService(settings=settings, media_service=media_service)
        scrobble_service = ScrobbleService(media_service=media_service, tracking_service=tracking_service)

        app.state.settings = settings
        app.state.secret_key = secret_key
        app.state.tmdb_client = tmdb_client
        app.state.image_cache = image_cache
        app.state.media_service = media_service
        app.state.tracking_service = tracking_service
        app.state.hidden_title_service = hidden_title_service
        app.state.importer_service = importer_service
        app.state.calendar_service = calendar_service
        app.state.recommendation_service = recommendation_service
        app.state.scrobble_service = scrobble_service

        await importer_service.resume_pending_jobs()

        scheduler = AsyncIOScheduler(timezone=ZoneInfo(settings.tz))
        scheduler.add_job(
            run_imdb_bulk_sync,
            "cron",
            hour=3,
            minute=15,
            args=[settings, CacheSessionLocal],
            id="imdb_bulk_sync",
            replace_existing=True,
        )
        scheduler.add_job(
            run_returning_tv_changes_sync,
            "cron",
            hour=4,
            minute=0,
            args=[media_service, AsyncSessionLocal, CacheSessionLocal, calendar_service],
            id="tv_changes_sync",
            replace_existing=True,
        )

        async def _daily_episode_alerts():
            async with AsyncSessionLocal() as db, CacheSessionLocal() as cache_db:
                channels = (
                    await db.execute(
                        select(NotificationChannel).where(
                            NotificationChannel.is_active.is_(True),
                            NotificationChannel.notify_episodes.is_(True),
                        )
                    )
                ).scalars().all()
                by_user: dict[int, list[NotificationChannel]] = {}
                for ch in channels:
                    by_user.setdefault(ch.user_id, []).append(ch)
                for uid, user_channels in by_user.items():
                    cal = await calendar_service.get_calendar(db, cache_db, uid)
                    todays = [ev for ev in cal.events if ev.days_until == 0]
                    if not todays:
                        continue
                    summary = ", ".join(
                        f"{ev.title} S{ev.season_number:02d}E{ev.episode_number:02d}"
                        if ev.event_type == "episode"
                        else ev.title
                        for ev in todays[:5]
                    )
                    for ch in user_channels:
                        try:
                            await calendar_service.send_channel_notification(
                                db, ch, "TrackTV: Airing Today", summary
                            )
                        except Exception:
                            pass

        scheduler.add_job(
            _daily_episode_alerts,
            "cron",
            hour=8,
            minute=0,
            id="daily_episode_alerts",
            replace_existing=True,
        )
        scheduler.start()
        app.state.scheduler = scheduler

        startup_imdb_task = asyncio.create_task(
            maybe_sync_imdb_on_startup(settings, CacheSessionLocal)
        )

        yield

        startup_imdb_task.cancel()
        try:
            await startup_imdb_task
        except asyncio.CancelledError:
            pass
        scheduler.shutdown(wait=False)
        await tmdb_client.close()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=800)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(media.router)
    app.include_router(tracking.router)
    app.include_router(hidden.router)
    app.include_router(phase3.router)
    app.include_router(phase4.router)
    app.include_router(phase5.router)
    app.include_router(images.router)

    # Serve compiled Vite static bundle in single-container production
    static_dir = settings.static_dir
    if not static_dir.exists():
        alt = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if alt.exists():
            static_dir = alt

    assets_dir = static_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    index_file = static_dir / "index.html"
    if index_file.exists():

        @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                headers = (
                    {"Cache-Control": "public, max-age=86400"}
                    if full_path.startswith(("icons/", "logo.png", "favicon"))
                    else None
                )
                return FileResponse(candidate, headers=headers)
            return FileResponse(index_file, headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
