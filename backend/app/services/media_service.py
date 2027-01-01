import asyncio
from collections import OrderedDict
from datetime import timedelta
import json
import logging
import random
from typing import Any, Optional
import weakref

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, detect_runtime_profile
from app.db.models import (
    HiddenTitle,
    ImdbRating,
    MediaCache,
    MediaServerInventory,
    PersonCache,
    SeasonCache,
    User,
    UserLibrary,
    WatchProvidersCache,
    ensure_utc,
    utcnow,
)
from app.schemas.media import (
    BackdropAccent,
    BingeMetrics,
    CastMember,
    CrewMember,
    EpisodeItem,
    ExternalIds,
    HouseholdMemberEntry,
    LibraryEntryResponse,
    MediaDetailResponse,
    MediaSummary,
    MediaType,
    PersonCreditItem,
    PersonDetailResponse,
    SearchResponse,
    SeasonDetailResponse,
    SeasonSummary,
    SharedLibraryTitle,
    TrailerVideo,
    TrendingResponse,
    WatchProviderCountry,
    WatchProviderItem,
)
from app.services.image_cache import ImageCacheService
from app.services.tmdb_client import TMDBClient, TMDBNotConfiguredError
from app.services.user_cache import get_user_cache, set_user_cache

logger = logging.getLogger(__name__)


def _fast_loads(raw: str | bytes) -> Any:
    return json.loads(raw)

# Standard TMDB genre IDs for search/trending summary hydration without extra calls
TMDB_GENRES: dict[int, str] = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Sci-Fi",
    10770: "TV Movie",
    53: "Thriller",
    10752: "War",
    37: "Western",
    10759: "Action & Adventure",
    10762: "Kids",
    10763: "News",
    10764: "Reality",
    10765: "Sci-Fi & Fantasy",
    10766: "Soap",
    10767: "Talk",
    10768: "War & Politics",
}

APPEND_DETAIL_PARAMS = "credits,keywords,external_ids,recommendations,watch/providers,videos"


def _format_binge_duration(total_minutes: int) -> str:
    if total_minutes <= 0:
        return "0m"
    hours, mins = divmod(total_minutes, 60)
    if hours >= 24:
        days, rem_hours = divmod(hours, 24)
        return f"{days}d {rem_hours}h"
    if hours > 0:
        return f"{hours}h {mins}m"
    return f"{mins}m"


def _compute_binge_metrics(media_type: MediaType, payload: dict[str, Any]) -> BingeMetrics:
    if media_type == "movie":
        runtime = int(payload.get("runtime") or 0)
        return BingeMetrics(
            total_episodes=1 if runtime > 0 else 0,
            average_runtime_min=runtime,
            total_minutes=runtime,
            hours_label=_format_binge_duration(runtime),
            days_at_2h_per_day=round(runtime / 120.0, 1) if runtime else 0.0,
            weekend_feasible=0 < runtime <= 480,
        )

    total_episodes = int(payload.get("number_of_episodes") or 0)
    runtimes = [int(x) for x in (payload.get("episode_run_time") or []) if isinstance(x, (int, float)) and x > 0]
    last_ep = payload.get("last_episode_to_air") or {}
    next_ep = payload.get("next_episode_to_air") or {}
    if not runtimes:
        for candidate in (last_ep.get("runtime"), next_ep.get("runtime")):
            if isinstance(candidate, (int, float)) and candidate > 0:
                runtimes.append(int(candidate))
    avg_runtime = int(round(sum(runtimes) / len(runtimes))) if runtimes else 42
    total_minutes = total_episodes * avg_runtime
    return BingeMetrics(
        total_episodes=total_episodes,
        average_runtime_min=avg_runtime,
        total_minutes=total_minutes,
        hours_label=_format_binge_duration(total_minutes),
        days_at_2h_per_day=round(total_minutes / 120.0, 1) if total_minutes else 0.0,
        weekend_feasible=0 < total_minutes <= 600,
    )


def _extract_provider_country(country_code: str, raw_country: Optional[dict[str, Any]]) -> WatchProviderCountry:
    if not raw_country:
        return WatchProviderCountry(country_code=country_code)

    def _map_items(items: Optional[list[dict[str, Any]]]) -> list[WatchProviderItem]:
        mapped: list[WatchProviderItem] = []
        for entry in items or []:
            mapped.append(
                WatchProviderItem(
                    provider_id=int(entry["provider_id"]),
                    provider_name=entry.get("provider_name", "Unknown"),
                    logo_path=entry.get("logo_path"),
                    display_priority=int(entry.get("display_priority", 999)),
                )
            )
        return sorted(mapped, key=lambda p: p.display_priority)

    return WatchProviderCountry(
        country_code=country_code,
        link=raw_country.get("link"),
        flatrate=_map_items(raw_country.get("flatrate")),
        rent=_map_items(raw_country.get("rent")),
        buy=_map_items(raw_country.get("buy")),
        free=_map_items(raw_country.get("free")),
    )


def _summarize_tmdb_item(
    item: dict[str, Any],
    media_type: Optional[MediaType] = None,
    library_map: Optional[dict[tuple[int, str], str]] = None,
    source: str = "tmdb",
) -> Optional[MediaSummary]:
    mtype = media_type or item.get("media_type")
    if mtype not in ("movie", "tv"):
        return None

    tmdb_id = int(item["id"])
    title = item.get("title") or item.get("name") or "Untitled"
    original_title = item.get("original_title") or item.get("original_name")
    release_date = item.get("release_date") or item.get("first_air_date")
    year = release_date[:4] if release_date and len(release_date) >= 4 else None

    genres: list[str] = []
    if isinstance(item.get("genres"), list):
        genres = [g["name"] for g in item["genres"] if isinstance(g, dict) and g.get("name")]
    elif isinstance(item.get("genre_ids"), list):
        genres = [TMDB_GENRES[gid] for gid in item["genre_ids"] if gid in TMDB_GENRES]

    lib_status = library_map.get((tmdb_id, mtype)) if library_map else None
    return MediaSummary(
        tmdb_id=tmdb_id,
        media_type=mtype,
        title=title,
        original_title=original_title,
        overview=item.get("overview") or "",
        poster_path=item.get("poster_path"),
        backdrop_path=item.get("backdrop_path"),
        release_date=release_date,
        year=year,
        vote_average=round(float(item.get("vote_average") or 0.0), 1),
        vote_count=int(item.get("vote_count") or 0),
        genres=genres,
        in_library=lib_status is not None,
        library_status=lib_status,
        source=source,  # type: ignore[arg-type]
    )


def parse_exclude_keys(raw: Optional[str]) -> set[tuple[int, str]]:
    """Parse comma-separated `media_type:tmdb_id` tokens into `(tmdb_id, media_type)` keys."""
    keys: set[tuple[int, str]] = set()
    if not raw:
        return keys
    for part in raw.split(","):
        token = part.strip()
        if ":" not in token:
            continue
        mtype, tid_str = token.split(":", 1)
        mtype = mtype.strip().lower()
        if mtype not in ("movie", "tv"):
            continue
        try:
            keys.add((int(tid_str.strip()), mtype))
        except ValueError:
            continue
    return keys


class MediaService:
    """Orchestrates cached TMDB metadata, SWR revalidation, FTS5 search, and Cast Cross-Reference."""

    def __init__(
        self,
        settings: Settings,
        tmdb_client: TMDBClient,
        image_cache: ImageCacheService,
        session_factory: async_sessionmaker[AsyncSession],
        cache_session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
    ) -> None:
        self.settings = settings
        self.tmdb_client = tmdb_client
        self.image_cache = image_cache
        self.session_factory = session_factory
        self.cache_session_factory = cache_session_factory or session_factory
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._media_locks: weakref.WeakValueDictionary[tuple[str, int], asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )
        self._season_locks: weakref.WeakValueDictionary[tuple[int, int], asyncio.Lock] = (
            weakref.WeakValueDictionary()
        )
        self._person_locks: weakref.WeakValueDictionary[int, asyncio.Lock] = weakref.WeakValueDictionary()
        self._parsed_json_cap = detect_runtime_profile()["parsed_json_lru"]
        self._parsed_json_cache: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
        self._title_credits_cache: OrderedDict[tuple[str, int, str], list[tuple[int, Optional[str]]]] = OrderedDict()

    def _parse_cached_payload(self, cache_key: str, version_tag: str, raw_json: str) -> dict[str, Any]:
        """Return parsed JSON dict from bounded in-memory LRU, keyed by record + version_tag."""
        k = (cache_key, version_tag)
        hit = self._parsed_json_cache.get(k)
        if hit is not None:
            self._parsed_json_cache.move_to_end(k)
            return hit
        parsed: dict[str, Any] = _fast_loads(raw_json)
        self._parsed_json_cache[k] = parsed
        if len(self._parsed_json_cache) > self._parsed_json_cap:
            self._parsed_json_cache.popitem(last=False)
        return parsed

    def _get_lock(self, store: weakref.WeakValueDictionary, key: Any) -> asyncio.Lock:
        lock = store.get(key)
        if lock is None:
            lock = asyncio.Lock()
            store[key] = lock
        return lock

    def _schedule_background(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)

    async def _library_status_map(self, db: AsyncSession, user_id: int = 0) -> dict[tuple[int, str], str]:
        if user_id <= 0:
            return {}
        rows = (
            await db.execute(
                select(UserLibrary.tmdb_id, UserLibrary.media_type, UserLibrary.status).where(
                    UserLibrary.user_id == user_id
                )
            )
        ).all()
        return {(r[0], r[1]): r[2] for r in rows}

    async def _sync_fts(self, db: AsyncSession, media_type: MediaType, payload: dict[str, Any]) -> None:
        tmdb_id = int(payload["id"])
        title = payload.get("title") or payload.get("name") or ""
        original_title = payload.get("original_title") or payload.get("original_name") or ""
        overview = payload.get("overview") or ""
        genres = ", ".join(g.get("name", "") for g in (payload.get("genres") or []) if isinstance(g, dict))
        release_date = payload.get("release_date") or payload.get("first_air_date") or ""
        year = release_date[:4] if len(release_date) >= 4 else ""
        poster_path = payload.get("poster_path") or ""
        vote_average = str(round(float(payload.get("vote_average") or 0.0), 1))

        await db.execute(
            text("DELETE FROM media_fts WHERE tmdb_id = :tmdb_id AND media_type = :media_type"),
            {"tmdb_id": str(tmdb_id), "media_type": media_type},
        )
        await db.execute(
            text(
                """
                INSERT INTO media_fts (
                    tmdb_id, media_type, title, original_title, overview, genres, year, poster_path, vote_average
                ) VALUES (
                    :tmdb_id, :media_type, :title, :original_title, :overview, :genres, :year, :poster_path, :vote_average
                )
                """
            ),
            {
                "tmdb_id": str(tmdb_id),
                "media_type": media_type,
                "title": title,
                "original_title": original_title,
                "overview": overview,
                "genres": genres,
                "year": year,
                "poster_path": poster_path,
                "vote_average": vote_average,
            },
        )

    async def _save_watch_providers_from_payload(
        self, db: AsyncSession, tmdb_id: int, media_type: MediaType, payload: dict[str, Any]
    ) -> None:
        wp_block = (payload.get("watch/providers") or {}).get("results") or {}
        now = utcnow()
        exp = now + timedelta(days=self.settings.watch_providers_ttl_days)
        for cc, raw in wp_block.items():
            if not isinstance(cc, str) or len(cc) != 2:
                continue
            cc_up = cc.upper()
            row = await db.get(WatchProvidersCache, (tmdb_id, media_type, cc_up))
            serialized = json.dumps(raw)
            if row is None:
                db.add(
                    WatchProvidersCache(
                        tmdb_id=tmdb_id,
                        media_type=media_type,
                        country_code=cc_up,
                        payload_json=serialized,
                        cached_at=now,
                        expires_at=exp,
                    )
                )
            else:
                row.payload_json = serialized
                row.cached_at = now
                row.expires_at = exp

    async def _upsert_media_cache(
        self,
        db: AsyncSession,
        tmdb_id: int,
        media_type: MediaType,
        payload: dict[str, Any],
        etag: Optional[str],
    ) -> MediaCache:
        now = utcnow()
        expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
        ext = payload.get("external_ids") or {}
        imdb_id = ext.get("imdb_id") or payload.get("imdb_id")
        tvdb_id = ext.get("tvdb_id")
        status = payload.get("status")
        serialized = json.dumps(payload)

        row = await db.get(MediaCache, (tmdb_id, media_type))
        if row is None:
            row = MediaCache(
                tmdb_id=tmdb_id,
                media_type=media_type,
                payload_json=serialized,
                etag=etag,
                status=status,
                imdb_id=imdb_id,
                tvdb_id=tvdb_id,
                cached_at=now,
                expires_at=expires_at,
            )
            db.add(row)
        else:
            row.payload_json = serialized
            row.etag = etag
            row.status = status
            row.imdb_id = imdb_id
            row.tvdb_id = tvdb_id
            row.cached_at = now
            row.expires_at = expires_at

        await self._save_watch_providers_from_payload(db, tmdb_id, media_type, payload)
        await self._sync_fts(db, media_type, payload)
        await db.commit()
        return row

    async def _revalidate_media_background(self, tmdb_id: int, media_type: MediaType) -> None:
        if not self.tmdb_client.allow_background_calls():
            return
        try:
            media_lock = self._get_lock(self._media_locks, (media_type, tmdb_id))
            async with media_lock:
                async with self.cache_session_factory() as cache_db:
                    row = await cache_db.get(MediaCache, (tmdb_id, media_type))
                    if row is None:
                        return
                    resp = await self.tmdb_client.get_json(
                        f"/{media_type}/{tmdb_id}",
                        params={"append_to_response": APPEND_DETAIL_PARAMS},
                        etag=row.etag,
                    )
                    now = utcnow()
                    if resp.not_modified:
                        row.cached_at = now
                        row.expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                        if resp.etag:
                            row.etag = resp.etag
                        await cache_db.commit()
                    elif resp.data is not None:
                        await self._upsert_media_cache(cache_db, tmdb_id, media_type, resp.data, resp.etag)
        except Exception as exc:
            logger.debug("Background media revalidation skipped for %s/%s: %s", media_type, tmdb_id, exc)

    async def _get_watch_providers(
        self,
        db: AsyncSession,
        tmdb_id: int,
        media_type: MediaType,
        country: str,
        payload_fallback: dict[str, Any],
    ) -> WatchProviderCountry:
        cc = country.upper()
        now = utcnow()
        cached_wp = await db.get(WatchProvidersCache, (tmdb_id, media_type, cc))
        if cached_wp is not None:
            exp = ensure_utc(cached_wp.expires_at)
            if exp and exp > now:
                return _extract_provider_country(cc, _fast_loads(cached_wp.payload_json))

        # Lazy refresh watch providers if expired/missing and TMDB is configured
        if self.tmdb_client.allow_background_calls() and cached_wp is not None:
            try:
                resp = await self.tmdb_client.get_json(f"/{media_type}/{tmdb_id}/watch/providers")
                if resp.data:
                    await self._save_watch_providers_from_payload(db, tmdb_id, media_type, {"watch/providers": resp.data})
                    await db.commit()
                    raw = ((resp.data.get("results") or {}).get(cc))
                    return _extract_provider_country(cc, raw)
            except Exception as exc:
                logger.debug("Lazy watch provider refresh failed: %s", exc)
                if cached_wp is not None:
                    return _extract_provider_country(cc, _fast_loads(cached_wp.payload_json))

        raw_from_detail = ((payload_fallback.get("watch/providers") or {}).get("results") or {}).get(cc)
        return _extract_provider_country(cc, raw_from_detail)

    async def _compute_cast_cross_references(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        current_tmdb_id: int,
        current_media_type: MediaType,
        cast_ids: set[int],
        crew_ids: set[int],
    ) -> dict[int, list[SharedLibraryTitle]]:
        target_ids = cast_ids | crew_ids
        if not target_ids or user_id <= 0:
            return {}

        cached_xref = get_user_cache("cast_xref", user_id, ttl_seconds=300.0)
        if cached_xref is not None:
            inv_index: dict[int, list[tuple[int, MediaType, str, str, Optional[str], Optional[str]]]] = cached_xref[0]
        else:
            lib_rows = (
                await db.execute(
                    select(
                        UserLibrary.tmdb_id,
                        UserLibrary.media_type,
                        UserLibrary.title,
                        UserLibrary.status,
                        UserLibrary.poster_path,
                    ).where(UserLibrary.user_id == user_id)
                )
            ).all()
            if not lib_rows:
                return {}

            lib_tids = {r[0] for r in lib_rows}
            mc_rows = (
                await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(lib_tids)))
            ).scalars().all()
            mc_map = {(m.tmdb_id, m.media_type): m for m in mc_rows}

            inv_index = {}
            for lib_tmdb_id, lib_media_type, lib_title, lib_status, lib_poster in lib_rows:
                mc_row = mc_map.get((lib_tmdb_id, lib_media_type))
                if not mc_row:
                    continue
                ver = mc_row.cached_at.isoformat() if mc_row.cached_at else str(len(mc_row.payload_json))
                ckey = (lib_media_type, int(lib_tmdb_id), ver)
                title_credits = self._title_credits_cache.get(ckey)
                if title_credits is None:
                    try:
                        cached = self._parse_cached_payload(
                            f"media:{lib_media_type}:{lib_tmdb_id}",
                            ver,
                            mc_row.payload_json,
                        )
                    except (json.JSONDecodeError, ValueError):
                        continue
                    credits_block = cached.get("credits") or {}
                    seen_in_title: set[int] = set()
                    title_credits = []
                    for person in credits_block.get("cast") or []:
                        pid = person.get("id")
                        if pid and pid not in seen_in_title:
                            seen_in_title.add(pid)
                            title_credits.append((int(pid), person.get("character")))
                    for person in credits_block.get("crew") or []:
                        pid = person.get("id")
                        if pid and pid not in seen_in_title:
                            seen_in_title.add(pid)
                            title_credits.append((int(pid), person.get("job")))
                    self._title_credits_cache[ckey] = title_credits
                    if len(self._title_credits_cache) > 512:
                        self._title_credits_cache.popitem(last=False)
                else:
                    self._title_credits_cache.move_to_end(ckey)

                for pid, role_label in title_credits:
                    inv_index.setdefault(pid, []).append(
                        (int(lib_tmdb_id), lib_media_type, lib_title, lib_status, lib_poster, role_label)
                    )
            set_user_cache("cast_xref", user_id, inv_index, ttl_seconds=300.0)

        overlaps: dict[int, list[SharedLibraryTitle]] = {}
        for pid in target_ids:
            hits = inv_index.get(pid)
            if not hits:
                continue
            for lib_tmdb_id, lib_media_type, lib_title, lib_status, lib_poster, role_label in hits:
                if lib_tmdb_id == current_tmdb_id and lib_media_type == current_media_type:
                    continue
                overlaps.setdefault(pid, []).append(
                    SharedLibraryTitle(
                        tmdb_id=lib_tmdb_id,
                        media_type=lib_media_type,
                        title=lib_title,
                        status=lib_status,
                        poster_path=lib_poster,
                        character=role_label,
                    )
                )

        return overlaps

    async def get_media_detail(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        media_type: MediaType,
        tmdb_id: int,
        country: Optional[str] = None,
        user_id: int = 0,
    ) -> MediaDetailResponse:
        cc = (country or self.settings.default_country).upper()
        now = utcnow()
        row = await cache_db.get(MediaCache, (tmdb_id, media_type))
        cache_status = "fresh"

        if row is None:
            media_lock = self._get_lock(self._media_locks, (media_type, tmdb_id))
            async with media_lock:
                row = await cache_db.get(MediaCache, (tmdb_id, media_type))
                if row is not None:
                    expires_at = ensure_utc(row.expires_at)
                    if expires_at and now < expires_at:
                        self.tmdb_client.metrics.db_cache_hits += 1
                        cache_status = "fresh"
                    else:
                        self.tmdb_client.metrics.db_stale_hits += 1
                        cache_status = "stale_revalidating"
                        self._schedule_background(self._revalidate_media_background(tmdb_id, media_type))
                else:
                    resp = await self.tmdb_client.get_json(
                        f"/{media_type}/{tmdb_id}",
                        params={"append_to_response": APPEND_DETAIL_PARAMS},
                    )
                    if resp.data is None:
                        raise ValueError("Empty TMDB detail payload")
                    row = await self._upsert_media_cache(cache_db, tmdb_id, media_type, resp.data, resp.etag)
                    cache_status = "fetched"
        else:
            expires_at = ensure_utc(row.expires_at)
            if expires_at and now < expires_at:
                self.tmdb_client.metrics.db_cache_hits += 1
                cache_status = "fresh"
            else:
                self.tmdb_client.metrics.db_stale_hits += 1
                cache_status = "stale_revalidating"
                self._schedule_background(self._revalidate_media_background(tmdb_id, media_type))

        version_tag = row.cached_at.isoformat() if row.cached_at else str(len(row.payload_json))
        payload: dict[str, Any] = self._parse_cached_payload(
            f"media:{media_type}:{tmdb_id}", version_tag, row.payload_json
        )
        lib_map = await self._library_status_map(db, user_id)

        # Credits + Cast Cross-Reference (return full cast & crew; prioritize key crew jobs first)
        credits_block = payload.get("credits") or {}
        raw_cast = list(credits_block.get("cast") or [])
        priority_jobs = {
            "Director": 0,
            "Creator": 1,
            "Showrunner": 2,
            "Executive Producer": 3,
            "Writer": 4,
            "Screenplay": 5,
            "Producer": 6,
            "Original Music Composer": 7,
            "Director of Photography": 8,
        }
        seen_crew: set[tuple[int, str]] = set()
        raw_crew: list[dict[str, Any]] = []
        for c in credits_block.get("crew") or []:
            pid = c.get("id")
            if not pid:
                continue
            job = str(c.get("job") or "")
            ck = (int(pid), job)
            if ck in seen_crew:
                continue
            seen_crew.add(ck)
            raw_crew.append(c)
        raw_crew.sort(key=lambda c: (priority_jobs.get(str(c.get("job") or ""), 99), str(c.get("name") or "")))

        cast_ids = {int(c["id"]) for c in raw_cast if c.get("id")}
        crew_ids = {int(c["id"]) for c in raw_crew if c.get("id")}
        overlaps = await self._compute_cast_cross_references(
            db, cache_db, user_id, tmdb_id, media_type, cast_ids, crew_ids
        )

        cast_list = [
            CastMember(
                id=int(c["id"]),
                name=c.get("name", "Unknown"),
                character=c.get("character"),
                profile_path=c.get("profile_path"),
                order=int(c.get("order", 999)),
                shared_titles=overlaps.get(int(c["id"]), []),
            )
            for c in raw_cast
            if c.get("id")
        ]
        crew_list = [
            CrewMember(
                id=int(c["id"]),
                name=c.get("name", "Unknown"),
                job=c.get("job", ""),
                department=c.get("department", ""),
                profile_path=c.get("profile_path"),
                shared_titles=overlaps.get(int(c["id"]), []),
            )
            for c in raw_crew
            if c.get("id")
        ]

        # Keywords (TMDB uses `keywords` for movies and `results` for TV)
        kw_block = payload.get("keywords") or {}
        raw_kw = kw_block.get("keywords") or kw_block.get("results") or []
        keywords = [k["name"] for k in raw_kw if isinstance(k, dict) and k.get("name")][:18]

        # Seasons (for TV)
        seasons = [
            SeasonSummary(
                id=s.get("id"),
                season_number=int(s["season_number"]),
                name=s.get("name") or f"Season {s['season_number']}",
                overview=s.get("overview") or "",
                poster_path=s.get("poster_path"),
                air_date=s.get("air_date"),
                episode_count=int(s.get("episode_count") or 0),
            )
            for s in (payload.get("seasons") or [])
            if s.get("season_number") is not None
        ]

        # Watch providers (14-day TTL)
        watch_providers = await self._get_watch_providers(cache_db, tmdb_id, media_type, cc, payload)

        # Recommendations
        rec_raw = (payload.get("recommendations") or {}).get("results") or []
        recommendations: list[MediaSummary] = []
        for item in rec_raw[:12]:
            summary = _summarize_tmdb_item(item, media_type=media_type, library_map=lib_map, source="tmdb")
            if summary:
                recommendations.append(summary)

        # External IDs + IMDb local rating if present
        ext = payload.get("external_ids") or {}
        imdb_id = ext.get("imdb_id") or payload.get("imdb_id")
        tvdb_id = ext.get("tvdb_id")
        imdb_row = await cache_db.get(ImdbRating, imdb_id) if imdb_id else None

        # Library entry, Household Social & Media Server inventory
        lib_entry = None
        in_media_server: list[str] = []
        household_members: list[HouseholdMemberEntry] = []
        if user_id > 0:
            lib_stmt = select(UserLibrary).where(
                UserLibrary.user_id == user_id,
                UserLibrary.tmdb_id == tmdb_id,
                UserLibrary.media_type == media_type,
            )
            lib_row = (await db.execute(lib_stmt)).scalar_one_or_none()
            lib_entry = LibraryEntryResponse.model_validate(lib_row, from_attributes=True) if lib_row else None
            inv_rows = (
                await db.execute(
                    select(MediaServerInventory.server_type).where(
                        MediaServerInventory.user_id == user_id,
                        MediaServerInventory.tmdb_id == tmdb_id,
                        MediaServerInventory.media_type == media_type,
                    )
                )
            ).scalars().all()
            in_media_server = sorted(set(inv_rows))

            hh_rows = (
                await db.execute(
                    select(UserLibrary, User)
                    .join(User, User.id == UserLibrary.user_id)
                    .where(
                        UserLibrary.tmdb_id == tmdb_id,
                        UserLibrary.media_type == media_type,
                        UserLibrary.user_id != user_id,
                        User.is_active.is_(True),
                    )
                    .order_by(UserLibrary.updated_at.desc())
                )
            ).all()
            household_members = [
                HouseholdMemberEntry(
                    user_id=u.id,
                    username=u.username,
                    display_name=u.display_name,
                    avatar_color=u.avatar_color,
                    status=ul.status,
                    rating=ul.rating,
                    updated_at=ensure_utc(ul.updated_at) or now,
                )
                for ul, u in hh_rows
            ]

        raw_videos = [
            v
            for v in ((payload.get("videos") or {}).get("results") or [])
            if isinstance(v, dict)
            and v.get("site") == "YouTube"
            and v.get("key")
            and v.get("type") in ("Trailer", "Teaser", "Clip")
        ]
        raw_videos.sort(
            key=lambda v: (
                0 if v.get("type") == "Trailer" else 1,
                0 if v.get("official") else 1,
            )
        )
        trailers = [
            TrailerVideo(
                key=str(v["key"]),
                name=str(v.get("name") or "Trailer"),
                site=str(v.get("site") or "YouTube"),
                type=str(v.get("type") or "Trailer"),
                official=bool(v.get("official", False)),
            )
            for v in raw_videos[:5]
        ]

        # Adaptive accent colors from cached backdrop
        dominant_hex, muted_hex = await self.image_cache.get_accent_for_path(
            cache_db, payload.get("backdrop_path") or payload.get("poster_path")
        )

        release_date = payload.get("release_date") or payload.get("first_air_date")
        year = release_date[:4] if release_date and len(release_date) >= 4 else None

        return MediaDetailResponse(
            tmdb_id=tmdb_id,
            media_type=media_type,
            title=payload.get("title") or payload.get("name") or "Untitled",
            original_title=payload.get("original_title") or payload.get("original_name"),
            tagline=payload.get("tagline") or None,
            overview=payload.get("overview") or "",
            status=payload.get("status"),
            poster_path=payload.get("poster_path"),
            backdrop_path=payload.get("backdrop_path"),
            release_date=release_date,
            year=year,
            runtime=payload.get("runtime"),
            episode_run_time=[int(x) for x in (payload.get("episode_run_time") or []) if isinstance(x, (int, float))],
            number_of_seasons=payload.get("number_of_seasons"),
            number_of_episodes=payload.get("number_of_episodes"),
            vote_average=round(float(payload.get("vote_average") or 0.0), 1),
            vote_count=int(payload.get("vote_count") or 0),
            imdb_rating=imdb_row.average_rating if imdb_row else None,
            imdb_votes=imdb_row.num_votes if imdb_row else None,
            genres=[g["name"] for g in (payload.get("genres") or []) if isinstance(g, dict) and g.get("name")],
            keywords=keywords,
            origin_country=list(payload.get("origin_country") or []),
            original_language=payload.get("original_language"),
            networks=[n["name"] for n in (payload.get("networks") or []) if isinstance(n, dict) and n.get("name")],
            external_ids=ExternalIds(imdb_id=imdb_id, tvdb_id=tvdb_id),
            cast=cast_list,
            crew=crew_list,
            seasons=seasons,
            watch_providers=watch_providers,
            recommendations=recommendations,
            binge_metrics=_compute_binge_metrics(media_type, payload),
            accent=BackdropAccent(dominant_hex=dominant_hex, muted_hex=muted_hex),
            library_entry=lib_entry,
            in_media_server=in_media_server,
            trailers=trailers,
            household_members=household_members,
            cache_status=cache_status,  # type: ignore[arg-type]
            cached_at=ensure_utc(row.cached_at) or now,
            expires_at=ensure_utc(row.expires_at) or now,
        )

    async def _revalidate_season_background(self, tmdb_id: int, season_number: int) -> None:
        if not self.tmdb_client.allow_background_calls():
            return
        try:
            async with self.cache_session_factory() as cache_db:
                row = await cache_db.get(SeasonCache, (tmdb_id, season_number))
                if row is None:
                    return
                resp = await self.tmdb_client.get_json(
                    f"/tv/{tmdb_id}/season/{season_number}",
                    params={"append_to_response": "aggregate_credits"},
                    etag=row.etag,
                )
                now = utcnow()
                if resp.not_modified:
                    row.cached_at = now
                    row.expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                    if resp.etag:
                        row.etag = resp.etag
                    await cache_db.commit()
                elif resp.data is not None:
                    row.payload_json = json.dumps(resp.data)
                    row.etag = resp.etag
                    row.cached_at = now
                    row.expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                    await cache_db.commit()
        except Exception as exc:
            logger.debug("Background season revalidation skipped: %s", exc)

    async def get_season_detail(
        self, db: AsyncSession, cache_db: AsyncSession, tmdb_id: int, season_number: int, user_id: int = 0
    ) -> SeasonDetailResponse:
        now = utcnow()
        # Ensure parent media_cache exists for FK integrity
        parent = await cache_db.get(MediaCache, (tmdb_id, "tv"))
        if parent is None:
            await self.get_media_detail(db, cache_db, "tv", tmdb_id, user_id=user_id)

        row = await cache_db.get(SeasonCache, (tmdb_id, season_number))
        cache_status = "fresh"

        if row is None:
            season_lock = self._get_lock(self._season_locks, (tmdb_id, season_number))
            async with season_lock:
                row = await cache_db.get(SeasonCache, (tmdb_id, season_number))
                if row is not None:
                    exp = ensure_utc(row.expires_at)
                    if exp and now < exp:
                        self.tmdb_client.metrics.db_cache_hits += 1
                        cache_status = "fresh"
                    else:
                        self.tmdb_client.metrics.db_stale_hits += 1
                        cache_status = "stale_revalidating"
                        self._schedule_background(self._revalidate_season_background(tmdb_id, season_number))
                else:
                    resp = await self.tmdb_client.get_json(
                        f"/tv/{tmdb_id}/season/{season_number}",
                        params={"append_to_response": "aggregate_credits"},
                    )
                    if resp.data is None:
                        raise ValueError("Empty TMDB season payload")
                    expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                    row = SeasonCache(
                        tmdb_id=tmdb_id,
                        season_number=season_number,
                        media_type="tv",
                        payload_json=json.dumps(resp.data),
                        etag=resp.etag,
                        cached_at=now,
                        expires_at=expires_at,
                    )
                    cache_db.add(row)
                    await cache_db.commit()
                    cache_status = "fetched"
        else:
            exp = ensure_utc(row.expires_at)
            if exp and now < exp:
                self.tmdb_client.metrics.db_cache_hits += 1
                cache_status = "fresh"
            else:
                self.tmdb_client.metrics.db_stale_hits += 1
                cache_status = "stale_revalidating"
                self._schedule_background(self._revalidate_season_background(tmdb_id, season_number))

        version_tag = row.cached_at.isoformat() if row.cached_at else str(len(row.payload_json))
        payload = self._parse_cached_payload(
            f"season:{tmdb_id}:{season_number}", version_tag, row.payload_json
        )
        # Upgrade pre-aggregate_credits cached seasons once when TMDB is reachable
        if "aggregate_credits" not in payload and self.tmdb_client.allow_background_calls():
            try:
                upgrade_resp = await self.tmdb_client.get_json(
                    f"/tv/{tmdb_id}/season/{season_number}",
                    params={"append_to_response": "aggregate_credits"},
                )
                if upgrade_resp.data is not None:
                    row.payload_json = json.dumps(upgrade_resp.data)
                    row.etag = upgrade_resp.etag
                    row.cached_at = now
                    row.expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                    await cache_db.commit()
                    payload = upgrade_resp.data
                    self._parsed_json_cache.pop((f"season:{tmdb_id}:{season_number}", version_tag), None)
                    cache_status = "fetched"
            except Exception as exc:
                logger.debug("Season aggregate_credits upgrade skipped: %s", exc)

        episodes = [
            EpisodeItem(
                id=int(ep["id"]),
                episode_number=int(ep["episode_number"]),
                season_number=int(ep.get("season_number", season_number)),
                name=ep.get("name") or f"Episode {ep['episode_number']}",
                overview=ep.get("overview") or "",
                air_date=ep.get("air_date"),
                runtime=ep.get("runtime"),
                still_path=ep.get("still_path"),
                vote_average=round(float(ep.get("vote_average") or 0.0), 1),
            )
            for ep in (payload.get("episodes") or [])
        ]

        agg = payload.get("aggregate_credits") or {}
        raw_cast = sorted(
            (agg.get("cast") or []),
            key=lambda c: (int(c.get("order", 999)), -int(c.get("total_episode_count") or 0)),
        )[:30]
        raw_crew_all = agg.get("crew") or []
        priority_jobs = {
            "Director": 0,
            "Creator": 1,
            "Showrunner": 1,
            "Writer": 2,
            "Screenplay": 2,
            "Executive Producer": 3,
            "Director of Photography": 4,
            "Original Music Composer": 5,
        }
        seen_crew: set[tuple[int, str]] = set()
        raw_crew: list[dict[str, Any]] = []
        for c in raw_crew_all:
            cid = int(c.get("id") or 0)
            jobs = c.get("jobs") or []
            job_name = str((jobs[0].get("job") if jobs and isinstance(jobs[0], dict) else None) or c.get("department") or "")
            if not cid or (cid, job_name) in seen_crew:
                continue
            seen_crew.add((cid, job_name))
            raw_crew.append({**c, "_resolved_job": job_name})
        raw_crew.sort(key=lambda c: (priority_jobs.get(str(c.get("_resolved_job") or ""), 99), str(c.get("name") or "")))
        raw_crew = raw_crew[:20]

        cast_ids = {int(c["id"]) for c in raw_cast if c.get("id")}
        crew_ids = {int(c["id"]) for c in raw_crew if c.get("id")}
        overlaps = (
            await self._compute_cast_cross_references(db, cache_db, user_id, tmdb_id, "tv", cast_ids, crew_ids)
            if (cast_ids or crew_ids)
            else {}
        )
        season_cast = [
            CastMember(
                id=int(c["id"]),
                name=c.get("name", "Unknown"),
                character=" / ".join(
                    str(r.get("character")) for r in (c.get("roles") or [])[:2] if isinstance(r, dict) and r.get("character")
                ) or c.get("character"),
                profile_path=c.get("profile_path"),
                order=int(c.get("order", 999)),
                shared_titles=overlaps.get(int(c["id"]), []),
            )
            for c in raw_cast
            if c.get("id")
        ]
        season_crew = [
            CrewMember(
                id=int(c["id"]),
                name=c.get("name", "Unknown"),
                job=str(c.get("_resolved_job") or ""),
                department=str(c.get("department") or ""),
                profile_path=c.get("profile_path"),
                shared_titles=overlaps.get(int(c["id"]), []),
            )
            for c in raw_crew
            if c.get("id")
        ]

        return SeasonDetailResponse(
            tmdb_id=tmdb_id,
            season_number=season_number,
            name=payload.get("name") or f"Season {season_number}",
            overview=payload.get("overview") or "",
            air_date=payload.get("air_date"),
            poster_path=payload.get("poster_path"),
            episodes=episodes,
            cast=season_cast,
            crew=season_crew,
            cache_status=cache_status,  # type: ignore[arg-type]
        )

    async def get_person_detail(
        self, db: AsyncSession, cache_db: AsyncSession, person_id: int, user_id: int = 0
    ) -> PersonDetailResponse:
        now = utcnow()
        row = await cache_db.get(PersonCache, person_id)
        cache_status = "fresh"

        if row is None:
            person_lock = self._get_lock(self._person_locks, person_id)
            async with person_lock:
                row = await cache_db.get(PersonCache, person_id)
                if row is not None:
                    exp = ensure_utc(row.expires_at)
                    if exp and now < exp:
                        self.tmdb_client.metrics.db_cache_hits += 1
                        cache_status = "fresh"
                    else:
                        self.tmdb_client.metrics.db_stale_hits += 1
                        cache_status = "stale_revalidating"
                else:
                    resp = await self.tmdb_client.get_json(
                        f"/person/{person_id}",
                        params={"append_to_response": "combined_credits"},
                    )
                    if resp.data is None:
                        raise ValueError("Empty TMDB person payload")
                    expires_at = now + timedelta(days=self.settings.metadata_ttl_days)
                    row = PersonCache(
                        person_id=person_id,
                        payload_json=json.dumps(resp.data),
                        etag=resp.etag,
                        cached_at=now,
                        expires_at=expires_at,
                    )
                    cache_db.add(row)
                    await cache_db.commit()
                    cache_status = "fetched"
        else:
            exp = ensure_utc(row.expires_at)
            if exp and now < exp:
                self.tmdb_client.metrics.db_cache_hits += 1
                cache_status = "fresh"
            else:
                self.tmdb_client.metrics.db_stale_hits += 1
                cache_status = "stale_revalidating"

        version_tag = row.cached_at.isoformat() if row.cached_at else str(len(row.payload_json))
        payload = self._parse_cached_payload(f"person:{person_id}", version_tag, row.payload_json)
        lib_map = await self._library_status_map(db, user_id)

        combined = payload.get("combined_credits") or {}
        raw_credits = (combined.get("cast") or []) + (combined.get("crew") or [])
        seen: set[tuple[int, str]] = set()
        credits: list[PersonCreditItem] = []

        # Sort by popularity / vote count so top works appear first
        raw_credits.sort(key=lambda x: float(x.get("popularity") or 0.0), reverse=True)
        for c in raw_credits:
            mtype = c.get("media_type")
            if mtype not in ("movie", "tv") or not c.get("id"):
                continue
            key = (int(c["id"]), mtype)
            if key in seen:
                continue
            seen.add(key)
            lib_status = lib_map.get(key)
            credits.append(
                PersonCreditItem(
                    tmdb_id=key[0],
                    media_type=mtype,
                    title=c.get("title") or c.get("name") or "Untitled",
                    character_or_job=c.get("character") or c.get("job"),
                    poster_path=c.get("poster_path"),
                    release_date=c.get("release_date") or c.get("first_air_date"),
                    vote_average=round(float(c.get("vote_average") or 0.0), 1),
                    in_library=lib_status is not None,
                    library_status=lib_status,
                )
            )

        # Bubble library overlap items to top while preserving relative prominence
        credits.sort(key=lambda item: (0 if item.in_library else 1))
        overlap_count = sum(1 for c in credits if c.in_library)

        return PersonDetailResponse(
            id=person_id,
            name=payload.get("name", "Unknown"),
            biography=payload.get("biography") or "",
            birthday=payload.get("birthday"),
            place_of_birth=payload.get("place_of_birth"),
            known_for_department=payload.get("known_for_department"),
            profile_path=payload.get("profile_path"),
            credits=credits[:48],
            library_overlap_count=overlap_count,
            cache_status=cache_status,  # type: ignore[arg-type]
        )

    async def search_local_fts(
        self, db: AsyncSession, cache_db: AsyncSession, query: str, user_id: int = 0, limit: int = 12
    ) -> list[MediaSummary]:
        tokens = ["".join(ch for ch in tok if ch.isalnum()) for tok in query.strip().split()]
        tokens = [t for t in tokens if t]
        if not tokens:
            return []
        fts_query = " AND ".join(f"{t}*" for t in tokens)
        lib_map = await self._library_status_map(db, user_id)

        rows = (
            await cache_db.execute(
                text(
                    """
                    SELECT tmdb_id, media_type, title, original_title, overview, genres, year, poster_path, vote_average
                    FROM media_fts
                    WHERE media_fts MATCH :q
                    ORDER BY rank
                    LIMIT :limit
                    """
                ),
                {"q": fts_query, "limit": limit},
            )
        ).all()

        results: list[MediaSummary] = []
        for tmdb_id_str, mtype, title, orig, overview, genres_str, year, poster, vote_avg in rows:
            tid = int(tmdb_id_str)
            lib_status = lib_map.get((tid, mtype))
            results.append(
                MediaSummary(
                    tmdb_id=tid,
                    media_type=mtype,
                    title=title,
                    original_title=orig or None,
                    overview=overview or "",
                    poster_path=poster or None,
                    year=year or None,
                    vote_average=float(vote_avg or 0.0),
                    genres=[g.strip() for g in (genres_str or "").split(",") if g.strip()],
                    in_library=lib_status is not None,
                    library_status=lib_status,
                    source="local_fts",
                )
            )
        return results

    async def search_media(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        query: str,
        page: int = 1,
        local_only: bool = False,
        user_id: int = 0,
    ) -> SearchResponse:
        local_results = await self.search_local_fts(db, cache_db, query, user_id=user_id)
        remote_results: list[MediaSummary] = []
        notice: Optional[str] = None

        if not local_only and query.strip():
            if not self.settings.tmdb_configured:
                notice = "TMDB_API_KEY is not configured. Showing local FTS5 cached matches only."
            else:
                try:
                    q_clean = query.strip()
                    resp = await self.tmdb_client.get_json(
                        "/search/multi",
                        params={"query": q_clean, "page": page, "include_adult": "false"},
                        use_search_cache=True,
                    )
                    raw_results = (resp.data or {}).get("results") or []
                    if not raw_results and page == 1:
                        import re

                        norm = re.sub(r"\s*[\(\[]?(?:19|20)\d{2}[\)\]]?\s*$", "", q_clean)
                        norm = re.sub(r"\b(?:S\d{1,2}(?:E\d{1,3})?|Season\s+\d+)\b", "", norm, flags=re.IGNORECASE)
                        norm = re.sub(r"[._]+", " ", norm).strip(" -:")
                        if norm and norm.lower() != q_clean.lower():
                            resp2 = await self.tmdb_client.get_json(
                                "/search/multi",
                                params={"query": norm, "page": 1, "include_adult": "false"},
                                use_search_cache=True,
                            )
                            raw_results = (resp2.data or {}).get("results") or []
                    lib_map = await self._library_status_map(db, user_id)
                    local_keys = {(r.tmdb_id, r.media_type) for r in local_results}
                    for item in raw_results:
                        summary = _summarize_tmdb_item(item, library_map=lib_map, source="tmdb")
                        if summary and (summary.tmdb_id, summary.media_type) not in local_keys:
                            remote_results.append(summary)
                except TMDBNotConfiguredError:
                    notice = "TMDB_API_KEY is not configured. Showing local matches."

        return SearchResponse(
            query=query,
            local_results=local_results,
            remote_results=remote_results,
            tmdb_configured=self.settings.tmdb_configured,
            notice=notice,
        )

    async def get_trending(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        media_type: str = "all",
        time_window: str = "week",
        user_id: int = 0,
        exclude_ids: Optional[set[tuple[int, str]]] = None,
        seed: int = 0,
    ) -> TrendingResponse:
        lib_map = await self._library_status_map(db, user_id)
        hidden_keys: set[tuple[int, str]] = set()
        if user_id:
            hidden_keys = {
                (int(r[0]), str(r[1]))
                for r in (
                    await db.execute(
                        select(HiddenTitle.tmdb_id, HiddenTitle.media_type).where(
                            HiddenTitle.user_id == user_id
                        )
                    )
                ).all()
            }

        excluded_keys = hidden_keys | set(lib_map.keys())
        temp_skip = exclude_ids or set()
        results: list[MediaSummary] = []
        seen_keys: set[tuple[int, str]] = set()
        source = "local_fallback"

        if self.settings.tmdb_configured:
            try:
                for page in (1, 2):
                    if page == 2 and seed == 0 and len(results) >= 18:
                        break
                    resp = await self.tmdb_client.get_json(
                        f"/trending/{media_type}/{time_window}",
                        params={"page": page} if page > 1 else None,
                        use_trending_cache=True,
                    )
                    for item in (resp.data or {}).get("results") or []:
                        summary = _summarize_tmdb_item(item, library_map=lib_map, source="tmdb")
                        if not summary:
                            continue
                        skey = (summary.tmdb_id, summary.media_type)
                        if skey in excluded_keys or skey in seen_keys:
                            continue
                        seen_keys.add(skey)
                        results.append(summary)
                source = "tmdb_cached"
            except Exception as exc:
                logger.warning("Trending fetch fell back to local cache: %s", exc)

        # Fallback or refresh top-up from local cache (zero external calls)
        if not results or seed > 0:
            rows = (
                await cache_db.execute(
                    select(MediaCache).order_by(MediaCache.cached_at.desc()).limit(250)
                )
            ).scalars().all()
            for row in rows:
                if media_type in ("movie", "tv") and row.media_type != media_type:
                    continue
                rkey = (row.tmdb_id, row.media_type)
                if rkey in excluded_keys or rkey in seen_keys:
                    continue
                try:
                    payload = _fast_loads(row.payload_json)
                except json.JSONDecodeError:
                    continue
                summary = _summarize_tmdb_item(
                    payload, media_type=row.media_type, library_map=lib_map, source="cache"  # type: ignore[arg-type]
                )
                if summary:
                    seen_keys.add(rkey)
                    results.append(summary)
                    if source == "local_fallback" and seed == 0 and len(results) >= 24:
                        break

        if seed > 0 and len(results) > 1:
            random.Random(seed).shuffle(results)
        if temp_skip:
            fresh = [s for s in results if (s.tmdb_id, s.media_type) not in temp_skip]
            if len(fresh) < min(20, len(results)):
                fresh.extend(s for s in results if (s.tmdb_id, s.media_type) in temp_skip)
            results = fresh

        return TrendingResponse(
            results=results[:24],
            source=source,
            tmdb_configured=self.settings.tmdb_configured,
        )
