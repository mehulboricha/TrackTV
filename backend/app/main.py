import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, RedirectResponse, Response
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db.models import NotificationChannel, User, utcnow
from app.db.session import (
    AsyncSessionLocal,
    CacheSessionLocal,
    cache_engine,
    checkpoint_wal,
    engine,
    init_cache_schema,
)
from app.routers import (
    admin,
    auth,
    calendar,
    certs,
    health,
    hidden,
    images,
    importers,
    integrations,
    media,
    recommendations,
    scrobble,
    stats,
    tracking,
)
from app.routers.auth import get_backups_enabled_flag
from app.services.auth import get_or_create_secret_key, hash_secret
from app.services.backup_service import create_rolling_backup_async
from app.services.cert_service import maybe_renew_leaf_cert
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
    """Seed initial admin only when ADMIN_INITIAL_PASSWORD is provided on a fresh DB."""
    initial_pw = settings.admin_initial_password.strip()
    if not initial_pw:
        return

    async with AsyncSessionLocal() as db:
        any_user = (await db.execute(select(User.id).limit(1))).scalar_one_or_none()
        if any_user is not None:
            return

        db.add(
            User(
                username="tracktv",
                display_name="TrackTV Admin",
                avatar_color="#F59E0B",
                password_hash=hash_secret(initial_pw),
                role="admin",
                is_active=True,
                spoiler_shield=True,
                preferred_country=settings.default_country,
                token_version=1,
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
        async with AsyncSessionLocal() as db:
            await auth.apply_runtime_settings_from_db(db, settings)

        secret_key = get_or_create_secret_key(settings)
        tmdb_client = TMDBClient(settings=settings, transport=tmdb_transport)
        image_cache = ImageCacheService(
            settings=settings,
            tmdb_client=tmdb_client,
            cache_session_factory=CacheSessionLocal,
        )
        async with CacheSessionLocal() as cache_db:
            await image_cache.ensure_image_quality_epoch(cache_db)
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

        async def _scheduled_cache_gc():
            async with AsyncSessionLocal() as db, CacheSessionLocal() as cache_db:
                await image_cache.run_cache_gc(cache_db, db=db)

        scheduler.add_job(
            _scheduled_cache_gc,
            "cron",
            hour=2,
            minute=30,
            id="cache_gc",
            replace_existing=True,
        )
        async def _scheduled_rolling_backup():
            async with AsyncSessionLocal() as db:
                if not await get_backups_enabled_flag(db):
                    return
            await create_rolling_backup_async(settings)

        scheduler.add_job(
            _scheduled_rolling_backup,
            "cron",
            hour=3,
            minute=45,
            id="rolling_backup",
            replace_existing=True,
        )

        async def _cert_auto_renew():
            if maybe_renew_leaf_cert(settings.certs_dir):
                mgr = getattr(app.state, "https_manager", None)
                if mgr is not None:
                    await mgr.start_or_reload()

        scheduler.add_job(
            _cert_auto_renew,
            "cron",
            hour=4,
            minute=30,
            id="cert_auto_renew",
            replace_existing=True,
        )
        scheduler.start()
        app.state.scheduler = scheduler

        startup_imdb_task = asyncio.create_task(
            maybe_sync_imdb_on_startup(settings, CacheSessionLocal)
        )

        async def _warmup_rec_pool() -> None:
            try:
                await asyncio.sleep(2.0)
                async with CacheSessionLocal() as cdb:
                    await recommendation_service._get_compact_candidates(cdb)
            except asyncio.CancelledError:
                raise
            except Exception:
                pass

        startup_warmup_task = asyncio.create_task(_warmup_rec_pool())

        yield

        startup_warmup_task.cancel()
        startup_imdb_task.cancel()
        for t in (startup_warmup_task, startup_imdb_task):
            try:
                await t
            except asyncio.CancelledError:
                pass
        scheduler.shutdown(wait=False)
        await tmdb_client.close()
        await checkpoint_wal(engine)
        await checkpoint_wal(cache_engine)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(GZipMiddleware, minimum_size=800, compresslevel=4)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        if settings.https_only and request.url.path not in (
            "/api/health",
            "/api/certs/ca.crt",
            "/api/certs/tracktv-ca.mobileconfig",
        ):
            proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip().lower()
            if proto != "https" and (settings.certs_dir / "server.crt").exists():
                raw_host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost").split(",")[0].strip()
                if raw_host.startswith("["):
                    hostname = raw_host.split("]")[0] + "]"
                else:
                    hostname = raw_host.split(":")[0]
                port_part = "" if settings.https_port == 443 else f":{settings.https_port}"
                query = f"?{request.url.query}" if request.url.query else ""
                return RedirectResponse(url=f"https://{hostname}{port_part}{request.url.path}{query}", status_code=307)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        return response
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
    app.include_router(certs.router)
    app.include_router(media.router)
    app.include_router(tracking.router)
    app.include_router(hidden.router)
    app.include_router(importers.router)
    app.include_router(calendar.router)
    app.include_router(stats.router)
    app.include_router(recommendations.router)
    app.include_router(scrobble.router)
    app.include_router(integrations.router)
    app.include_router(images.router)

    # Serve compiled Vite static bundle in single-container production
    static_dir = settings.static_dir
    if not static_dir.exists():
        alt = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if alt.exists():
            static_dir = alt

    assets_dir = static_dir / "assets"
    if assets_dir.exists():

        @app.get("/assets/{file_path:path}", include_in_schema=False)
        async def serve_precompressed_asset(file_path: str, request: Request):
            target = (assets_dir / file_path).resolve()
            if assets_dir.resolve() not in target.parents or not target.is_file():
                raise HTTPException(status_code=404, detail="Asset not found")
            headers = {"Cache-Control": "public, max-age=31536000, immutable"}
            accept_enc = request.headers.get("accept-encoding", "")
            gz_target = Path(f"{target}.gz")
            if "gzip" in accept_enc and gz_target.is_file():
                import mimetypes

                ctype, _ = mimetypes.guess_type(str(target))
                return FileResponse(
                    gz_target,
                    media_type=ctype or "application/octet-stream",
                    headers={**headers, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
                )
            return FileResponse(target, headers=headers)

    index_file = static_dir / "index.html"
    if index_file.exists():
        import gzip

        index_raw = index_file.read_bytes()
        index_gz = gzip.compress(index_raw, compresslevel=6)
        manifest_file = static_dir / "manifest.webmanifest"
        manifest_raw = manifest_file.read_bytes() if manifest_file.is_file() else None

        @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def serve_spa(full_path: str, request: Request):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            if full_path == "manifest.webmanifest" and manifest_raw is not None:
                return Response(
                    content=manifest_raw,
                    media_type="application/manifest+json",
                    headers={"Cache-Control": "public, max-age=86400"},
                )
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                headers = (
                    {"Cache-Control": "public, max-age=86400"}
                    if full_path.startswith(("icons/", "logo.png", "favicon"))
                    else None
                )
                return FileResponse(candidate, headers=headers)
            if "gzip" in request.headers.get("accept-encoding", ""):
                return Response(
                    content=index_gz,
                    media_type="text/html; charset=utf-8",
                    headers={"Cache-Control": "no-cache", "Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
                )
            return Response(content=index_raw, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
