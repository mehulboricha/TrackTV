import json
import logging
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import HiddenTitle, MediaCache
from app.schemas.hidden import HiddenTitleResponse

logger = logging.getLogger(__name__)


class HiddenTitleService:
    """Per-user permanent dismissal list used by Discover and all Picks modes."""

    async def list_hidden(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int
    ) -> list[HiddenTitleResponse]:
        rows = (
            await db.execute(
                select(HiddenTitle).where(HiddenTitle.user_id == user_id).order_by(HiddenTitle.hidden_at.desc())
            )
        ).scalars().all()
        cached: dict[tuple[int, str], MediaCache] = {}
        if rows:
            cached_rows = (
                await cache_db.execute(
                    select(MediaCache).where(
                        MediaCache.tmdb_id.in_({r.tmdb_id for r in rows})
                    )
                )
            ).scalars().all()
            cached = {(r.tmdb_id, r.media_type): r for r in cached_rows}

        result: list[HiddenTitleResponse] = []
        for row in rows:
            title = row.title
            poster = row.poster_path
            year = None
            vote_average = 0.0
            mc = cached.get((row.tmdb_id, row.media_type))
            if mc:
                try:
                    payload = json.loads(mc.payload_json)
                    title = payload.get("title") or payload.get("name") or title
                    poster = payload.get("poster_path") or poster
                    rel = payload.get("release_date") or payload.get("first_air_date") or ""
                    year = rel[:4] if len(rel) >= 4 else None
                    vote_average = round(float(payload.get("vote_average") or 0.0), 1)
                except (json.JSONDecodeError, ValueError, TypeError):
                    pass
            result.append(
                HiddenTitleResponse(
                    id=row.id,
                    tmdb_id=row.tmdb_id,
                    media_type=row.media_type,  # type: ignore[arg-type]
                    title=title,
                    poster_path=poster,
                    year=year,
                    vote_average=vote_average,
                    hidden_at=row.hidden_at,
                )
            )
        return result

    async def hide(
        self,
        db: AsyncSession,
        user_id: int,
        tmdb_id: int,
        media_type: str,
        title: str,
        poster_path: Optional[str] = None,
    ) -> HiddenTitleResponse:
        existing = (
            await db.execute(
                select(HiddenTitle).where(
                    HiddenTitle.user_id == user_id,
                    HiddenTitle.tmdb_id == tmdb_id,
                    HiddenTitle.media_type == media_type,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = HiddenTitle(
                user_id=user_id,
                tmdb_id=tmdb_id,
                media_type=media_type,
                title=title[:255],
                poster_path=poster_path,
            )
            db.add(existing)
            await db.commit()
            await db.refresh(existing)
        return HiddenTitleResponse.model_validate(existing, from_attributes=True)

    async def unhide(self, db: AsyncSession, user_id: int, media_type: str, tmdb_id: int) -> bool:
        result = await db.execute(
            delete(HiddenTitle).where(
                HiddenTitle.user_id == user_id,
                HiddenTitle.tmdb_id == tmdb_id,
                HiddenTitle.media_type == media_type,
            )
        )
        await db.commit()
        return result.rowcount > 0

    async def hidden_keys(self, db: AsyncSession, user_id: int) -> set[tuple[int, str]]:
        rows = (
            await db.execute(
                select(HiddenTitle.tmdb_id, HiddenTitle.media_type).where(HiddenTitle.user_id == user_id)
            )
        ).all()
        return {(int(r[0]), str(r[1])) for r in rows}
