from dataclasses import dataclass
import json
import logging
import re
import secrets
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    MediaCache,
    MediaServerInventory,
    MediaServerToken,
    ScrobbleEvent,
    UserLibrary,
    utcnow,
)
from app.schemas.media import MediaType
from app.schemas.scrobble import (
    CollectionPartItem,
    MediaServerTokenResponse,
    MovieCollectionResponse,
    ScrobbleEventResponse,
    ScrobbleResultResponse,
    ServerType,
)
from app.schemas.tracking import EpisodeWatchRequest, RewatchCompleteRequest
from app.services.media_service import MediaService
from app.services.tracking_service import TrackingService

logger = logging.getLogger(__name__)


@dataclass
class ParsedScrobble:
    event_name: str
    action: str  # "watch" | "inventory_add" | "ignore"
    media_type: Optional[MediaType]
    title: str
    tmdb_id: Optional[int] = None
    imdb_id: Optional[str] = None
    tvdb_id: Optional[int] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None


def _parse_int(val: Any) -> Optional[int]:
    if val in (None, ""):
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def _extract_plex_guid_ids(guids: Any) -> tuple[Optional[int], Optional[str], Optional[int]]:
    tmdb_id = None
    imdb_id = None
    tvdb_id = None
    if not isinstance(guids, list):
        return None, None, None
    for g in guids:
        raw = g.get("id") if isinstance(g, dict) else str(g)
        if not raw:
            continue
        if "tmdb://" in raw:
            m = re.search(r"tmdb://(\d+)", raw)
            if m:
                tmdb_id = int(m.group(1))
        elif "imdb://" in raw:
            m = re.search(r"imdb://(tt\d+)", raw)
            if m:
                imdb_id = m.group(1)
        elif "tvdb://" in raw:
            m = re.search(r"tvdb://(\d+)", raw)
            if m:
                tvdb_id = int(m.group(1))
    return tmdb_id, imdb_id, tvdb_id


def parse_scrobble_payload(server_type: ServerType, payload: dict[str, Any]) -> ParsedScrobble:
    if server_type == "plex":
        event = str(payload.get("event") or "unknown")
        meta = payload.get("Metadata") or {}
        plex_type = str(meta.get("type") or "").lower()
        tmdb_id, imdb_id, tvdb_id = _extract_plex_guid_ids(meta.get("Guid"))

        if plex_type == "episode":
            title = meta.get("grandparentTitle") or meta.get("title") or "Unknown Episode"
            mtype: Optional[MediaType] = "tv"
            s_num = _parse_int(meta.get("parentIndex"))
            e_num = _parse_int(meta.get("index"))
        elif plex_type in ("movie", "show"):
            title = meta.get("title") or "Unknown Title"
            mtype = "tv" if plex_type == "show" else "movie"
            s_num = e_num = None
        else:
            title = meta.get("title") or "Unknown"
            mtype = None
            s_num = e_num = None

        if event == "media.scrobble":
            action = "watch"
        elif event == "library.new":
            action = "inventory_add"
        else:
            action = "ignore"

        return ParsedScrobble(
            event_name=event,
            action=action,
            media_type=mtype,
            title=title,
            tmdb_id=tmdb_id,
            imdb_id=imdb_id,
            tvdb_id=tvdb_id,
            season_number=s_num,
            episode_number=e_num,
        )

    # Jellyfin & Emby share near-identical webhook structures
    if server_type == "jellyfin":
        notif_type = str(payload.get("NotificationType") or payload.get("Event") or "")
        item = payload.get("Item") or payload
        played_complete = bool(payload.get("PlayedToCompletion", True))
        item_type = str(item.get("Type") or payload.get("ItemType") or "").lower()
        providers = item.get("ProviderIds") or payload.get("ProviderIds") or {}

        tmdb_id = _parse_int(providers.get("Tmdb") or payload.get("Provider_tmdb"))
        imdb_id = providers.get("Imdb") or payload.get("Provider_imdb")
        tvdb_id = _parse_int(providers.get("Tvdb") or payload.get("Provider_tvdb"))

        if item_type == "episode":
            title = item.get("SeriesName") or payload.get("SeriesName") or item.get("Name") or "Unknown"
            mtype = "tv"
            s_num = _parse_int(item.get("ParentIndexNumber") or payload.get("SeasonNumber"))
            e_num = _parse_int(item.get("IndexNumber") or payload.get("EpisodeNumber"))
        elif item_type in ("movie", "series"):
            title = item.get("Name") or payload.get("Name") or "Unknown"
            mtype = "tv" if item_type == "series" else "movie"
            s_num = e_num = None
        else:
            title = item.get("Name") or payload.get("Name") or "Unknown"
            mtype = None
            s_num = e_num = None

        if notif_type in ("PlaybackStop", "playback.stop", "UserDataSaved") and played_complete:
            action = "watch"
        elif notif_type in ("ItemAdded", "library.new"):
            action = "inventory_add"
        else:
            action = "ignore"

        return ParsedScrobble(
            event_name=notif_type or "unknown",
            action=action,
            media_type=mtype,
            title=title,
            tmdb_id=tmdb_id,
            imdb_id=imdb_id,
            tvdb_id=tvdb_id,
            season_number=s_num,
            episode_number=e_num,
        )

    if server_type == "generic":
        ev = str(payload.get("action") or payload.get("event") or "stop").lower()
        prog = float(payload.get("progress") or 0)
        mtype_raw = str(payload.get("media_type") or "movie").lower()
        mtype_g: Optional[MediaType] = "tv" if mtype_raw in ("tv", "episode", "show", "series") else "movie"
        s_num = _parse_int(payload.get("season_number"))
        e_num = _parse_int(payload.get("episode_number"))
        if s_num is not None and e_num is not None:
            mtype_g = "tv"
        action_g: Literal["watch", "inventory_add", "ignore"] = (
            "watch" if (ev in ("stop", "scrobble", "watched") or prog >= 90.0) else "ignore"
        )
        return ParsedScrobble(
            event_name=f"generic.{ev}",
            action=action_g,
            media_type=mtype_g,
            title=str(payload.get("title") or "Unknown"),
            tmdb_id=_parse_int(payload.get("tmdb_id")),
            imdb_id=payload.get("imdb_id"),
            tvdb_id=_parse_int(payload.get("tvdb_id")),
            season_number=s_num,
            episode_number=e_num,
        )

    # Emby
    event = str(payload.get("Event") or payload.get("NotificationType") or "")
    item = payload.get("Item") or {}
    playback_info = payload.get("PlaybackInfo") or {}
    played_complete = bool(playback_info.get("PlayedToCompletion", True))
    item_type = str(item.get("Type") or "").lower()
    providers = item.get("ProviderIds") or {}

    tmdb_id = _parse_int(providers.get("Tmdb"))
    imdb_id = providers.get("Imdb")
    tvdb_id = _parse_int(providers.get("Tvdb"))

    if item_type == "episode":
        title = item.get("SeriesName") or item.get("Name") or "Unknown"
        mtype = "tv"
        s_num = _parse_int(item.get("ParentIndexNumber"))
        e_num = _parse_int(item.get("IndexNumber"))
    elif item_type in ("movie", "series"):
        title = item.get("Name") or "Unknown"
        mtype = "tv" if item_type == "series" else "movie"
        s_num = e_num = None
    else:
        title = item.get("Name") or "Unknown"
        mtype = None
        s_num = e_num = None

    if event in ("playback.stop", "PlaybackStop") and played_complete:
        action = "watch"
    elif event in ("library.new", "ItemAdded"):
        action = "inventory_add"
    else:
        action = "ignore"

    return ParsedScrobble(
        event_name=event or "unknown",
        action=action,
        media_type=mtype,
        title=title,
        tmdb_id=tmdb_id,
        imdb_id=imdb_id,
        tvdb_id=tvdb_id,
        season_number=s_num,
        episode_number=e_num,
    )


class ScrobbleService:
    """Manages media-server webhook tokens, scrobbles, inventory badges, and movie collections."""

    def __init__(self, media_service: MediaService, tracking_service: TrackingService) -> None:
        self.media_service = media_service
        self.tracking_service = tracking_service

    def _token_to_response(self, row: MediaServerToken) -> MediaServerTokenResponse:
        return MediaServerTokenResponse(
            id=row.id,
            server_type=row.server_type,  # type: ignore[arg-type]
            name=row.name,
            webhook_token=row.webhook_token,
            webhook_path=f"/api/scrobble/{row.server_type}/{row.webhook_token}",
            last_scrobble_at=row.last_scrobble_at,
            created_at=row.created_at,
        )

    async def list_tokens(self, db: AsyncSession, user_id: int) -> list[MediaServerTokenResponse]:
        rows = (
            await db.execute(
                select(MediaServerToken)
                .where(MediaServerToken.user_id == user_id)
                .order_by(MediaServerToken.created_at.desc())
            )
        ).scalars().all()
        return [self._token_to_response(r) for r in rows]

    async def create_token(
        self, db: AsyncSession, user_id: int, server_type: ServerType, name: str
    ) -> MediaServerTokenResponse:
        row = MediaServerToken(
            user_id=user_id,
            server_type=server_type,
            name=name.strip(),
            webhook_token=secrets.token_urlsafe(24),
            created_at=utcnow(),
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
        return self._token_to_response(row)

    async def delete_token(self, db: AsyncSession, user_id: int, token_id: int) -> bool:
        row = (
            await db.execute(
                select(MediaServerToken).where(
                    MediaServerToken.id == token_id, MediaServerToken.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return False
        await db.delete(row)
        await db.commit()
        return True

    async def list_events(self, db: AsyncSession, user_id: int) -> list[ScrobbleEventResponse]:
        rows = (
            await db.execute(
                select(ScrobbleEvent)
                .where(ScrobbleEvent.user_id == user_id)
                .order_by(ScrobbleEvent.received_at.desc())
                .limit(30)
            )
        ).scalars().all()
        return [ScrobbleEventResponse.model_validate(r, from_attributes=True) for r in rows]

    async def _resolve_media(
        self, db: AsyncSession, cache_db: AsyncSession, parsed: ParsedScrobble
    ) -> tuple[Optional[int], Optional[MediaType]]:
        if parsed.tmdb_id and parsed.media_type:
            return parsed.tmdb_id, parsed.media_type

        if parsed.imdb_id:
            mc = (
                await cache_db.execute(select(MediaCache).where(MediaCache.imdb_id == parsed.imdb_id).limit(1))
            ).scalar_one_or_none()
            if mc:
                return mc.tmdb_id, mc.media_type  # type: ignore[return-value]
            if self.media_service.settings.tmdb_configured:
                resp = await self.media_service.tmdb_client.get_json(
                    f"/find/{parsed.imdb_id}", params={"external_source": "imdb_id"}
                )
                for key, mtype in (("movie_results", "movie"), ("tv_results", "tv")):
                    hits = (resp.data or {}).get(key) or []
                    if hits:
                        return int(hits[0]["id"]), mtype  # type: ignore[return-value]

        if parsed.tvdb_id:
            mc = (
                await cache_db.execute(select(MediaCache).where(MediaCache.tvdb_id == parsed.tvdb_id).limit(1))
            ).scalar_one_or_none()
            if mc:
                return mc.tmdb_id, mc.media_type  # type: ignore[return-value]
            if self.media_service.settings.tmdb_configured:
                resp = await self.media_service.tmdb_client.get_json(
                    f"/find/{parsed.tvdb_id}", params={"external_source": "tvdb_id"}
                )
                hits = (resp.data or {}).get("tv_results") or []
                if hits:
                    return int(hits[0]["id"]), "tv"

        if parsed.title:
            local = await self.media_service.search_local_fts(db, cache_db, parsed.title, limit=3)
            for hit in local:
                if parsed.media_type is None or hit.media_type == parsed.media_type:
                    return hit.tmdb_id, hit.media_type
            if self.media_service.settings.tmdb_configured:
                sr = await self.media_service.search_media(db, cache_db, parsed.title, local_only=False)
                for hit in sr.remote_results:
                    if parsed.media_type is None or hit.media_type == parsed.media_type:
                        return hit.tmdb_id, hit.media_type

        return None, None

    async def process_webhook(
        self, db: AsyncSession, cache_db: AsyncSession, token_row: MediaServerToken, raw_payload: dict[str, Any]
    ) -> ScrobbleResultResponse:
        parsed = parse_scrobble_payload(token_row.server_type, raw_payload)  # type: ignore[arg-type]
        now = utcnow()
        token_row.last_scrobble_at = now

        if parsed.action == "ignore" or parsed.media_type is None:
            db.add(
                ScrobbleEvent(
                    user_id=token_row.user_id,
                    server_type=token_row.server_type,
                    event_name=parsed.event_name,
                    title=parsed.title,
                    status="ignored",
                    received_at=now,
                )
            )
            await db.commit()
            return ScrobbleResultResponse(status="ignored", event_name=parsed.event_name, title=parsed.title)

        tid, mtype = await self._resolve_media(db, cache_db, parsed)
        if not tid or not mtype:
            db.add(
                ScrobbleEvent(
                    user_id=token_row.user_id,
                    server_type=token_row.server_type,
                    event_name=parsed.event_name,
                    title=parsed.title,
                    season_number=parsed.season_number,
                    episode_number=parsed.episode_number,
                    status="unmatched",
                    received_at=now,
                )
            )
            await db.commit()
            return ScrobbleResultResponse(status="unmatched", event_name=parsed.event_name, title=parsed.title)

        # Record in user's Media Server inventory ("In My Library" badge!)
        inv = (
            await db.execute(
                select(MediaServerInventory).where(
                    MediaServerInventory.user_id == token_row.user_id,
                    MediaServerInventory.tmdb_id == tid,
                    MediaServerInventory.media_type == mtype,
                    MediaServerInventory.server_type == token_row.server_type,
                )
            )
        ).scalar_one_or_none()
        if inv is None:
            db.add(
                MediaServerInventory(
                    user_id=token_row.user_id,
                    tmdb_id=tid,
                    media_type=mtype,
                    server_type=token_row.server_type,
                    title=parsed.title,
                    added_at=now,
                )
            )

        if parsed.action == "watch":
            if mtype == "tv" and parsed.season_number is not None and parsed.episode_number is not None:
                await self.tracking_service.watch_episode(
                    db,
                    cache_db,
                    token_row.user_id,
                    EpisodeWatchRequest(
                        tmdb_id=tid,
                        season_number=parsed.season_number,
                        episode_number=parsed.episode_number,
                    ),
                )
            elif mtype == "movie":
                await self.tracking_service.complete_watch_cycle(
                    db, cache_db, token_row.user_id, "movie", tid, RewatchCompleteRequest()
                )

        db.add(
            ScrobbleEvent(
                user_id=token_row.user_id,
                server_type=token_row.server_type,
                event_name=parsed.event_name,
                title=parsed.title,
                tmdb_id=tid,
                media_type=mtype,
                season_number=parsed.season_number,
                episode_number=parsed.episode_number,
                status="matched",
                received_at=now,
            )
        )
        await db.commit()
        return ScrobbleResultResponse(
            status="matched",
            event_name=parsed.event_name,
            title=parsed.title,
            tmdb_id=tid,
            media_type=mtype,
            season_number=parsed.season_number,
            episode_number=parsed.episode_number,
        )

    async def get_movie_collection(
        self, db: AsyncSession, cache_db: AsyncSession, tmdb_id: int, user_id: int
    ) -> Optional[MovieCollectionResponse]:
        mc = await cache_db.get(MediaCache, (tmdb_id, "movie"))
        if mc is None:
            return None
        payload = json.loads(mc.payload_json)
        col = payload.get("belongs_to_collection")
        if not isinstance(col, dict) or not col.get("id"):
            return None

        col_id = int(col["id"])
        col_name = col.get("name") or "Franchise"

        if not self.media_service.settings.tmdb_configured:
            return MovieCollectionResponse(collection_id=col_id, name=col_name, parts=[])

        resp = await self.media_service.tmdb_client.get_json(f"/collection/{col_id}", use_trending_cache=True)
        raw_parts = (resp.data or {}).get("parts") or []
        raw_parts.sort(key=lambda p: p.get("release_date") or "9999-12-31")

        lib_rows = (
            await db.execute(
                select(UserLibrary.tmdb_id, UserLibrary.status).where(
                    UserLibrary.user_id == user_id, UserLibrary.media_type == "movie"
                )
            )
        ).all()
        lib_map = {int(r[0]): r[1] for r in lib_rows}

        parts = [
            CollectionPartItem(
                tmdb_id=int(p["id"]),
                title=p.get("title") or "Untitled",
                poster_path=p.get("poster_path"),
                release_date=p.get("release_date"),
                vote_average=round(float(p.get("vote_average") or 0.0), 1),
                in_library=int(p["id"]) in lib_map,
                library_status=lib_map.get(int(p["id"])),
            )
            for p in raw_parts
            if p.get("id")
        ]
        return MovieCollectionResponse(collection_id=col_id, name=col_name, parts=parts)
