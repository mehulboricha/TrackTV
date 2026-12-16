from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db.models import User, utcnow
from app.db.session import AsyncSessionLocal
from app.routers import admin, auth, health, images, media, tracking
from app.services.auth import get_or_create_secret_key, hash_secret
from app.services.image_cache import ImageCacheService
from app.services.media_service import MediaService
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
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        settings.image_cache_dir.mkdir(parents=True, exist_ok=True)
        await _ensure_default_admin(settings)

        secret_key = get_or_create_secret_key(settings)
        tmdb_client = TMDBClient(settings=settings, transport=tmdb_transport)
        image_cache = ImageCacheService(settings=settings, tmdb_client=tmdb_client)
        media_service = MediaService(
            settings=settings,
            tmdb_client=tmdb_client,
            image_cache=image_cache,
            session_factory=AsyncSessionLocal,
        )
        tracking_service = TrackingService(media_service=media_service)

        app.state.settings = settings
        app.state.secret_key = secret_key
        app.state.tmdb_client = tmdb_client
        app.state.image_cache = image_cache
        app.state.media_service = media_service
        app.state.tracking_service = tracking_service

        yield

        await tmdb_client.close()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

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

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (static_dir / full_path).resolve()
            if full_path and candidate.is_file() and static_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()
