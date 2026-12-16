from collections.abc import AsyncGenerator
from pathlib import Path

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db.models import CacheBase


def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
    """Apply Pi 4 friendly WAL and durability pragmas on every SQLite connection."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.execute("PRAGMA foreign_keys=ON;")
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.execute("PRAGMA cache_size=-16000;")
    cursor.execute("PRAGMA temp_store=MEMORY;")
    cursor.close()


def create_engine_for_path(db_path: Path) -> AsyncEngine:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_path}",
        echo=False,
        future=True,
        connect_args={"timeout": 15},
    )
    event.listen(engine.sync_engine, "connect", _configure_sqlite_connection)
    return engine


async def init_cache_schema(target_engine: AsyncEngine) -> None:
    """Create disposable cache tables and FTS5 index inside cache.db idempotently."""
    async with target_engine.begin() as conn:
        await conn.run_sync(CacheBase.metadata.create_all)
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
engine: AsyncEngine = create_engine_for_path(settings.db_path)
cache_engine: AsyncEngine = create_engine_for_path(settings.cache_db_path)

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


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


async def get_cache_db() -> AsyncGenerator[AsyncSession, None]:
    async with CacheSessionLocal() as session:
        yield session
