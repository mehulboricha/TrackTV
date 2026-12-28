import asyncio
from datetime import timedelta
import gzip
import json
import logging
from pathlib import Path
import sqlite3
import tempfile
from typing import Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import ImdbRating, MediaCache, NotificationChannel, SyncState, UserLibrary, ensure_utc, utcnow
from app.services.media_service import APPEND_DETAIL_PARAMS, MediaService

logger = logging.getLogger(__name__)

IMDB_RATINGS_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
IMDB_ERROR_COOLDOWN_MINUTES = 60
_imdb_sync_lock = asyncio.Lock()


def _load_imdb_tsv_gz_sync(db_path: Path, gz_path: Path) -> int:
    """Stream-parse IMDb title.ratings.tsv.gz in 5,000-row batches for minimal Pi 4 RAM."""
    now_iso = utcnow().isoformat()
    conn = sqlite3.connect(str(db_path), timeout=30)
    inserted = 0
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        batch: list[tuple[str, float, int, str]] = []
        with gzip.open(gz_path, mode="rt", encoding="utf-8", errors="replace") as fh:
            header = fh.readline()
            if not header:
                return 0
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 3:
                    continue
                tconst, avg_s, votes_s = parts[0], parts[1], parts[2]
                if not tconst.startswith("tt"):
                    continue
                try:
                    avg = float(avg_s)
                    votes = int(votes_s)
                except ValueError:
                    continue
                batch.append((tconst, avg, votes, now_iso))
                if len(batch) >= 5000:
                    conn.executemany(
                        "INSERT OR REPLACE INTO imdb_ratings (tconst, average_rating, num_votes, updated_at) VALUES (?, ?, ?, ?)",
                        batch,
                    )
                    conn.commit()
                    inserted += len(batch)
                    batch.clear()
            if batch:
                conn.executemany(
                    "INSERT OR REPLACE INTO imdb_ratings (tconst, average_rating, num_votes, updated_at) VALUES (?, ?, ?, ?)",
                    batch,
                )
                conn.commit()
                inserted += len(batch)
    finally:
        conn.close()
    return inserted


async def _set_sync_state(db: AsyncSession, key: str, status: str, details: dict) -> None:
    row = await db.get(SyncState, key)
    now = utcnow()
    if row is None:
        row = SyncState(key=key, last_run_at=now, status=status, details_json=json.dumps(details))
        db.add(row)
    else:
        row.last_run_at = now
        row.status = status
        row.details_json = json.dumps(details)
    await db.commit()


async def _download_imdb_gz(
    dest: Path, etag: Optional[str] = None, last_modified: Optional[str] = None
) -> tuple[bool, Optional[str], Optional[str]]:
    """Download title.ratings.tsv.gz conditionally with IPv4 fallback for hotspots. Returns (downloaded, etag, last_modified)."""
    req_headers: dict[str, str] = {}
    if etag:
        req_headers["If-None-Match"] = etag
    if last_modified:
        req_headers["If-Modified-Since"] = last_modified

    timeout = httpx.Timeout(connect=8.0, read=120.0, write=10.0, pool=8.0)

    async def _attempt(transport: Optional[httpx.AsyncHTTPTransport] = None) -> tuple[bool, Optional[str], Optional[str]]:
        async with httpx.AsyncClient(timeout=timeout, transport=transport, follow_redirects=True) as client:
            async with client.stream("GET", IMDB_RATINGS_URL, headers=req_headers) as resp:
                if resp.status_code == 304:
                    return False, resp.headers.get("ETag") or etag, resp.headers.get("Last-Modified") or last_modified
                resp.raise_for_status()
                with dest.open("wb") as out:
                    async for chunk in resp.aiter_bytes(chunk_size=65536):
                        out.write(chunk)
                return True, resp.headers.get("ETag"), resp.headers.get("Last-Modified")

    try:
        return await _attempt()
    except (httpx.ConnectTimeout, httpx.ConnectError):
        return await _attempt(httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=1))


async def run_imdb_bulk_sync(
    settings: Settings,
    cache_session_factory: async_sessionmaker[AsyncSession],
    raw_gz_bytes: Optional[bytes] = None,
    force: bool = True,
) -> int:
    async with _imdb_sync_lock:
        with tempfile.NamedTemporaryFile(prefix="imdb-ratings-", suffix=".tsv.gz", delete=False) as tf:
            tmp_gz = Path(tf.name)
        try:
            prev_etag: Optional[str] = None
            prev_lm: Optional[str] = None
            existing_count = 0
            async with cache_session_factory() as cache_db:
                existing_count = int(
                    (await cache_db.execute(select(func.count()).select_from(ImdbRating))).scalar_one()
                )
                prev_row = await cache_db.get(SyncState, "imdb_ratings_last_sync")
                if prev_row and not force:
                    try:
                        meta = json.loads(prev_row.details_json)
                        prev_etag = meta.get("etag")
                        prev_lm = meta.get("last_modified")
                    except Exception:
                        pass

            if raw_gz_bytes is not None:
                tmp_gz.write_bytes(raw_gz_bytes)
                new_etag, new_lm = None, None
                downloaded = True
            else:
                downloaded, new_etag, new_lm = await _download_imdb_gz(
                    tmp_gz,
                    etag=prev_etag if existing_count > 0 else None,
                    last_modified=prev_lm if existing_count > 0 else None,
                )

            if not downloaded and existing_count > 0:
                async with cache_session_factory() as cache_db:
                    await _set_sync_state(
                        cache_db,
                        "imdb_ratings_last_sync",
                        "ok",
                        {
                            "rows_loaded": existing_count,
                            "etag": new_etag,
                            "last_modified": new_lm,
                            "not_modified": True,
                        },
                    )
                logger.info("IMDb dataset unchanged (304 Not Modified); kept %d existing rows", existing_count)
                return existing_count

            count = await asyncio.to_thread(_load_imdb_tsv_gz_sync, settings.cache_db_path, tmp_gz)
            async with cache_session_factory() as cache_db:
                await _set_sync_state(
                    cache_db,
                    "imdb_ratings_last_sync",
                    "ok",
                    {
                        "rows_loaded": count,
                        "etag": new_etag,
                        "last_modified": new_lm,
                        "not_modified": False,
                    },
                )
            logger.info("IMDb bulk sync complete: %d rows indexed", count)
            return count
        except Exception as exc:
            logger.warning("IMDb bulk sync failed: %s", exc)
            async with cache_session_factory() as cache_db:
                await _set_sync_state(cache_db, "imdb_ratings_last_sync", "error", {"error": str(exc)})
            raise
        finally:
            tmp_gz.unlink(missing_ok=True)


async def maybe_sync_imdb_on_startup(
    settings: Settings,
    cache_session_factory: async_sessionmaker[AsyncSession],
    delay_seconds: float = 4.0,
) -> Optional[int]:
    """Run non-blocking IMDb sync on container startup only if cache is empty or expired (> interval)."""
    try:
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)

        async with cache_session_factory() as cache_db:
            existing_count = int(
                (await cache_db.execute(select(func.count()).select_from(ImdbRating))).scalar_one()
            )
            state_row = await cache_db.get(SyncState, "imdb_ratings_last_sync")

        now = utcnow()
        if state_row is not None and state_row.last_run_at is not None:
            last_dt = ensure_utc(state_row.last_run_at)
            if last_dt is not None:
                if state_row.status == "ok" and existing_count > 0:
                    if now - last_dt < timedelta(hours=settings.imdb_sync_interval_hours):
                        logger.info(
                            "Skipping startup IMDb sync (%d rows cached; synced %.1fh ago < %dh TTL)",
                            existing_count,
                            (now - last_dt).total_seconds() / 3600.0,
                            settings.imdb_sync_interval_hours,
                        )
                        return None
                elif state_row.status == "error":
                    if now - last_dt < timedelta(minutes=IMDB_ERROR_COOLDOWN_MINUTES):
                        logger.info("Skipping startup IMDb sync (error cooldown active)")
                        return None

        logger.info("Triggering automatic startup IMDb ratings sync (interval=%dh)", settings.imdb_sync_interval_hours)
        return await run_imdb_bulk_sync(settings, cache_session_factory, force=False)
    except asyncio.CancelledError:
        return None
    except Exception as exc:
        logger.debug("Startup IMDb sync skipped/failed cleanly: %s", exc)
        return None


async def run_returning_tv_changes_sync(
    media_service: MediaService,
    session_factory: async_sessionmaker[AsyncSession],
    cache_session_factory: async_sessionmaker[AsyncSession],
    calendar_service=None,
) -> dict:
    """Call TMDB /tv/changes once and intersect with active Returning Series in user_library."""
    if not media_service.tmdb_client.allow_background_calls():
        return {"skipped": True, "reason": "tmdb_not_configured_or_circuit_open"}

    async with session_factory() as db, cache_session_factory() as cache_db:
        lib_tv_ids = set(
            (
                await db.execute(
                    select(UserLibrary.tmdb_id)
                    .where(UserLibrary.media_type == "tv")
                    .distinct()
                )
            ).scalars().all()
        )
        if not lib_tv_ids:
            await _set_sync_state(cache_db, "tv_changes_last_sync", "ok", {"checked": 0, "refreshed": 0})
            return {"checked": 0, "refreshed": 0}

        active_shows = (
            await cache_db.execute(
                select(MediaCache.tmdb_id, MediaCache.status).where(
                    MediaCache.media_type == "tv",
                    MediaCache.tmdb_id.in_(lib_tv_ids),
                    MediaCache.status.in_(("Returning Series", "In Production", "Planned")),
                )
            )
        ).all()
        active_map = {int(r[0]): r[1] for r in active_shows}
        if not active_map:
            await _set_sync_state(cache_db, "tv_changes_last_sync", "ok", {"checked": 0, "refreshed": 0})
            return {"checked": 0, "refreshed": 0}

        resp = await media_service.tmdb_client.get_json("/tv/changes", params={"page": 1})
        changed_ids = {
            int(item["id"])
            for item in ((resp.data or {}).get("results") or [])
            if isinstance(item, dict) and item.get("id") and not item.get("adult")
        }
        to_refresh = sorted(set(active_map.keys()) & changed_ids)
        refreshed = 0
        status_transitions: list[tuple[int, str, str, str]] = []

        for tid in to_refresh:
            old_status = active_map[tid]
            try:
                detail_resp = await media_service.tmdb_client.get_json(
                    f"/tv/{tid}", params={"append_to_response": APPEND_DETAIL_PARAMS}
                )
                if detail_resp.data:
                    await media_service._upsert_media_cache(cache_db, tid, "tv", detail_resp.data, detail_resp.etag)
                    refreshed += 1
                    new_status = detail_resp.data.get("status") or old_status
                    if new_status != old_status:
                        title = detail_resp.data.get("name") or f"TV #{tid}"
                        status_transitions.append((tid, title, old_status, new_status))
            except Exception as exc:
                logger.debug("Skipping refresh for changed TV %s: %s", tid, exc)

        if status_transitions and calendar_service is not None:
            for tid, title, old_s, new_s in status_transitions:
                user_ids = (
                    await db.execute(
                        select(UserLibrary.user_id).where(
                            UserLibrary.tmdb_id == tid, UserLibrary.media_type == "tv"
                        )
                    )
                ).scalars().all()
                for uid in user_ids:
                    channels = (
                        await db.execute(
                            select(NotificationChannel).where(
                                NotificationChannel.user_id == uid,
                                NotificationChannel.is_active.is_(True),
                                NotificationChannel.notify_status_changes.is_(True),
                            )
                        )
                    ).scalars().all()
                    for ch in channels:
                        await calendar_service.send_channel_notification(
                            db, ch, f"TrackTV Status Update: {title}", f"{title} changed from {old_s} to {new_s}."
                        )

        summary = {"checked": len(active_map), "refreshed": refreshed, "status_changes": len(status_transitions)}
        await _set_sync_state(cache_db, "tv_changes_last_sync", "ok", summary)
        return summary


async def get_sync_status(cache_db: AsyncSession) -> dict:
    count = int((await cache_db.execute(select(func.count()).select_from(ImdbRating))).scalar_one())
    imdb_row = await cache_db.get(SyncState, "imdb_ratings_last_sync")
    tv_row = await cache_db.get(SyncState, "tv_changes_last_sync")
    return {
        "imdb_ratings_count": count,
        "imdb_last_sync": {
            "last_run_at": imdb_row.last_run_at.isoformat() if imdb_row and imdb_row.last_run_at else None,
            "status": imdb_row.status,
            "details": json.loads(imdb_row.details_json),
        }
        if imdb_row
        else None,
        "tv_changes_last_sync": {
            "last_run_at": tv_row.last_run_at.isoformat() if tv_row and tv_row.last_run_at else None,
            "status": tv_row.status,
            "details": json.loads(tv_row.details_json),
        }
        if tv_row
        else None,
    }
