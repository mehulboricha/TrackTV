import asyncio
from datetime import date, datetime
import json
import logging
from typing import Optional

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CustomList,
    CustomListItem,
    EpisodeLog,
    HouseholdNudge,
    MediaCache,
    RewatchCycle,
    SeasonCache,
    User,
    UserLibrary,
    WatchProvidersCache,
    ensure_utc,
    utcnow,
)
from app.schemas.media import MediaType
from app.schemas.tracking import (
    BulkSeasonWatchRequest,
    CustomListCreateRequest,
    CustomListDetailResponse,
    CustomListItemView,
    CustomListResponse,
    CustomListUpdateRequest,
    EpisodeLogResponse,
    EpisodeLogUpdateRequest,
    EpisodeWatchRequest,
    HouseholdNudgeCreateRequest,
    HouseholdNudgeResponse,
    MarkUpToHereRequest,
    RewatchCompleteRequest,
    RewatchCycleResponse,
    SeasonProgressSummary,
    ShowProgressResponse,
    SmartListRule,
    UpNextItem,
    UpNextQueueResponse,
    WaitingForSeasonItem,
)
from app.services.media_service import MediaService
from app.services.user_cache import get_user_cache, invalidate_user_cache, set_user_cache

logger = logging.getLogger(__name__)


def _fast_loads(raw: str | bytes) -> dict:
    return json.loads(raw)

ENDED_TV_STATUSES = frozenset({"Ended", "Canceled"})


def _resolve_watched_at(watched_at: Optional[datetime], undated: bool) -> Optional[datetime]:
    if undated:
        return None
    return ensure_utc(watched_at) or utcnow()


class TrackingService:
    """Manages Up Next queue, episode logs, bulk marking, rewatch cycles, and custom lists."""

    def __init__(self, media_service: MediaService) -> None:
        self.media_service = media_service

    async def _get_or_create_library_entry(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        media_type: MediaType,
        tmdb_id: int,
        default_status: str = "Watching",
    ) -> UserLibrary:
        stmt = select(UserLibrary).where(
            UserLibrary.user_id == user_id,
            UserLibrary.tmdb_id == tmdb_id,
            UserLibrary.media_type == media_type,
        )
        lib = (await db.execute(stmt)).scalar_one_or_none()
        if lib is not None:
            return lib

        cached = await cache_db.get(MediaCache, (tmdb_id, media_type))
        if cached is None and self.media_service.tmdb_client.settings.tmdb_configured:
            await self.media_service.get_media_detail(db, cache_db, media_type, tmdb_id, user_id=user_id)
            cached = await cache_db.get(MediaCache, (tmdb_id, media_type))

        title = "Untitled"
        poster_path = None
        if cached is not None:
            parsed = _fast_loads(cached.payload_json)
            title = parsed.get("title") or parsed.get("name") or title
            poster_path = parsed.get("poster_path")

        now = utcnow()
        lib = UserLibrary(
            user_id=user_id,
            tmdb_id=tmdb_id,
            media_type=media_type,
            imdb_id=cached.imdb_id if cached else None,
            tvdb_id=cached.tvdb_id if cached else None,
            title=title,
            poster_path=poster_path,
            status=default_status,
            added_at=now,
            updated_at=now,
        )
        db.add(lib)
        await db.flush()
        return lib

    async def _ensure_cycle(
        self, db: AsyncSession, user_id: int, media_type: MediaType, tmdb_id: int, cycle_number: int
    ) -> RewatchCycle:
        stmt = select(RewatchCycle).where(
            RewatchCycle.user_id == user_id,
            RewatchCycle.tmdb_id == tmdb_id,
            RewatchCycle.media_type == media_type,
            RewatchCycle.cycle_number == cycle_number,
        )
        cycle = (await db.execute(stmt)).scalar_one_or_none()
        if cycle is None:
            cycle = RewatchCycle(
                user_id=user_id,
                tmdb_id=tmdb_id,
                media_type=media_type,
                cycle_number=cycle_number,
                started_at=utcnow(),
            )
            db.add(cycle)
            await db.flush()
        return cycle

    async def _regular_seasons_from_cache(
        self, db: AsyncSession, cache_db: AsyncSession, tmdb_id: int
    ) -> tuple[Optional[dict], list[dict]]:
        mc = await cache_db.get(MediaCache, (tmdb_id, "tv"))
        if mc is None:
            if not self.media_service.tmdb_client.settings.tmdb_configured:
                return None, []
            await self.media_service.get_media_detail(db, cache_db, "tv", tmdb_id)
            mc = await cache_db.get(MediaCache, (tmdb_id, "tv"))
            if mc is None:
                return None, []

        payload = _fast_loads(mc.payload_json)
        seasons = [
            s
            for s in (payload.get("seasons") or [])
            if isinstance(s, dict) and int(s.get("season_number") or 0) >= 1 and int(s.get("episode_count") or 0) > 0
        ]
        seasons.sort(key=lambda s: int(s["season_number"]))
        return payload, seasons

    async def _season_episodes(
        self, db: AsyncSession, cache_db: AsyncSession, tmdb_id: int, season_number: int, fallback_count: int = 0
    ) -> list[dict]:
        sc = await cache_db.get(SeasonCache, (tmdb_id, season_number))
        if sc is None and self.media_service.tmdb_client.settings.tmdb_configured:
            try:
                await self.media_service.get_season_detail(db, cache_db, tmdb_id, season_number)
                sc = await cache_db.get(SeasonCache, (tmdb_id, season_number))
            except Exception as exc:
                logger.debug("Season %s/%s fetch skipped: %s", tmdb_id, season_number, exc)

        if sc is not None:
            parsed = _fast_loads(sc.payload_json)
            eps = parsed.get("episodes") or []
            if eps:
                return sorted(eps, key=lambda e: int(e.get("episode_number") or 0))

        return [
            {
                "episode_number": idx,
                "season_number": season_number,
                "name": f"Episode {idx}",
                "overview": "",
                "air_date": None,
                "runtime": None,
                "still_path": None,
            }
            for idx in range(1, fallback_count + 1)
        ]

    async def can_tv_be_completed(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        tmdb_id: int,
        rewatch_number: int = 0,
    ) -> tuple[bool, Optional[str]]:
        """Check whether a TV series has Ended/Canceled and all regular seasons (>=1) are watched."""
        payload, seasons = await self._regular_seasons_from_cache(db, cache_db, tmdb_id)
        if not payload or not seasons:
            return False, "Season metadata is not available yet for this series."

        show_status = str(payload.get("status") or "").strip()
        if show_status not in ENDED_TV_STATUSES:
            label = show_status or "Ongoing"
            return (
                False,
                f"Only Ended or Canceled series can be marked Completed (current status: {label}).",
            )

        logs = (
            await db.execute(
                select(EpisodeLog.season_number, EpisodeLog.episode_number).where(
                    EpisodeLog.user_id == user_id,
                    EpisodeLog.tmdb_id == tmdb_id,
                    EpisodeLog.rewatch_number == rewatch_number,
                    EpisodeLog.season_number >= 1,
                )
            )
        ).all()
        watched_by_season: dict[int, set[int]] = {}
        for sn, ep_n in logs:
            watched_by_season.setdefault(int(sn), set()).add(int(ep_n))

        incomplete_seasons: list[str] = []
        remaining_eps = 0
        for s in seasons:
            s_num = int(s["season_number"])
            s_total = int(s.get("episode_count") or 0)
            s_watched = len(watched_by_season.get(s_num, set()))
            if s_watched < s_total:
                incomplete_seasons.append(f"S{s_num}")
                remaining_eps += s_total - s_watched

        if incomplete_seasons:
            preview = ", ".join(incomplete_seasons[:4])
            if len(incomplete_seasons) > 4:
                preview += f" (+{len(incomplete_seasons) - 4} more)"
            return (
                False,
                f"Mark all regular seasons as watched first ({remaining_eps} episodes left in {preview}).",
            )
        return True, None

    async def _reconcile_tv_completion(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        lib: UserLibrary,
        promote_to_watching: bool = True,
    ) -> None:
        can_complete, _ = await self.can_tv_be_completed(
            db, cache_db, lib.user_id, lib.tmdb_id, lib.current_rewatch
        )
        if can_complete:
            lib.status = "Completed"
            lib.rewatch_count = max(lib.rewatch_count, lib.current_rewatch)
            cycle = await self._ensure_cycle(db, lib.user_id, "tv", lib.tmdb_id, lib.current_rewatch)
            if cycle.completed_at is None:
                cycle.completed_at = utcnow()
        elif promote_to_watching and lib.status in ("Plan to Watch", "On Hold", "Dropped", "Completed"):
            lib.status = "Watching"
        elif lib.status == "Completed":
            lib.status = "Watching"
        lib.updated_at = utcnow()

    async def get_show_progress(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, tmdb_id: int
    ) -> ShowProgressResponse:
        lib = (
            await db.execute(
                select(UserLibrary).where(
                    UserLibrary.user_id == user_id,
                    UserLibrary.tmdb_id == tmdb_id,
                    UserLibrary.media_type == "tv",
                )
            )
        ).scalar_one_or_none()

        current_rewatch = lib.current_rewatch if lib else 0
        rewatch_count = lib.rewatch_count if lib else 0

        logs = (
            await db.execute(
                select(EpisodeLog)
                .where(
                    EpisodeLog.user_id == user_id,
                    EpisodeLog.tmdb_id == tmdb_id,
                    EpisodeLog.rewatch_number == current_rewatch,
                )
                .order_by(EpisodeLog.season_number.asc(), EpisodeLog.episode_number.asc())
            )
        ).scalars().all()

        cycles = (
            await db.execute(
                select(RewatchCycle)
                .where(
                    RewatchCycle.user_id == user_id,
                    RewatchCycle.tmdb_id == tmdb_id,
                    RewatchCycle.media_type == "tv",
                )
                .order_by(RewatchCycle.cycle_number.desc())
            )
        ).scalars().all()

        _, seasons = await self._regular_seasons_from_cache(db, cache_db, tmdb_id)
        watched_by_season: dict[int, int] = {}
        watched_regular = 0
        for log in logs:
            watched_by_season[log.season_number] = watched_by_season.get(log.season_number, 0) + 1
            if log.season_number >= 1:
                watched_regular += 1

        season_progress = [
            SeasonProgressSummary(
                season_number=int(s["season_number"]),
                watched_count=watched_by_season.get(int(s["season_number"]), 0),
                episode_count=int(s.get("episode_count") or 0),
            )
            for s in seasons
        ]
        total_regular = sum(sp.episode_count for sp in season_progress)

        return ShowProgressResponse(
            tmdb_id=tmdb_id,
            current_rewatch=current_rewatch,
            rewatch_count=rewatch_count,
            watched_episodes=[EpisodeLogResponse.model_validate(l, from_attributes=True) for l in logs],
            season_progress=season_progress,
            rewatch_cycles=[RewatchCycleResponse.model_validate(c, from_attributes=True) for c in cycles],
            total_regular_episodes=total_regular,
            watched_regular_count=watched_regular,
        )

    async def watch_episode(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, req: EpisodeWatchRequest
    ) -> ShowProgressResponse:
        lib = await self._get_or_create_library_entry(db, cache_db, user_id, "tv", req.tmdb_id, default_status="Watching")
        rewatch_num = req.rewatch_number if req.rewatch_number is not None else lib.current_rewatch
        await self._ensure_cycle(db, user_id, "tv", req.tmdb_id, rewatch_num)

        stmt = select(EpisodeLog).where(
            EpisodeLog.user_id == user_id,
            EpisodeLog.tmdb_id == req.tmdb_id,
            EpisodeLog.season_number == req.season_number,
            EpisodeLog.episode_number == req.episode_number,
            EpisodeLog.rewatch_number == rewatch_num,
        )
        log = (await db.execute(stmt)).scalar_one_or_none()
        if log is None:
            log = EpisodeLog(
                user_id=user_id,
                tmdb_id=req.tmdb_id,
                season_number=req.season_number,
                episode_number=req.episode_number,
                watched_at=_resolve_watched_at(req.watched_at, req.undated),
                rewatch_number=rewatch_num,
                rating=req.rating,
                reaction_tag=req.reaction_tag,
                favorite_character=req.favorite_character,
                notes=req.notes,
            )
            db.add(log)
        else:
            if req.undated:
                log.watched_at = None
            elif req.watched_at is not None:
                log.watched_at = ensure_utc(req.watched_at)
            if req.rating is not None:
                log.rating = req.rating
            if req.reaction_tag is not None:
                log.reaction_tag = req.reaction_tag
            if req.favorite_character is not None:
                log.favorite_character = req.favorite_character
            if req.notes is not None:
                log.notes = req.notes

        await db.flush()
        await self._reconcile_tv_completion(db, cache_db, lib)

        # F4: Copy watch mark (never ratings/notes) to co-watching household members
        co_ids = {int(uid) for uid in (req.watched_with_user_ids or []) if int(uid) != user_id}
        if co_ids:
            active_co = (
                await db.execute(select(User.id).where(User.id.in_(co_ids), User.is_active.is_(True)))
            ).scalars().all()
            for co_uid in active_co:
                co_lib = await self._get_or_create_library_entry(db, cache_db, co_uid, "tv", req.tmdb_id, default_status="Watching")
                co_rw = co_lib.current_rewatch
                co_existing = (
                    await db.execute(
                        select(EpisodeLog).where(
                            EpisodeLog.user_id == co_uid,
                            EpisodeLog.tmdb_id == req.tmdb_id,
                            EpisodeLog.season_number == req.season_number,
                            EpisodeLog.episode_number == req.episode_number,
                            EpisodeLog.rewatch_number == co_rw,
                        )
                    )
                ).scalar_one_or_none()
                if co_existing is None:
                    db.add(
                        EpisodeLog(
                            user_id=co_uid,
                            tmdb_id=req.tmdb_id,
                            season_number=req.season_number,
                            episode_number=req.episode_number,
                            watched_at=_resolve_watched_at(req.watched_at, req.undated),
                            rewatch_number=co_rw,
                        )
                    )
                await self._reconcile_tv_completion(db, cache_db, co_lib)
                invalidate_user_cache(co_uid)

        await db.commit()
        invalidate_user_cache(user_id)
        return await self.get_show_progress(db, cache_db, user_id, req.tmdb_id)

    async def unwatch_episode(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        tmdb_id: int,
        season_number: int,
        episode_number: int,
    ) -> ShowProgressResponse:
        lib = (
            await db.execute(
                select(UserLibrary).where(
                    UserLibrary.user_id == user_id,
                    UserLibrary.tmdb_id == tmdb_id,
                    UserLibrary.media_type == "tv",
                )
            )
        ).scalar_one_or_none()
        rewatch_num = lib.current_rewatch if lib else 0

        await db.execute(
            delete(EpisodeLog).where(
                EpisodeLog.user_id == user_id,
                EpisodeLog.tmdb_id == tmdb_id,
                EpisodeLog.season_number == season_number,
                EpisodeLog.episode_number == episode_number,
                EpisodeLog.rewatch_number == rewatch_num,
            )
        )
        if lib is not None:
            await self._reconcile_tv_completion(db, cache_db, lib, promote_to_watching=False)
        await db.commit()
        invalidate_user_cache(user_id)
        return await self.get_show_progress(db, cache_db, user_id, tmdb_id)

    async def update_episode_log(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, req: EpisodeLogUpdateRequest
    ) -> EpisodeLogResponse:
        lib = await self._get_or_create_library_entry(db, cache_db, user_id, "tv", req.tmdb_id, default_status="Watching")
        rewatch_num = req.rewatch_number if req.rewatch_number is not None else lib.current_rewatch
        await self._ensure_cycle(db, user_id, "tv", req.tmdb_id, rewatch_num)

        stmt = select(EpisodeLog).where(
            EpisodeLog.user_id == user_id,
            EpisodeLog.tmdb_id == req.tmdb_id,
            EpisodeLog.season_number == req.season_number,
            EpisodeLog.episode_number == req.episode_number,
            EpisodeLog.rewatch_number == rewatch_num,
        )
        log = (await db.execute(stmt)).scalar_one_or_none()
        if log is None:
            log = EpisodeLog(
                user_id=user_id,
                tmdb_id=req.tmdb_id,
                season_number=req.season_number,
                episode_number=req.episode_number,
                watched_at=None if req.clear_watched_at else (ensure_utc(req.watched_at) or utcnow()),
                rewatch_number=rewatch_num,
            )
            db.add(log)
        elif req.clear_watched_at:
            log.watched_at = None
        elif req.watched_at is not None:
            log.watched_at = ensure_utc(req.watched_at)

        if req.clear_rating:
            log.rating = None
        elif req.rating is not None:
            log.rating = req.rating

        if req.clear_reaction:
            log.reaction_tag = None
        elif req.reaction_tag is not None:
            log.reaction_tag = req.reaction_tag

        if req.favorite_character is not None:
            log.favorite_character = req.favorite_character.strip() or None
        if req.notes is not None:
            log.notes = req.notes.strip() or None

        await db.flush()
        await self._reconcile_tv_completion(db, cache_db, lib)
        await db.commit()
        invalidate_user_cache(user_id)
        await db.refresh(log)
        return EpisodeLogResponse.model_validate(log, from_attributes=True)

    async def mark_season(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, req: BulkSeasonWatchRequest
    ) -> ShowProgressResponse:
        lib = await self._get_or_create_library_entry(db, cache_db, user_id, "tv", req.tmdb_id, default_status="Watching")
        rewatch_num = lib.current_rewatch
        await self._ensure_cycle(db, user_id, "tv", req.tmdb_id, rewatch_num)

        if not req.watched:
            await db.execute(
                delete(EpisodeLog).where(
                    EpisodeLog.user_id == user_id,
                    EpisodeLog.tmdb_id == req.tmdb_id,
                    EpisodeLog.season_number == req.season_number,
                    EpisodeLog.rewatch_number == rewatch_num,
                )
            )
            await self._reconcile_tv_completion(db, cache_db, lib, promote_to_watching=False)
            await db.commit()
            return await self.get_show_progress(db, cache_db, user_id, req.tmdb_id)

        _, seasons = await self._regular_seasons_from_cache(db, cache_db, req.tmdb_id)
        season_meta = next((s for s in seasons if int(s["season_number"]) == req.season_number), None)
        fallback_count = int(season_meta.get("episode_count") or 0) if season_meta else 0
        episodes = await self._season_episodes(db, cache_db, req.tmdb_id, req.season_number, fallback_count)

        existing_eps = set(
            (
                await db.execute(
                    select(EpisodeLog.episode_number).where(
                        EpisodeLog.user_id == user_id,
                        EpisodeLog.tmdb_id == req.tmdb_id,
                        EpisodeLog.season_number == req.season_number,
                        EpisodeLog.rewatch_number == rewatch_num,
                    )
                )
            ).scalars().all()
        )
        watched_ts = _resolve_watched_at(req.watched_at, req.undated)
        for ep in episodes:
            ep_num = int(ep["episode_number"])
            if ep_num not in existing_eps:
                db.add(
                    EpisodeLog(
                        user_id=user_id,
                        tmdb_id=req.tmdb_id,
                        season_number=req.season_number,
                        episode_number=ep_num,
                        watched_at=watched_ts,
                        rewatch_number=rewatch_num,
                    )
                )

        await db.flush()
        await self._reconcile_tv_completion(db, cache_db, lib)
        await db.commit()
        invalidate_user_cache(user_id)
        return await self.get_show_progress(db, cache_db, user_id, req.tmdb_id)

    async def mark_up_to_here(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, req: MarkUpToHereRequest
    ) -> ShowProgressResponse:
        lib = await self._get_or_create_library_entry(db, cache_db, user_id, "tv", req.tmdb_id, default_status="Watching")
        rewatch_num = lib.current_rewatch
        await self._ensure_cycle(db, user_id, "tv", req.tmdb_id, rewatch_num)

        _, seasons = await self._regular_seasons_from_cache(db, cache_db, req.tmdb_id)
        existing_rows = (
            await db.execute(
                select(EpisodeLog.season_number, EpisodeLog.episode_number).where(
                    EpisodeLog.user_id == user_id,
                    EpisodeLog.tmdb_id == req.tmdb_id,
                    EpisodeLog.rewatch_number == rewatch_num,
                )
            )
        ).all()
        existing_set = {(r[0], r[1]) for r in existing_rows}
        watched_ts = _resolve_watched_at(req.watched_at, req.undated)

        for s in seasons:
            s_num = int(s["season_number"])
            if s_num > req.season_number:
                break
            fallback_count = int(s.get("episode_count") or 0)
            episodes = await self._season_episodes(db, cache_db, req.tmdb_id, s_num, fallback_count)
            for ep in episodes:
                ep_num = int(ep["episode_number"])
                if req.episode_number is not None and s_num == req.season_number and ep_num > req.episode_number:
                    continue
                if (s_num, ep_num) not in existing_set:
                    existing_set.add((s_num, ep_num))
                    db.add(
                        EpisodeLog(
                            user_id=user_id,
                            tmdb_id=req.tmdb_id,
                            season_number=s_num,
                            episode_number=ep_num,
                            watched_at=watched_ts,
                            rewatch_number=rewatch_num,
                        )
                    )

        await db.flush()
        await self._reconcile_tv_completion(db, cache_db, lib)
        await db.commit()
        invalidate_user_cache(user_id)
        return await self.get_show_progress(db, cache_db, user_id, req.tmdb_id)

    async def start_rewatch(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, media_type: MediaType, tmdb_id: int
    ) -> list[RewatchCycleResponse]:
        lib = await self._get_or_create_library_entry(db, cache_db, user_id, media_type, tmdb_id, default_status="Watching")
        # Ensure cycle 0 exists if user had previously watched without an explicit cycle row
        await self._ensure_cycle(db, user_id, media_type, tmdb_id, lib.current_rewatch)
        lib.current_rewatch += 1
        lib.status = "Watching"
        lib.updated_at = utcnow()
        await self._ensure_cycle(db, user_id, media_type, tmdb_id, lib.current_rewatch)
        await db.commit()
        invalidate_user_cache(user_id)
        return await self.list_cycles(db, user_id, media_type, tmdb_id)

    async def complete_watch_cycle(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        media_type: MediaType,
        tmdb_id: int,
        req: RewatchCompleteRequest,
    ) -> list[RewatchCycleResponse]:
        if media_type == "tv":
            stmt = select(UserLibrary).where(
                UserLibrary.user_id == user_id,
                UserLibrary.tmdb_id == tmdb_id,
                UserLibrary.media_type == media_type,
            )
            existing = (await db.execute(stmt)).scalar_one_or_none()
            rewatch_num = existing.current_rewatch if existing else 0
            ok, reason = await self.can_tv_be_completed(db, cache_db, user_id, tmdb_id, rewatch_num)
            if not ok:
                raise ValueError(reason or "Series cannot be marked Completed yet.")

        lib = await self._get_or_create_library_entry(
            db, cache_db, user_id, media_type, tmdb_id, default_status="Completed"
        )
        cycle = await self._ensure_cycle(db, user_id, media_type, tmdb_id, lib.current_rewatch)
        cycle.completed_at = utcnow()
        if req.rating is not None:
            cycle.rating = req.rating
            lib.rating = req.rating
        if req.notes is not None:
            cycle.notes = req.notes
        lib.status = "Completed"
        lib.rewatch_count = max(lib.rewatch_count, lib.current_rewatch)
        lib.updated_at = utcnow()

        co_ids = {int(uid) for uid in (req.watched_with_user_ids or []) if int(uid) != user_id}
        if co_ids and media_type == "movie":
            active_co = (
                await db.execute(select(User.id).where(User.id.in_(co_ids), User.is_active.is_(True)))
            ).scalars().all()
            for co_uid in active_co:
                co_lib = await self._get_or_create_library_entry(db, cache_db, co_uid, "movie", tmdb_id, default_status="Completed")
                co_cycle = await self._ensure_cycle(db, co_uid, "movie", tmdb_id, co_lib.current_rewatch)
                co_cycle.completed_at = utcnow()
                co_lib.status = "Completed"
                co_lib.rewatch_count = max(co_lib.rewatch_count, co_lib.current_rewatch)
                co_lib.updated_at = utcnow()
                invalidate_user_cache(co_uid)

        await db.commit()
        invalidate_user_cache(user_id)
        return await self.list_cycles(db, user_id, media_type, tmdb_id)

    async def list_cycles(
        self, db: AsyncSession, user_id: int, media_type: MediaType, tmdb_id: int
    ) -> list[RewatchCycleResponse]:
        cycles = (
            await db.execute(
                select(RewatchCycle)
                .where(
                    RewatchCycle.user_id == user_id,
                    RewatchCycle.tmdb_id == tmdb_id,
                    RewatchCycle.media_type == media_type,
                )
                .order_by(RewatchCycle.cycle_number.desc())
            )
        ).scalars().all()
        return [RewatchCycleResponse.model_validate(c, from_attributes=True) for c in cycles]

    async def get_up_next_queue(
        self, db: AsyncSession, cache_db: AsyncSession, user: User
    ) -> UpNextQueueResponse:
        cache_key = f"s:{int(user.spoiler_shield)}"
        cached = get_user_cache("up_next", user.id, cache_key, ttl_seconds=120.0)
        if cached is not None:
            return cached[0]

        libs = (
            await db.execute(
                select(UserLibrary)
                .where(
                    UserLibrary.user_id == user.id,
                    UserLibrary.media_type == "tv",
                    UserLibrary.status == "Watching",
                )
                .order_by(UserLibrary.updated_at.desc())
            )
        ).scalars().all()

        today = date.today()
        today_iso = today.isoformat()
        items: list[UpNextItem] = []
        waiting_for_season: list[WaitingForSeasonItem] = []

        if not libs:
            empty_res = UpNextQueueResponse(items=[], waiting_for_season=[], spoiler_shield=user.spoiler_shield)
            set_user_cache("up_next", user.id, empty_res, cache_key, ttl_seconds=120.0)
            return empty_res

        # Batch-load EpisodeLogs, MediaCache, and SeasonCache concurrently across the two separate DBs
        lib_tids = [lib.tmdb_id for lib in libs]
        all_log_res, mc_res = await asyncio.gather(
            db.execute(
                select(
                    EpisodeLog.tmdb_id,
                    EpisodeLog.rewatch_number,
                    EpisodeLog.season_number,
                    EpisodeLog.episode_number,
                ).where(
                    EpisodeLog.user_id == user.id,
                    EpisodeLog.tmdb_id.in_(lib_tids),
                )
            ),
            cache_db.execute(
                select(MediaCache).where(MediaCache.tmdb_id.in_(lib_tids), MediaCache.media_type == "tv")
            ),
        )
        all_log_rows = all_log_res.all()
        mc_rows = mc_res.scalars().all()
        sc_rows = (
            await cache_db.execute(select(SeasonCache).where(SeasonCache.tmdb_id.in_(lib_tids)))
        ).scalars().all()

        def _parse_up_next_inputs_sync() -> tuple[
            dict[tuple[int, int], set[tuple[int, int]]],
            dict[int, dict],
            dict[tuple[int, int], list[dict]],
        ]:
            logs_map: dict[tuple[int, int], set[tuple[int, int]]] = {}
            for tid, rw, s_num, ep_num in all_log_rows:
                logs_map.setdefault((int(tid), int(rw)), set()).add((int(s_num), int(ep_num)))

            mc_map: dict[int, dict] = {}
            for mc in mc_rows:
                try:
                    mc_map[int(mc.tmdb_id)] = _fast_loads(mc.payload_json)
                except (json.JSONDecodeError, ValueError):
                    pass

            sc_map: dict[tuple[int, int], list[dict]] = {}
            for sc in sc_rows:
                try:
                    eps = _fast_loads(sc.payload_json).get("episodes") or []
                    if eps:
                        sc_map[(int(sc.tmdb_id), int(sc.season_number))] = sorted(
                            eps, key=lambda e: int(e.get("episode_number") or 0)
                        )
                except (json.JSONDecodeError, ValueError):
                    pass
            return logs_map, mc_map, sc_map

        logs_by_show_rw, mc_payload_map, sc_eps_map = await asyncio.to_thread(_parse_up_next_inputs_sync)

        for lib in libs:
            payload = mc_payload_map.get(lib.tmdb_id)
            if payload is None:
                payload, reg_seasons = await self._regular_seasons_from_cache(db, cache_db, lib.tmdb_id)
            else:
                reg_seasons = [
                    s
                    for s in (payload.get("seasons") or [])
                    if isinstance(s, dict) and int(s.get("season_number") or 0) >= 1 and int(s.get("episode_count") or 0) > 0
                ]
                reg_seasons.sort(key=lambda s: int(s["season_number"]))
            if not payload or not reg_seasons:
                continue

            min_season = 0 if getattr(lib, "include_specials", False) else 1
            seasons = [
                s
                for s in (payload.get("seasons") or [])
                if isinstance(s, dict)
                and int(s.get("season_number") or 0) >= min_season
                and int(s.get("episode_count") or 0) > 0
            ]
            seasons.sort(key=lambda s: int(s["season_number"]))
            total_episodes = sum(int(s.get("episode_count") or 0) for s in seasons)
            if total_episodes <= 0:
                continue

            raw_watched = logs_by_show_rw.get((lib.tmdb_id, lib.current_rewatch), set())
            watched_set = {(s_n, e_n) for s_n, e_n in raw_watched if s_n >= min_season}
            watched_count = len(watched_set)

            # Collect episodes and classify aired vs. unaired
            show_ended = str(payload.get("status") or "").strip() in ENDED_TV_STATUSES
            season_air_dates = {int(s["season_number"]): s.get("air_date") for s in seasons}
            raw_entries: list[tuple[int, dict]] = []
            for s in seasons:
                s_num = int(s["season_number"])
                s_count = int(s.get("episode_count") or 0)
                episodes = sc_eps_map.get((lib.tmdb_id, s_num))
                if episodes is None:
                    episodes = await self._season_episodes(db, cache_db, lib.tmdb_id, s_num, s_count)
                raw_entries.extend((s_num, ep) for ep in episodes)

            if min_season == 0:
                raw_entries.sort(
                    key=lambda pair: (
                        str(pair[1].get("air_date") or "9999-99-99")[:10],
                        pair[0] if pair[0] > 0 else 9999,
                        int(pair[1].get("episode_number") or 0),
                    )
                )

            all_episodes: list[tuple[int, dict, bool]] = []
            seen_unaired = False
            for s_num, ep in raw_entries:
                s_air = season_air_dates.get(s_num)
                air = ep.get("air_date")
                if air:
                    aired = str(air)[:10] <= today_iso
                elif seen_unaired:
                    aired = False
                elif not show_ended and (
                    (s_air and str(s_air)[:10] > today_iso) or ep.get("id") is not None
                ):
                    aired = False
                else:
                    aired = True
                if not aired and s_num >= 1:
                    seen_unaired = True
                all_episodes.append((s_num, ep, aired))

            # 1) Next aired, unwatched episode
            next_aired: Optional[tuple[int, dict]] = None
            for s_num, ep, aired in all_episodes:
                ep_num = int(ep["episode_number"])
                if not aired or (s_num, ep_num) in watched_set:
                    continue
                next_aired = (s_num, ep)
                break

            # 2) If no aired episode remains, surface the next announced episode only when an air date is known;
            # undated future episodes fall through to Caught Up · Waiting for New Season.
            next_upcoming: Optional[tuple[int, dict]] = None
            if next_aired is None:
                for s_num, ep, aired in all_episodes:
                    ep_num = int(ep["episode_number"])
                    if aired or (s_num, ep_num) in watched_set:
                        continue
                    if not ep.get("air_date"):
                        continue
                    next_upcoming = (s_num, ep)
                    break

            selected = next_aired or next_upcoming
            if selected is None:
                if not show_ended:
                    next_ep_meta = payload.get("next_episode_to_air")
                    next_air = str(next_ep_meta["air_date"])[:10] if isinstance(next_ep_meta, dict) and next_ep_meta.get("air_date") else None
                    waiting_for_season.append(
                        WaitingForSeasonItem(
                            tmdb_id=lib.tmdb_id,
                            title=lib.title,
                            poster_path=lib.poster_path or payload.get("poster_path"),
                            backdrop_path=payload.get("backdrop_path"),
                            watched_count=watched_count,
                            total_episodes=len([1 for _, _, a in all_episodes if a]) or total_episodes,
                            status=str(payload.get("status") or "Returning Series"),
                            next_air_date=next_air,
                        )
                    )
                continue
            next_season_num, next_ep_data = selected
            is_upcoming = next_aired is None

            days_until_air: Optional[int] = None
            if is_upcoming and next_ep_data.get("air_date"):
                try:
                    air_date = date.fromisoformat(str(next_ep_data["air_date"])[:10])
                    days_until_air = max(0, (air_date - today).days)
                except ValueError:
                    days_until_air = None

            runtimes = [int(x) for x in (payload.get("episode_run_time") or []) if isinstance(x, (int, float)) and x > 0]
            avg_runtime = int(next_ep_data.get("runtime") or (round(sum(runtimes) / len(runtimes)) if runtimes else 42))
            aired_episodes = [(s_num, ep) for s_num, ep, aired in all_episodes if aired]
            unwatched_aired = [
                (s_num, ep)
                for s_num, ep in aired_episodes
                if (s_num, int(ep["episode_number"])) not in watched_set
            ]
            aired_total = len(aired_episodes)
            display_total = max(aired_total, watched_count) if aired_total > 0 else total_episodes
            pct = min(100, int(round((watched_count / display_total) * 100))) if display_total > 0 else 0
            remaining_minutes = sum(int(ep.get("runtime") or avg_runtime) for _, ep in unwatched_aired)

            items.append(
                UpNextItem(
                    tmdb_id=lib.tmdb_id,
                    title=lib.title,
                    poster_path=lib.poster_path or payload.get("poster_path"),
                    backdrop_path=payload.get("backdrop_path"),
                    library_status=lib.status,
                    rewatch_number=lib.current_rewatch,
                    next_season=next_season_num,
                    next_episode=int(next_ep_data["episode_number"]),
                    next_episode_name=next_ep_data.get("name") or f"Episode {next_ep_data['episode_number']}",
                    next_episode_overview=next_ep_data.get("overview") or "",
                    next_episode_still=next_ep_data.get("still_path"),
                    next_episode_air_date=next_ep_data.get("air_date"),
                    next_episode_runtime=next_ep_data.get("runtime") or avg_runtime,
                    watched_count=watched_count,
                    total_episodes=display_total,
                    progress_percent=pct,
                    remaining_minutes=remaining_minutes,
                    is_upcoming=is_upcoming,
                    days_until_air=days_until_air,
                )
            )

        # Aired episodes first (preserving most-recently-updated order), then upcoming sorted soonest air date first
        items.sort(
            key=lambda i: (
                1 if i.is_upcoming else 0,
                str(i.next_episode_air_date or "9999-12-31")[:10] if i.is_upcoming else "",
            )
        )
        waiting_for_season.sort(
            key=lambda w: (1 if not w.next_air_date else 0, str(w.next_air_date or "9999-12-31")[:10])
        )
        result = UpNextQueueResponse(
            items=items,
            waiting_for_season=waiting_for_season,
            spoiler_shield=user.spoiler_shield,
        )
        set_user_cache("up_next", user.id, result, cache_key, ttl_seconds=120.0)
        return result

    # =========================================================================
    # CUSTOM LISTS
    # =========================================================================

    async def _evaluate_smart_list(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, rule: SmartListRule, country: str = "IN"
    ) -> list[CustomListItemView]:
        libs = (
            await db.execute(
                select(UserLibrary).where(UserLibrary.user_id == user_id).order_by(UserLibrary.updated_at.desc())
            )
        ).scalars().all()
        if not libs:
            return []

        tids = {l.tmdb_id for l in libs}
        mc_rows = (
            await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(tids)))
        ).scalars().all()
        mc_map: dict[tuple[int, str], dict] = {}
        for r in mc_rows:
            try:
                mc_map[(r.tmdb_id, r.media_type)] = _fast_loads(r.payload_json)
            except (json.JSONDecodeError, ValueError):
                pass

        wp_set: set[tuple[int, str]] = set()
        if rule.on_streaming:
            wp_rows = (
                await cache_db.execute(select(WatchProvidersCache).where(WatchProvidersCache.tmdb_id.in_(tids)))
            ).scalars().all()
            for wp in wp_rows:
                try:
                    results = _fast_loads(wp.payload_json).get("results") or {}
                    c_block = results.get(country.upper()) or results.get("US") or {}
                    if c_block.get("flatrate") or c_block.get("free"):
                        wp_set.add((wp.tmdb_id, wp.media_type))
                except (json.JSONDecodeError, ValueError):
                    pass

        now_dt = utcnow()
        genre_filters = {g.strip().lower() for g in rule.genres if g.strip()}
        status_filters = set(rule.statuses)
        views: list[CustomListItemView] = []

        for idx, lib in enumerate(libs):
            if rule.media_type != "all" and lib.media_type != rule.media_type:
                continue
            if status_filters and lib.status not in status_filters:
                continue
            if rule.added_within_days is not None:
                added = ensure_utc(lib.added_at)
                if added and (now_dt - added).days > rule.added_within_days:
                    continue
            if rule.on_streaming and (lib.tmdb_id, lib.media_type) not in wp_set:
                continue

            parsed = mc_map.get((lib.tmdb_id, lib.media_type)) or {}
            rel = parsed.get("release_date") or parsed.get("first_air_date") or ""
            year_int = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
            if rule.year_min is not None and (year_int is None or year_int < rule.year_min):
                continue
            if rule.year_max is not None and (year_int is None or year_int > rule.year_max):
                continue

            vote_avg = round(float(parsed.get("vote_average") or 0.0), 1)
            if rule.min_rating is not None and vote_avg < rule.min_rating:
                continue

            if rule.max_runtime is not None:
                rt = parsed.get("runtime") if lib.media_type == "movie" else None
                if not rt and lib.media_type == "tv":
                    rts = [int(x) for x in (parsed.get("episode_run_time") or []) if isinstance(x, (int, float)) and x > 0]
                    rt = int(round(sum(rts) / len(rts))) if rts else None
                if rt and int(rt) > rule.max_runtime:
                    continue

            if genre_filters:
                g_names = {
                    (g.get("name") if isinstance(g, dict) else str(g)).lower()
                    for g in (parsed.get("genres") or [])
                }
                if not (g_names & genre_filters):
                    continue

            views.append(
                CustomListItemView(
                    id=lib.id,
                    tmdb_id=lib.tmdb_id,
                    media_type=lib.media_type,  # type: ignore[arg-type]
                    position=idx,
                    added_at=lib.added_at,
                    title=lib.title,
                    poster_path=lib.poster_path or parsed.get("poster_path"),
                    year=str(year_int) if year_int else None,
                    vote_average=vote_avg,
                    library_status=lib.status,
                )
            )
        return views

    @staticmethod
    def _parse_rule(rule_json: Optional[str]) -> Optional[SmartListRule]:
        if not rule_json:
            return None
        try:
            return SmartListRule.model_validate_json(rule_json)
        except Exception:
            return None

    async def list_custom_lists(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int
    ) -> list[CustomListResponse]:
        lists = (
            await db.execute(
                select(CustomList)
                .where(or_(CustomList.user_id == user_id, CustomList.is_shared.is_(True)))
                .order_by(CustomList.created_at.desc())
            )
        ).scalars().all()
        if not lists:
            return []

        list_ids = [lst.id for lst in lists]
        owner_ids = {lst.user_id for lst in lists}
        owner_map = dict(
            (await db.execute(select(User.id, User.username).where(User.id.in_(owner_ids)))).all()
        )
        all_items = (
            await db.execute(
                select(CustomListItem)
                .where(CustomListItem.list_id.in_(list_ids))
                .order_by(CustomListItem.position.asc(), CustomListItem.added_at.desc())
            )
        ).scalars().all()
        items_by_list: dict[int, list[CustomListItem]] = {}
        preview_tids: set[int] = set()
        for it in all_items:
            bucket = items_by_list.setdefault(it.list_id, [])
            bucket.append(it)
            if len(bucket) <= 4:
                preview_tids.add(it.tmdb_id)

        mc_map: dict[tuple[int, str], dict] = {}
        if preview_tids:
            mc_rows = (
                await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(preview_tids)))
            ).scalars().all()
            for r in mc_rows:
                try:
                    mc_map[(r.tmdb_id, r.media_type)] = _fast_loads(r.payload_json)
                except json.JSONDecodeError:
                    pass

        result: list[CustomListResponse] = []
        for lst in lists:
            rule = self._parse_rule(getattr(lst, "rule_json", None))
            if rule is not None:
                smart_views = await self._evaluate_smart_list(db, cache_db, user_id, rule)
                posters = [v.poster_path for v in smart_views[:4] if v.poster_path]
                cnt = len(smart_views)
            else:
                items = items_by_list.get(lst.id, [])
                posters = [
                    mc_map[(it.tmdb_id, it.media_type)]["poster_path"]
                    for it in items[:4]
                    if (it.tmdb_id, it.media_type) in mc_map
                    and mc_map[(it.tmdb_id, it.media_type)].get("poster_path")
                ]
                cnt = len(items)
            result.append(
                CustomListResponse(
                    id=lst.id,
                    name=lst.name,
                    description=lst.description,
                    is_shared=bool(getattr(lst, "is_shared", False)),
                    rule=rule,
                    owner_username=owner_map.get(lst.user_id),
                    item_count=cnt,
                    preview_posters=posters,
                    created_at=lst.created_at,
                )
            )
        return result

    async def create_custom_list(
        self, db: AsyncSession, user_id: int, req: CustomListCreateRequest
    ) -> CustomListResponse:
        lst = CustomList(
            user_id=user_id,
            name=req.name.strip(),
            description=req.description.strip() if req.description else None,
            is_shared=req.is_shared,
            rule_json=req.rule.model_dump_json() if req.rule else None,
            created_at=utcnow(),
        )
        db.add(lst)
        await db.commit()
        await db.refresh(lst)
        owner = await db.get(User, user_id)
        return CustomListResponse(
            id=lst.id,
            name=lst.name,
            description=lst.description,
            is_shared=lst.is_shared,
            rule=req.rule,
            owner_username=owner.username if owner else None,
            item_count=0,
            preview_posters=[],
            created_at=lst.created_at,
        )

    async def get_custom_list_detail(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, list_id: int
    ) -> Optional[CustomListDetailResponse]:
        lst = (
            await db.execute(
                select(CustomList).where(
                    CustomList.id == list_id,
                    or_(CustomList.user_id == user_id, CustomList.is_shared.is_(True)),
                )
            )
        ).scalar_one_or_none()
        if lst is None:
            return None

        owner = await db.get(User, lst.user_id)
        rule = self._parse_rule(getattr(lst, "rule_json", None))
        if rule is not None:
            views = await self._evaluate_smart_list(db, cache_db, user_id, rule)
            return CustomListDetailResponse(
                id=lst.id,
                name=lst.name,
                description=lst.description,
                is_shared=bool(getattr(lst, "is_shared", False)),
                rule=rule,
                owner_username=owner.username if owner else None,
                created_at=lst.created_at,
                items=views,
            )
        raw_items = (
            await db.execute(
                select(CustomListItem)
                .where(CustomListItem.list_id == lst.id)
                .order_by(CustomListItem.position.asc(), CustomListItem.added_at.asc())
            )
        ).scalars().all()

        lib_rows = (
            await db.execute(
                select(UserLibrary.tmdb_id, UserLibrary.media_type, UserLibrary.status).where(
                    UserLibrary.user_id == user_id
                )
            )
        ).all()
        lib_map = {(r[0], r[1]): r[2] for r in lib_rows}

        mc_map: dict[tuple[int, str], dict] = {}
        if raw_items:
            mc_rows = (
                await cache_db.execute(
                    select(MediaCache).where(MediaCache.tmdb_id.in_({i.tmdb_id for i in raw_items}))
                )
            ).scalars().all()
            for r in mc_rows:
                try:
                    mc_map[(r.tmdb_id, r.media_type)] = _fast_loads(r.payload_json)
                except json.JSONDecodeError:
                    pass

        views: list[CustomListItemView] = []
        for item in raw_items:
            parsed = mc_map.get((item.tmdb_id, item.media_type))
            title = f"TMDB #{item.tmdb_id}"
            poster_path = None
            year = None
            vote_avg = 0.0
            if parsed:
                title = parsed.get("title") or parsed.get("name") or title
                poster_path = parsed.get("poster_path")
                rel = parsed.get("release_date") or parsed.get("first_air_date") or ""
                year = rel[:4] if len(rel) >= 4 else None
                vote_avg = round(float(parsed.get("vote_average") or 0.0), 1)
            views.append(
                CustomListItemView(
                    id=item.id,
                    tmdb_id=item.tmdb_id,
                    media_type=item.media_type,  # type: ignore[arg-type]
                    position=item.position,
                    added_at=item.added_at,
                    title=title,
                    poster_path=poster_path,
                    year=year,
                    vote_average=vote_avg,
                    library_status=lib_map.get((item.tmdb_id, item.media_type)),
                )
            )

        return CustomListDetailResponse(
            id=lst.id,
            name=lst.name,
            description=lst.description,
            is_shared=bool(getattr(lst, "is_shared", False)),
            owner_username=owner.username if owner else None,
            created_at=lst.created_at,
            items=views,
        )

    async def update_custom_list(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        list_id: int,
        req: CustomListUpdateRequest,
    ) -> Optional[CustomListResponse]:
        lst = (
            await db.execute(
                select(CustomList).where(CustomList.id == list_id, CustomList.user_id == user_id)
            )
        ).scalar_one_or_none()
        if lst is None:
            return None
        if req.name is not None:
            lst.name = req.name.strip()
        if req.description is not None:
            lst.description = req.description.strip() or None
        if req.is_shared is not None:
            lst.is_shared = req.is_shared
        if req.rule is not None:
            lst.rule_json = req.rule.model_dump_json()
        await db.commit()
        lists = await self.list_custom_lists(db, cache_db, user_id)
        return next((x for x in lists if x.id == list_id), None)

    async def get_arr_feed_for_list(
        self, db: AsyncSession, cache_db: AsyncSession, user_id: int, list_id: int
    ) -> Optional[list[dict]]:
        detail = await self.get_custom_list_detail(db, cache_db, user_id, list_id)
        if detail is None:
            return None
        tids = {i.tmdb_id for i in detail.items}
        mc_rows = (
            await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(tids)))
        ).scalars().all() if tids else []
        mc_map = {(m.tmdb_id, m.media_type): m for m in mc_rows}
        out: list[dict] = []
        for item in detail.items:
            mc = mc_map.get((item.tmdb_id, item.media_type))
            entry: dict = {
                "id": item.tmdb_id,
                "tmdbId": item.tmdb_id,
                "title": item.title,
                "mediaType": item.media_type,
            }
            if mc and mc.imdb_id:
                entry["imdbId"] = mc.imdb_id
            if mc and mc.tvdb_id:
                entry["tvdbId"] = mc.tvdb_id
            out.append(entry)
        return out

    async def create_household_nudge(
        self, db: AsyncSession, sender: User, req: HouseholdNudgeCreateRequest
    ) -> HouseholdNudgeResponse:
        if req.recipient_id == sender.id:
            raise ValueError("Cannot recommend a title to yourself")
        recipient = await db.get(User, req.recipient_id)
        if recipient is None or not recipient.is_active:
            raise ValueError("Recipient household member not found")
        nudge = HouseholdNudge(
            sender_id=sender.id,
            recipient_id=recipient.id,
            tmdb_id=req.tmdb_id,
            media_type=req.media_type,
            title=req.title.strip(),
            poster_path=req.poster_path,
            is_mystery=req.is_mystery,
            note=req.note.strip() if req.note else None,
            seen=False,
            created_at=utcnow(),
        )
        db.add(nudge)
        await db.commit()
        await db.refresh(nudge)
        return HouseholdNudgeResponse(
            id=nudge.id,
            sender_id=sender.id,
            sender_name="Mystery Housemate" if nudge.is_mystery else sender.display_name,
            tmdb_id=nudge.tmdb_id,
            media_type=nudge.media_type,  # type: ignore[arg-type]
            title=nudge.title,
            poster_path=nudge.poster_path,
            is_mystery=nudge.is_mystery,
            note=nudge.note,
            seen=nudge.seen,
            created_at=nudge.created_at,
        )

    async def list_household_nudges(self, db: AsyncSession, user_id: int) -> list[HouseholdNudgeResponse]:
        rows = (
            await db.execute(
                select(HouseholdNudge, User)
                .join(User, User.id == HouseholdNudge.sender_id)
                .where(HouseholdNudge.recipient_id == user_id, HouseholdNudge.seen.is_(False))
                .order_by(HouseholdNudge.created_at.desc())
                .limit(20)
            )
        ).all()
        return [
            HouseholdNudgeResponse(
                id=n.id,
                sender_id=0 if n.is_mystery else u.id,
                sender_name="Mystery Housemate" if n.is_mystery else u.display_name,
                tmdb_id=n.tmdb_id,
                media_type=n.media_type,  # type: ignore[arg-type]
                title=n.title,
                poster_path=n.poster_path,
                is_mystery=n.is_mystery,
                note=n.note,
                seen=n.seen,
                created_at=n.created_at,
            )
            for n, u in rows
        ]

    async def dismiss_household_nudge(self, db: AsyncSession, user_id: int, nudge_id: int) -> bool:
        nudge = (
            await db.execute(
                select(HouseholdNudge).where(HouseholdNudge.id == nudge_id, HouseholdNudge.recipient_id == user_id)
            )
        ).scalar_one_or_none()
        if nudge is None:
            return False
        nudge.seen = True
        await db.commit()
        return True

    async def delete_custom_list(self, db: AsyncSession, user_id: int, list_id: int) -> bool:
        lst = (
            await db.execute(
                select(CustomList).where(CustomList.id == list_id, CustomList.user_id == user_id)
            )
        ).scalar_one_or_none()
        if lst is None:
            return False
        await db.delete(lst)
        await db.commit()
        return True

    async def add_item_to_list(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        list_id: int,
        media_type: MediaType,
        tmdb_id: int,
    ) -> Optional[CustomListDetailResponse]:
        lst = (
            await db.execute(
                select(CustomList).where(
                    CustomList.id == list_id,
                    or_(CustomList.user_id == user_id, CustomList.is_shared.is_(True)),
                )
            )
        ).scalar_one_or_none()
        if lst is None:
            return None

        existing = (
            await db.execute(
                select(CustomListItem).where(
                    CustomListItem.list_id == list_id,
                    CustomListItem.tmdb_id == tmdb_id,
                    CustomListItem.media_type == media_type,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            mc = await cache_db.get(MediaCache, (tmdb_id, media_type))
            if mc is None and self.media_service.tmdb_client.settings.tmdb_configured:
                await self.media_service.get_media_detail(db, cache_db, media_type, tmdb_id, user_id=user_id)
            count = len(
                (await db.execute(select(CustomListItem.id).where(CustomListItem.list_id == list_id))).all()
            )
            db.add(
                CustomListItem(
                    list_id=list_id,
                    tmdb_id=tmdb_id,
                    media_type=media_type,
                    position=count,
                    added_at=utcnow(),
                )
            )
            await db.commit()
        return await self.get_custom_list_detail(db, cache_db, user_id, list_id)

    async def remove_item_from_list(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        list_id: int,
        media_type: MediaType,
        tmdb_id: int,
    ) -> Optional[CustomListDetailResponse]:
        lst = (
            await db.execute(
                select(CustomList).where(
                    CustomList.id == list_id,
                    or_(CustomList.user_id == user_id, CustomList.is_shared.is_(True)),
                )
            )
        ).scalar_one_or_none()
        if lst is None:
            return None
        await db.execute(
            delete(CustomListItem).where(
                CustomListItem.list_id == list_id,
                CustomListItem.tmdb_id == tmdb_id,
                CustomListItem.media_type == media_type,
            )
        )
        await db.commit()
        return await self.get_custom_list_detail(db, cache_db, user_id, list_id)
