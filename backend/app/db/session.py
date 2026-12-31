from collections.abc import AsyncGenerator
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import detect_runtime_profile, get_settings
from app.db.models import CacheBase


def _make_sqlite_configurator(mmap_size: int, cache_size_kb: int = 16000, threads: int = 2):
    def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
        """Apply Pi 4 friendly WAL and durability pragmas on every SQLite connection."""
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.execute(f"PRAGMA cache_size=-{int(cache_size_kb)};")
        cursor.execute("PRAGMA temp_store=MEMORY;")
        cursor.execute(f"PRAGMA mmap_size={int(mmap_size)};")
        cursor.execute(f"PRAGMA threads={int(threads)};")
        cursor.close()

    return _configure_sqlite_connection


def create_engine_for_path(
    db_path: Path, mmap_size: int = 67_108_864, cache_size_kb: int = 16000, threads: int = 2
) -> AsyncEngine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}",
        echo=False,
        future=True,
        connect_args={"timeout": 15},
    )
    event.listen(engine.sync_engine, "connect", _make_sqlite_configurator(mmap_size, cache_size_kb, threads))
    return engine


async def init_cache_schema(target_engine: AsyncEngine) -> None:
    """Create disposable cache tables and FTS5 index inside cache.db idempotently."""
    async with target_engine.begin() as conn:
        await conn.run_sync(CacheBase.metadata.create_all)
        # Idempotently add last_accessed_at for existing cache.db instances
        cols = {row[1] for row in (await conn.execute(text("PRAGMA table_info(image_meta)"))).fetchall()}
        if "last_accessed_at" not in cols:
            await conn.execute(text("ALTER TABLE image_meta ADD COLUMN last_accessed_at DATETIME"))
            await conn.execute(text("UPDATE image_meta SET last_accessed_at = cached_at WHERE last_accessed_at IS NULL"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_image_meta_lru ON image_meta (last_accessed_at)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_image_meta_expires ON image_meta (expires_at)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_person_cache_expires ON person_cache (expires_at)"))
        await conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS media_fts USING fts5(
                    tmdb_id UNINDEXED,
                    media_type UNINDEXED,
                    title,
                    original_title,
                    overview,
                    genres,
                    year,
                    poster_path UNINDEXED,
                    vote_average UNINDEXED,
                    tokenize='unicode61'
                );
                """
            )
        )


settings = get_settings()
_runtime_profile = detect_runtime_profile()
_sqlite_threads = min(3, max(1, _runtime_profile["effective_cpus"]))
engine: AsyncEngine = create_engine_for_path(
    settings.db_path,
    mmap_size=_runtime_profile["sqlite_config_mmap_mb"] * 1024 * 1024,
    cache_size_kb=_runtime_profile["sqlite_config_cache_kb"],
    threads=_sqlite_threads,
)
cache_engine: AsyncEngine = create_engine_for_path(
    settings.cache_db_path,
    mmap_size=_runtime_profile["sqlite_cache_mmap_mb"] * 1024 * 1024,
    cache_size_kb=_runtime_profile["sqlite_cache_cache_kb"],
    threads=_sqlite_threads,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

CacheSessionLocal = async_sessionmaker(
    bind=cache_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def checkpoint_wal(target_engine: AsyncEngine) -> None:
    """Flush WAL frames cleanly on shutdown so SD-card state stays consistent."""
    try:
        async with target_engine.begin() as conn:
            await conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE);"))
    except Exception:
        pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_cache_db() -> AsyncGenerator[AsyncSession, None]:
    async with CacheSessionLocal() as session:
        yield session
