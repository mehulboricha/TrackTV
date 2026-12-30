import asyncio
from datetime import datetime, timezone
import gzip
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.config import Settings
from app.services.user_cache import clear_all_user_cache
from app.db.models import (
    CustomList,
    CustomListItem,
    EpisodeLog,
    RewatchCycle,
    User,
    UserLibrary,
    utcnow,
)


async def export_user_json_backup(db: AsyncSession, user: User) -> dict:
    libs = (
        await db.execute(select(UserLibrary).where(UserLibrary.user_id == user.id))
    ).scalars().all()
    logs = (
        await db.execute(select(EpisodeLog).where(EpisodeLog.user_id == user.id))
    ).scalars().all()
    cycles = (
        await db.execute(select(RewatchCycle).where(RewatchCycle.user_id == user.id))
    ).scalars().all()
    lists = (
        await db.execute(select(CustomList).where(CustomList.user_id == user.id))
    ).scalars().all()

    list_payload = []
    for lst in lists:
        items = (
            await db.execute(select(CustomListItem).where(CustomListItem.list_id == lst.id))
        ).scalars().all()
        list_payload.append(
            {
                "name": lst.name,
                "description": lst.description,
                "created_at": lst.created_at.isoformat(),
                "items": [
                    {
                        "tmdb_id": it.tmdb_id,
                        "media_type": it.media_type,
                        "position": it.position,
                    }
                    for it in items
                ],
            }
        )

    return {
        "tracktv_backup_version": 1,
        "exported_at": utcnow().isoformat(),
        "user": {
            "username": user.username,
            "display_name": user.display_name,
            "preferred_country": user.preferred_country,
        },
        "library": [
            {
                "tmdb_id": r.tmdb_id,
                "media_type": r.media_type,
                "imdb_id": r.imdb_id,
                "tvdb_id": r.tvdb_id,
                "title": r.title,
                "poster_path": r.poster_path,
                "status": r.status,
                "rating": r.rating,
                "reaction_tag": r.reaction_tag,
                "rewatch_count": r.rewatch_count,
                "current_rewatch": r.current_rewatch,
                "notes": r.notes,
                "added_at": r.added_at.isoformat(),
            }
            for r in libs
        ],
        "episode_logs": [
            {
                "tmdb_id": e.tmdb_id,
                "season_number": e.season_number,
                "episode_number": e.episode_number,
                "watched_at": e.watched_at.isoformat() if e.watched_at else None,
                "rewatch_number": e.rewatch_number,
                "rating": e.rating,
                "reaction_tag": e.reaction_tag,
                "favorite_character": e.favorite_character,
                "notes": e.notes,
            }
            for e in logs
        ],
        "rewatch_cycles": [
            {
                "tmdb_id": c.tmdb_id,
                "media_type": c.media_type,
                "cycle_number": c.cycle_number,
                "started_at": c.started_at.isoformat(),
                "completed_at": c.completed_at.isoformat() if c.completed_at else None,
                "rating": c.rating,
                "notes": c.notes,
            }
            for c in cycles
        ],
        "custom_lists": list_payload,
    }


def create_sqlite_snapshot(settings: Settings) -> Path:
    """Create an online WAL-consistent SQLite backup snapshot in /tmp."""
    with tempfile.NamedTemporaryFile(prefix="tracktv-backup-", suffix=".db", delete=False) as tf:
        tmp_file = Path(tf.name)
    src = sqlite3.connect(str(settings.db_path))
    dst = sqlite3.connect(str(tmp_file))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return tmp_file


async def create_sqlite_snapshot_async(settings: Settings) -> Path:
    return await asyncio.to_thread(create_sqlite_snapshot, settings)


def create_rolling_backup(settings: Settings, prefix: str = "tracktv-backup") -> dict[str, Any]:
    """Save a gzipped online SQLite snapshot into /data/config/backups and prune old ones."""
    backups_dir = settings.backups_dir
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = backups_dir / f"{prefix}-{stamp}.db.gz"
    snap = create_sqlite_snapshot(settings)
    tmp_gz = backups_dir / f".{target.name}.tmp"
    try:
        with snap.open("rb") as src_f, gzip.open(tmp_gz, "wb", compresslevel=6) as dst_f:
            shutil.copyfileobj(src_f, dst_f)
        tmp_gz.replace(target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    finally:
        snap.unlink(missing_ok=True)
        tmp_gz.unlink(missing_ok=True)

    if prefix == "tracktv-backup":
        regular = sorted(backups_dir.glob("tracktv-backup-*.db.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in regular[settings.backup_retention_count :]:
            old.unlink(missing_ok=True)
    elif prefix == "pre-restore":
        pre_snaps = sorted(backups_dir.glob("pre-restore-*.db.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in pre_snaps[5:]:
            old.unlink(missing_ok=True)

    st = target.stat()
    return {
        "filename": target.name,
        "size_bytes": st.st_size,
        "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
    }


async def create_rolling_backup_async(settings: Settings, prefix: str = "tracktv-backup") -> dict[str, Any]:
    return await asyncio.to_thread(create_rolling_backup, settings, prefix)


def list_backups(settings: Settings) -> list[dict[str, Any]]:
    backups_dir = settings.backups_dir
    if not backups_dir.exists():
        return []
    files = sorted(backups_dir.glob("*.db.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    out: list[dict[str, Any]] = []
    for p in files:
        st = p.stat()
        out.append(
            {
                "filename": p.name,
                "size_bytes": st.st_size,
                "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc),
            }
        )
    return out


def delete_backup(settings: Settings, filename: str) -> bool:
    """Delete a specific rolling backup file safely."""
    if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".db.gz"):
        raise ValueError("Invalid backup filename")
    target = settings.backups_dir / filename
    if not target.is_file():
        return False
    target.unlink()
    return True


async def restore_backup_async(settings: Settings, filename: str, target_engine: AsyncEngine) -> str:
    """Verify backup integrity, take a pre-restore safety snapshot, and restore tracktv.db."""
    if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".db.gz"):
        raise ValueError("Invalid backup filename")
    source = settings.backups_dir / filename
    if not source.exists():
        raise FileNotFoundError(f"Backup not found: {filename}")

    safety = await create_rolling_backup_async(settings, prefix="pre-restore")

    def _decompress_and_verify() -> Path:
        with tempfile.NamedTemporaryFile(
            dir=str(settings.resolved_config_dir), prefix=".restore-", suffix=".db", delete=False
        ) as tf:
            tmp_db = Path(tf.name)
        try:
            with gzip.open(source, "rb") as src_f, tmp_db.open("wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            conn = sqlite3.connect(str(tmp_db))
            try:
                res = conn.execute("PRAGMA integrity_check;").fetchone()
                if not res or res[0] != "ok":
                    raise ValueError("Backup failed SQLite integrity check")
            finally:
                conn.close()
            return tmp_db
        except Exception:
            tmp_db.unlink(missing_ok=True)
            raise

    tmp_db = await asyncio.to_thread(_decompress_and_verify)
    await target_engine.dispose()

    def _swap() -> None:
        for suffix in ("-wal", "-shm"):
            Path(f"{settings.db_path}{suffix}").unlink(missing_ok=True)
        tmp_db.replace(settings.db_path)

    await asyncio.to_thread(_swap)
    clear_all_user_cache()
    return safety["filename"]
