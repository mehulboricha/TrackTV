from pathlib import Path
import sqlite3
import tempfile

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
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
                "watched_at": e.watched_at.isoformat(),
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
    tmp_file = Path(tempfile.mktemp(prefix="tracktv-backup-", suffix=".db"))
    src = sqlite3.connect(str(settings.db_path))
    dst = sqlite3.connect(str(tmp_file))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return tmp_file
