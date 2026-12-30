import asyncio
import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import gzip
from io import BytesIO, StringIO
import json
import logging
from pathlib import Path
from typing import Any, Optional
import uuid
import xml.etree.ElementTree as ET
import zipfile

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings
from app.db.models import (
    CustomList,
    CustomListItem,
    EpisodeLog,
    ImportJob,
    MediaCache,
    RewatchCycle,
    UserLibrary,
    utcnow,
)
from app.schemas.media import MediaType
from app.schemas.importers import ImportJobResponse
from app.services.media_service import MediaService
from app.services.user_cache import invalidate_user_cache
from app.services.tmdb_client import TokenBucketRateLimiter

logger = logging.getLogger(__name__)


@dataclass
class NormalizedEpisode:
    season_number: int
    episode_number: int
    watched_at: Optional[datetime] = None


@dataclass
class NormalizedImportEntry:
    title: str
    media_type: Optional[MediaType] = None
    year: Optional[int] = None
    tmdb_id: Optional[int] = None
    imdb_id: Optional[str] = None
    tvdb_id: Optional[int] = None
    status: str = "Completed"
    rating: Optional[float] = None
    notes: Optional[str] = None
    episodes: list[NormalizedEpisode] = field(default_factory=list)
    watched_episode_count: Optional[int] = None
    list_names: list[str] = field(default_factory=list)


def _scale_10_to_5(raw_val: Any) -> Optional[float]:
    if raw_val in (None, "", "0", 0):
        return None
    try:
        num = float(raw_val)
    except (TypeError, ValueError):
        return None
    if num <= 0:
        return None
    if num > 5.0:
        num = num / 2.0
    return max(0.5, min(5.0, round(num * 2.0) / 2.0))


def _parse_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    txt = str(raw).strip()
    if not txt or txt == "0000-00-00":
        return None
    for fmt in (
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            dt = datetime.strptime(txt[:26], fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_int(val: Any) -> Optional[int]:
    if val in (None, ""):
        return None
    try:
        return int(float(str(val).strip()))
    except (TypeError, ValueError):
        return None


def _read_csv_rows(raw_bytes: bytes) -> list[dict[str, str]]:
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(StringIO(text))
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def _detect_format(filename: str, raw_bytes: bytes) -> str:
    lower = filename.lower()
    if lower.endswith(".xml") or lower.endswith(".xml.gz"):
        return "mal_xml"
    if lower.endswith(".zip"):
        with zipfile.ZipFile(BytesIO(raw_bytes)) as zf:
            names = [n.lower() for n in zf.namelist()]
            if any("tracking-prod-records" in n or "shows.json" in n for n in names):
                return "tvtime_gdpr"
            if any("watched.csv" in n or "diary.csv" in n for n in names):
                return "letterboxd"
            if any("watched-movies.json" in n or "watched-shows.json" in n or "history.json" in n for n in names):
                return "trakt_json"
            if any("simkl" in n for n in names):
                return "simkl"
            return "tvtime_gdpr"
    if lower.endswith(".json"):
        try:
            parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
            if isinstance(parsed, dict) and "tracktv_backup_version" in parsed:
                return "tracktv_json"
            if isinstance(parsed, dict) and ("movies" in parsed or "shows" in parsed or "anime" in parsed):
                return "simkl"
            return "trakt_json"
        except Exception:
            return "trakt_json"
    # CSV detection by header
    first_line = raw_bytes.decode("utf-8-sig", errors="replace").splitlines()[0:1]
    hdr = (first_line[0] if first_line else "").lower()
    if "const" in hdr and ("title type" in hdr or "your rating" in hdr):
        return "imdb_csv"
    if "tvdb" in hdr or "episode_number" in hdr or "series_name" in hdr:
        return "tvtime_gdpr"
    if "letterboxd uri" in hdr or ("name" in hdr and "year" in hdr and "rating" in hdr):
        return "letterboxd"
    return "imdb_csv"


def parse_import_payload(source_format: str, filename: str, raw_bytes: bytes) -> tuple[str, list[NormalizedImportEntry]]:
    fmt = _detect_format(filename, raw_bytes) if source_format == "auto" else source_format
    entries: list[NormalizedImportEntry] = []

    if fmt == "tvtime_gdpr":
        entries = _parse_tvtime(raw_bytes, filename)
    elif fmt == "imdb_csv":
        entries = _parse_imdb_csv(raw_bytes)
    elif fmt == "letterboxd":
        entries = _parse_letterboxd(raw_bytes)
    elif fmt == "trakt_json":
        entries = _parse_trakt(raw_bytes)
    elif fmt == "simkl":
        entries = _parse_simkl(raw_bytes)
    elif fmt == "mal_xml":
        entries = _parse_mal_xml(raw_bytes)
    elif fmt == "tracktv_json":
        entries = _parse_tracktv_backup(raw_bytes)
    else:
        raise ValueError(f"Unsupported import format: {fmt}")

    return fmt, entries


def _parse_tvtime(raw_bytes: bytes, filename: str) -> list[NormalizedImportEntry]:
    files: dict[str, bytes] = {}
    if filename.lower().endswith(".zip") or raw_bytes[:2] == b"PK":
        with zipfile.ZipFile(BytesIO(raw_bytes)) as zf:
            for name in zf.namelist():
                if not name.endswith("/"):
                    files[Path(name).name.lower()] = zf.read(name)
    else:
        files[Path(filename).name.lower()] = raw_bytes

    by_key: dict[str, NormalizedImportEntry] = {}

    for fname, content in files.items():
        if fname.endswith(".csv"):
            for row in _read_csv_rows(content):
                tvdb_id = _parse_int(row.get("tvdb_id") or row.get("series_id") or row.get("show_id"))
                title = row.get("series_name") or row.get("show_name") or row.get("title") or row.get("movie_name") or ""
                if not title and not tvdb_id:
                    continue
                is_movie = bool(row.get("movie_name")) or row.get("type", "").lower() == "movie"
                mtype: MediaType = "movie" if is_movie else "tv"
                key = f"{mtype}:tvdb:{tvdb_id}" if tvdb_id else f"{mtype}:title:{title.lower()}"
                entry = by_key.get(key)
                if entry is None:
                    raw_status = (row.get("status") or "").lower()
                    status = "Plan to Watch" if ("watchlist" in fname or "later" in raw_status) else "Watching"
                    if "archived" in raw_status or "watched" in raw_status:
                        status = "Completed"
                    entry = NormalizedImportEntry(
                        title=title or f"TVDB #{tvdb_id}",
                        media_type=mtype,
                        tvdb_id=tvdb_id,
                        imdb_id=row.get("imdb_id") or None,
                        status=status,
                        rating=_scale_10_to_5(row.get("rating")),
                    )
                    by_key[key] = entry

                s_num = _parse_int(row.get("season_number") or row.get("season"))
                e_num = _parse_int(row.get("episode_number") or row.get("episode"))
                if s_num is not None and e_num is not None and e_num >= 1:
                    entry.episodes.append(
                        NormalizedEpisode(
                            season_number=s_num,
                            episode_number=e_num,
                            watched_at=_parse_dt(row.get("updated_at") or row.get("watched_at") or row.get("timestamp")),
                        )
                    )
        elif fname.endswith(".json"):
            try:
                data = json.loads(content.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            rows = data if isinstance(data, list) else data.get("shows", []) + data.get("movies", [])
            for item in rows:
                if not isinstance(item, dict):
                    continue
                tvdb_id = _parse_int(item.get("tvdb_id") or item.get("id"))
                title = item.get("name") or item.get("title") or ""
                if not title and not tvdb_id:
                    continue
                mtype = "movie" if "movies" in fname else "tv"
                key = f"{mtype}:tvdb:{tvdb_id}" if tvdb_id else f"{mtype}:title:{title.lower()}"
                entry = by_key.setdefault(
                    key,
                    NormalizedImportEntry(
                        title=title or f"TVDB #{tvdb_id}",
                        media_type=mtype,
                        tvdb_id=tvdb_id,
                        status="Completed" if item.get("watched") else "Watching",
                    ),
                )
                for ep in item.get("episodes") or []:
                    s_num = _parse_int(ep.get("season_number") or ep.get("season"))
                    e_num = _parse_int(ep.get("episode_number") or ep.get("number"))
                    if s_num is not None and e_num is not None:
                        entry.episodes.append(
                            NormalizedEpisode(s_num, e_num, _parse_dt(ep.get("watched_at")))
                        )

    return list(by_key.values())


def _parse_imdb_csv(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    entries: list[NormalizedImportEntry] = []
    for row in _read_csv_rows(raw_bytes):
        const = row.get("Const") or row.get("const") or ""
        title = row.get("Title") or row.get("title") or ""
        if not const and not title:
            continue
        t_type = (row.get("Title Type") or row.get("title_type") or "").lower()
        mtype: Optional[MediaType] = "tv" if ("tv" in t_type or "series" in t_type) else ("movie" if "movie" in t_type else None)
        rating = _scale_10_to_5(row.get("Your Rating") or row.get("your_rating"))
        status = "Completed" if rating is not None or row.get("Date Rated") else "Plan to Watch"
        entries.append(
            NormalizedImportEntry(
                title=title or const,
                media_type=mtype,
                year=_parse_int(row.get("Year") or row.get("year")),
                imdb_id=const if const.startswith("tt") else None,
                status=status,
                rating=rating,
            )
        )
    return entries


def _parse_letterboxd(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    files: dict[str, bytes] = {}
    if raw_bytes[:2] == b"PK":
        with zipfile.ZipFile(BytesIO(raw_bytes)) as zf:
            for name in zf.namelist():
                if name.lower().endswith(".csv"):
                    files[name.lower()] = zf.read(name)
    else:
        files["watched.csv"] = raw_bytes

    by_key: dict[str, NormalizedImportEntry] = {}
    for fname, content in files.items():
        base = Path(fname).name
        is_watchlist = "watchlist" in base
        for row in _read_csv_rows(content):
            title = row.get("Name") or row.get("Title") or ""
            if not title:
                continue
            year = _parse_int(row.get("Year"))
            key = f"{title.lower()}:{year or ''}"
            entry = by_key.get(key)
            rating = _scale_10_to_5(row.get("Rating"))
            review = row.get("Review") or None
            if entry is None:
                entry = NormalizedImportEntry(
                    title=title,
                    media_type="movie",
                    year=year,
                    status="Plan to Watch" if is_watchlist else "Completed",
                    rating=rating,
                    notes=review,
                )
                by_key[key] = entry
            else:
                if not is_watchlist:
                    entry.status = "Completed"
                if rating is not None:
                    entry.rating = rating
                if review:
                    entry.notes = review
            if "lists/" in fname:
                entry.list_names.append(Path(fname).stem.replace("-", " ").title())
    return list(by_key.values())


def _parse_trakt(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    files: list[tuple[str, Any]] = []
    if raw_bytes[:2] == b"PK":
        with zipfile.ZipFile(BytesIO(raw_bytes)) as zf:
            for name in zf.namelist():
                if name.lower().endswith(".json"):
                    try:
                        files.append((name.lower(), json.loads(zf.read(name).decode("utf-8", errors="replace"))))
                    except Exception:
                        continue
    else:
        parsed = json.loads(raw_bytes.decode("utf-8", errors="replace"))
        files.append(("trakt.json", parsed))

    by_key: dict[str, NormalizedImportEntry] = {}
    for fname, data in files:
        items = data if isinstance(data, list) else []
        is_watchlist = "watchlist" in fname
        for row in items:
            if not isinstance(row, dict):
                continue
            mtype: MediaType = "tv" if ("show" in row or "episode" in row) else "movie"
            obj = row.get("movie") or row.get("show") or row
            ids = obj.get("ids") or {}
            tmdb_id = _parse_int(ids.get("tmdb"))
            imdb_id = ids.get("imdb")
            tvdb_id = _parse_int(ids.get("tvdb"))
            title = obj.get("title") or obj.get("name") or ""
            if not title and not tmdb_id and not imdb_id:
                continue
            key = f"{mtype}:{tmdb_id or imdb_id or tvdb_id or title.lower()}"
            entry = by_key.get(key)
            if entry is None:
                entry = NormalizedImportEntry(
                    title=title or f"Trakt #{tmdb_id or imdb_id}",
                    media_type=mtype,
                    year=_parse_int(obj.get("year")),
                    tmdb_id=tmdb_id,
                    imdb_id=imdb_id,
                    tvdb_id=tvdb_id,
                    status="Plan to Watch" if is_watchlist else ("Completed" if mtype == "movie" else "Watching"),
                    rating=_scale_10_to_5(row.get("rating")),
                )
                by_key[key] = entry
            elif row.get("rating") is not None:
                entry.rating = _scale_10_to_5(row.get("rating"))

            ep = row.get("episode")
            if isinstance(ep, dict):
                s_num = _parse_int(ep.get("season"))
                e_num = _parse_int(ep.get("number"))
                if s_num is not None and e_num is not None:
                    entry.episodes.append(NormalizedEpisode(s_num, e_num, _parse_dt(row.get("watched_at"))))
            for s in row.get("seasons") or []:
                s_num = _parse_int(s.get("number"))
                if s_num is None:
                    continue
                for ep_item in s.get("episodes") or []:
                    e_num = _parse_int(ep_item.get("number"))
                    if e_num is not None:
                        entry.episodes.append(
                            NormalizedEpisode(s_num, e_num, _parse_dt(ep_item.get("last_watched_at")))
                        )

    return list(by_key.values())


def _parse_simkl(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    entries: list[NormalizedImportEntry] = []
    status_map = {
        "completed": "Completed",
        "watching": "Watching",
        "plantowatch": "Plan to Watch",
        "hold": "On Hold",
        "dropped": "Dropped",
    }
    for bucket, default_mtype in (("movies", "movie"), ("shows", "tv"), ("anime", "tv")):
        for row in data.get(bucket) or []:
            obj = row.get("movie") or row.get("show") or row
            ids = obj.get("ids") or {}
            title = obj.get("title") or ""
            if not title and not ids:
                continue
            raw_st = str(row.get("status") or "completed").lower()
            entries.append(
                NormalizedImportEntry(
                    title=title or "Simkl Title",
                    media_type=default_mtype,  # type: ignore[arg-type]
                    year=_parse_int(obj.get("year")),
                    tmdb_id=_parse_int(ids.get("tmdb")),
                    imdb_id=ids.get("imdb"),
                    tvdb_id=_parse_int(ids.get("tvdb")),
                    status=status_map.get(raw_st, "Completed"),
                    rating=_scale_10_to_5(row.get("user_rating") or row.get("rating")),
                )
            )
    return entries


def _parse_mal_xml(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    xml_bytes = gzip.decompress(raw_bytes) if raw_bytes[:2] == b"\x1f\x8b" else raw_bytes
    root = ET.fromstring(xml_bytes)
    status_map = {
        "Completed": "Completed",
        "Watching": "Watching",
        "Plan to Watch": "Plan to Watch",
        "On-Hold": "On Hold",
        "Dropped": "Dropped",
    }
    entries: list[NormalizedImportEntry] = []
    for node in root.findall("anime"):
        title = (node.findtext("series_title") or "").strip()
        if not title:
            continue
        series_type = (node.findtext("series_type") or "").strip().lower()
        mtype: MediaType = "movie" if series_type == "movie" else "tv"
        raw_status = (node.findtext("my_status") or "Plan to Watch").strip()
        watched_eps = _parse_int(node.findtext("my_watched_episodes"))
        entries.append(
            NormalizedImportEntry(
                title=title,
                media_type=mtype,
                status=status_map.get(raw_status, "Plan to Watch"),
                rating=_scale_10_to_5(node.findtext("my_score")),
                notes=(node.findtext("my_comments") or "").strip() or None,
                watched_episode_count=watched_eps if mtype == "tv" and watched_eps else None,
            )
        )
    return entries


def _parse_tracktv_backup(raw_bytes: bytes) -> list[NormalizedImportEntry]:
    data = json.loads(raw_bytes.decode("utf-8", errors="replace"))
    entries: list[NormalizedImportEntry] = []
    ep_map: dict[int, list[NormalizedEpisode]] = {}
    for ep in data.get("episode_logs") or []:
        tid = int(ep["tmdb_id"])
        ep_map.setdefault(tid, []).append(
            NormalizedEpisode(
                season_number=int(ep["season_number"]),
                episode_number=int(ep["episode_number"]),
                watched_at=_parse_dt(ep.get("watched_at")),
            )
        )
    for lib in data.get("library") or []:
        tid = int(lib["tmdb_id"])
        entries.append(
            NormalizedImportEntry(
                title=lib.get("title") or f"TMDB #{tid}",
                media_type=lib["media_type"],
                tmdb_id=tid,
                imdb_id=lib.get("imdb_id"),
                tvdb_id=lib.get("tvdb_id"),
                status=lib.get("status") or "Plan to Watch",
                rating=lib.get("rating"),
                notes=lib.get("notes"),
                episodes=ep_map.get(tid, []),
            )
        )
    return entries


class ImporterService:
    """Throttled (max 5 req/sec), resumable background import queue."""

    def __init__(
        self,
        settings: Settings,
        media_service: MediaService,
        session_factory: async_sessionmaker[AsyncSession],
        cache_session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
        rate_limit_rps: float = 5.0,
    ) -> None:
        self.settings = settings
        self.media_service = media_service
        self.session_factory = session_factory
        self.cache_session_factory = cache_session_factory or session_factory
        self.import_limiter = TokenBucketRateLimiter(rate_per_sec=min(5.0, rate_limit_rps), capacity=5.0)
        self.imports_dir = settings.imports_dir
        self.imports_dir.mkdir(parents=True, exist_ok=True)
        self._tasks: dict[int, asyncio.Task[Any]] = {}

    def _job_to_response(self, job: ImportJob) -> ImportJobResponse:
        try:
            errors = json.loads(job.error_log_json)
        except json.JSONDecodeError:
            errors = []
        return ImportJobResponse(
            id=job.id,
            user_id=job.user_id,
            source_format=job.source_format,
            filename=job.filename,
            status=job.status,
            total_items=job.total_items,
            processed_items=job.processed_items,
            imported_items=job.imported_items,
            skipped_items=job.skipped_items,
            failed_items=job.failed_items,
            checkpoint_index=job.checkpoint_index,
            errors=errors[:25],
            created_at=job.created_at,
            updated_at=job.updated_at,
            completed_at=job.completed_at,
        )

    async def preview_import(
        self,
        db: AsyncSession,
        user_id: int,
        source_format: str,
        filename: str,
        raw_bytes: bytes,
    ) -> dict[str, Any]:
        detected_fmt, entries = parse_import_payload(source_format, filename, raw_bytes)
        lib_rows = (
            await db.execute(
                select(UserLibrary.tmdb_id, UserLibrary.imdb_id, UserLibrary.tvdb_id, UserLibrary.title, UserLibrary.media_type)
                .where(UserLibrary.user_id == user_id)
            )
        ).all()
        existing_tmdb = {(int(r[0]), str(r[4])) for r in lib_rows if r[0]}
        existing_imdb = {str(r[1]) for r in lib_rows if r[1]}
        existing_tvdb = {int(r[2]) for r in lib_rows if r[2]}
        existing_titles = {(str(r[3]).strip().lower(), str(r[4])) for r in lib_rows if r[3]}

        already_in_library = 0
        for e in entries:
            if (
                (e.tmdb_id and (e.tmdb_id, e.media_type) in existing_tmdb)
                or (e.imdb_id and e.imdb_id in existing_imdb)
                or (e.tvdb_id and e.tvdb_id in existing_tvdb)
                or ((e.title.strip().lower(), e.media_type) in existing_titles)
            ):
                already_in_library += 1

        sample = [
            {
                "title": e.title,
                "media_type": e.media_type,
                "year": e.year,
                "status": e.status,
                "rating": e.rating,
                "episode_count": len(e.episodes) or e.watched_episode_count,
            }
            for e in entries[:15]
        ]
        return {
            "detected_format": detected_fmt,
            "total_items": len(entries),
            "already_in_library": already_in_library,
            "sample": sample,
        }

    async def export_tvtime_csv(self, db: AsyncSession, user_id: int) -> str:
        libs = (
            await db.execute(
                select(UserLibrary)
                .where(UserLibrary.user_id == user_id, UserLibrary.media_type == "tv")
                .order_by(UserLibrary.title.asc())
            )
        ).scalars().all()
        logs = (
            await db.execute(
                select(EpisodeLog)
                .where(EpisodeLog.user_id == user_id)
                .order_by(EpisodeLog.tmdb_id.asc(), EpisodeLog.season_number.asc(), EpisodeLog.episode_number.asc())
            )
        ).scalars().all()
        logs_by_show: dict[int, list[EpisodeLog]] = {}
        for lg in logs:
            logs_by_show.setdefault(int(lg.tmdb_id), []).append(lg)

        out = StringIO()
        writer = csv.writer(out)
        writer.writerow(["tvdb_id", "series_name", "season_number", "episode_number", "updated_at", "status"])
        for lib in libs:
            show_logs = logs_by_show.get(int(lib.tmdb_id), [])
            tvdb_val = str(lib.tvdb_id) if lib.tvdb_id else ""
            status_val = lib.status.lower()
            if show_logs:
                for lg in show_logs:
                    ts = lg.watched_at.strftime("%Y-%m-%d %H:%M:%S") if lg.watched_at else ""
                    writer.writerow([tvdb_val, lib.title, lg.season_number, lg.episode_number, ts, status_val])
            else:
                ts = lib.updated_at.strftime("%Y-%m-%d %H:%M:%S") if lib.updated_at else ""
                writer.writerow([tvdb_val, lib.title, 0, 0, ts, status_val])
        return out.getvalue()

    async def enqueue_import(
        self,
        db: AsyncSession,
        user_id: int,
        source_format: str,
        filename: str,
        raw_bytes: bytes,
    ) -> ImportJobResponse:
        detected_fmt, entries = parse_import_payload(source_format, filename, raw_bytes)
        payload_file = self.imports_dir / f"{uuid.uuid4().hex}_{Path(filename).name}.parsed.json"
        serialized_entries = [
            {
                "title": e.title,
                "media_type": e.media_type,
                "year": e.year,
                "tmdb_id": e.tmdb_id,
                "imdb_id": e.imdb_id,
                "tvdb_id": e.tvdb_id,
                "status": e.status,
                "rating": e.rating,
                "notes": e.notes,
                "watched_episode_count": e.watched_episode_count,
                "list_names": e.list_names,
                "episodes": [
                    {
                        "season_number": ep.season_number,
                        "episode_number": ep.episode_number,
                        "watched_at": ep.watched_at.isoformat() if ep.watched_at else None,
                    }
                    for ep in e.episodes
                ],
            }
            for e in entries
        ]
        payload_file.write_text(json.dumps(serialized_entries))

        job = ImportJob(
            user_id=user_id,
            source_format=detected_fmt,
            filename=filename,
            status="queued",
            total_items=len(serialized_entries),
            payload_path=str(payload_file),
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        db.add(job)
        await db.commit()
        await db.refresh(job)

        self.start_worker(job.id)
        return self._job_to_response(job)

    def start_worker(self, job_id: int) -> None:
        if job_id in self._tasks and not self._tasks[job_id].done():
            return
        task = asyncio.create_task(self._process_job(job_id))
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t: self._tasks.pop(job_id, None))

    async def resume_pending_jobs(self) -> None:
        async with self.session_factory() as db:
            jobs = (
                await db.execute(
                    select(ImportJob).where(ImportJob.status.in_(("queued", "running")))
                )
            ).scalars().all()
            dirty = False
            for j in jobs:
                if not j.payload_path or not Path(j.payload_path).exists():
                    j.status = "interrupted"
                    j.error_log_json = json.dumps(["Import payload missing after container restart"])
                    j.updated_at = utcnow()
                    dirty = True
                else:
                    self.start_worker(j.id)
            if dirty:
                await db.commit()

    async def _resolve_tmdb_target(
        self, db: AsyncSession, cache_db: AsyncSession, item: dict[str, Any]
    ) -> tuple[Optional[int], Optional[MediaType]]:
        tmdb_id = item.get("tmdb_id")
        media_type: Optional[MediaType] = item.get("media_type")

        if tmdb_id and media_type in ("movie", "tv"):
            mc = await cache_db.get(MediaCache, (int(tmdb_id), media_type))
            if mc is None and self.settings.tmdb_configured:
                await self.import_limiter.acquire()
                await self.media_service.get_media_detail(db, cache_db, media_type, int(tmdb_id))
            return int(tmdb_id), media_type

        imdb_id = item.get("imdb_id")
        if imdb_id:
            mc = (
                await cache_db.execute(select(MediaCache).where(MediaCache.imdb_id == imdb_id).limit(1))
            ).scalar_one_or_none()
            if mc is not None:
                return mc.tmdb_id, mc.media_type  # type: ignore[return-value]
            if self.settings.tmdb_configured:
                await self.import_limiter.acquire()
                resp = await self.media_service.tmdb_client.get_json(
                    f"/find/{imdb_id}", params={"external_source": "imdb_id"}
                )
                data = resp.data or {}
                for key, mtype in (("movie_results", "movie"), ("tv_results", "tv")):
                    hits = data.get(key) or []
                    if hits:
                        return int(hits[0]["id"]), mtype  # type: ignore[return-value]

        tvdb_id = item.get("tvdb_id")
        if tvdb_id:
            mc = (
                await cache_db.execute(select(MediaCache).where(MediaCache.tvdb_id == int(tvdb_id)).limit(1))
            ).scalar_one_or_none()
            if mc is not None:
                return mc.tmdb_id, mc.media_type  # type: ignore[return-value]
            if self.settings.tmdb_configured:
                await self.import_limiter.acquire()
                resp = await self.media_service.tmdb_client.get_json(
                    f"/find/{int(tvdb_id)}", params={"external_source": "tvdb_id"}
                )
                data = resp.data or {}
                hits = data.get("tv_results") or []
                if hits:
                    return int(hits[0]["id"]), "tv"

        title = (item.get("title") or "").strip()
        if title:
            local = await self.media_service.search_local_fts(db, cache_db, title, limit=3)
            for hit in local:
                if media_type is None or hit.media_type == media_type:
                    return hit.tmdb_id, hit.media_type
            if self.settings.tmdb_configured:
                await self.import_limiter.acquire()
                search = await self.media_service.search_media(db, cache_db, title, local_only=False)
                for hit in search.remote_results:
                    if media_type is None or hit.media_type == media_type:
                        return hit.tmdb_id, hit.media_type

        return None, None

    async def _process_job(self, job_id: int) -> None:
        async with self.session_factory() as db, self.cache_session_factory() as cache_db:
            job = await db.get(ImportJob, job_id)
            if job is None or job.status == "cancelled":
                return
            job.status = "running"
            job.updated_at = utcnow()
            await db.commit()

            try:
                items = json.loads(Path(job.payload_path).read_text())
            except Exception as exc:
                job.status = "failed"
                job.error_log_json = json.dumps([f"Failed to read parsed payload: {exc}"])
                await db.commit()
                return

            errors = json.loads(job.error_log_json)
            start_idx = job.checkpoint_index

            for idx in range(start_idx, len(items)):
                await db.refresh(job)
                if job.status == "cancelled":
                    return

                item = items[idx]
                try:
                    tid, mtype = await self._resolve_tmdb_target(db, cache_db, item)
                    if not tid or not mtype:
                        job.failed_items += 1
                        errors.append(f"Unmatched: {item.get('title')}")
                    else:
                        if self.settings.tmdb_configured and await cache_db.get(MediaCache, (tid, mtype)) is None:
                            await self.import_limiter.acquire()
                            await self.media_service.get_media_detail(db, cache_db, mtype, tid, user_id=job.user_id)

                        existing = (
                            await db.execute(
                                select(UserLibrary).where(
                                    UserLibrary.user_id == job.user_id,
                                    UserLibrary.tmdb_id == tid,
                                    UserLibrary.media_type == mtype,
                                )
                            )
                        ).scalar_one_or_none()

                        now = utcnow()
                        if existing is None:
                            mc = await cache_db.get(MediaCache, (tid, mtype))
                            poster = None
                            title = item.get("title") or f"TMDB #{tid}"
                            if mc:
                                parsed_mc = json.loads(mc.payload_json)
                                title = parsed_mc.get("title") or parsed_mc.get("name") or title
                                poster = parsed_mc.get("poster_path")
                            existing = UserLibrary(
                                user_id=job.user_id,
                                tmdb_id=tid,
                                media_type=mtype,
                                imdb_id=item.get("imdb_id") or (mc.imdb_id if mc else None),
                                tvdb_id=item.get("tvdb_id") or (mc.tvdb_id if mc else None),
                                title=title,
                                poster_path=poster,
                                status=item.get("status") or "Plan to Watch",
                                rating=item.get("rating"),
                                notes=item.get("notes"),
                                added_at=now,
                                updated_at=now,
                            )
                            db.add(existing)
                            job.imported_items += 1
                        else:
                            if item.get("rating") is not None and existing.rating is None:
                                existing.rating = item["rating"]
                            if item.get("notes") and not existing.notes:
                                existing.notes = item["notes"]
                            existing.updated_at = now
                            job.skipped_items += 1

                        # Import episode logs idempotently
                        episodes = item.get("episodes") or []
                        if episodes:
                            existing_eps = set(
                                (
                                    await db.execute(
                                        select(EpisodeLog.season_number, EpisodeLog.episode_number).where(
                                            EpisodeLog.user_id == job.user_id,
                                            EpisodeLog.tmdb_id == tid,
                                            EpisodeLog.rewatch_number == 0,
                                        )
                                    )
                                ).all()
                            )
                            for ep in episodes:
                                key = (int(ep["season_number"]), int(ep["episode_number"]))
                                if key not in existing_eps:
                                    existing_eps.add(key)
                                    db.add(
                                        EpisodeLog(
                                            user_id=job.user_id,
                                            tmdb_id=tid,
                                            season_number=key[0],
                                            episode_number=key[1],
                                            watched_at=_parse_dt(ep.get("watched_at")) or now,
                                            rewatch_number=0,
                                        )
                                    )
                        elif item.get("watched_episode_count"):
                            count = int(item["watched_episode_count"])
                            existing_eps = set(
                                (
                                    await db.execute(
                                        select(EpisodeLog.season_number, EpisodeLog.episode_number).where(
                                            EpisodeLog.user_id == job.user_id,
                                            EpisodeLog.tmdb_id == tid,
                                            EpisodeLog.rewatch_number == 0,
                                        )
                                    )
                                ).all()
                            )
                            for ep_num in range(1, min(count, 2000) + 1):
                                if (1, ep_num) not in existing_eps:
                                    db.add(
                                        EpisodeLog(
                                            user_id=job.user_id,
                                            tmdb_id=tid,
                                            season_number=1,
                                            episode_number=ep_num,
                                            watched_at=now,
                                            rewatch_number=0,
                                        )
                                    )

                        # Add to custom lists if specified (e.g. Letterboxd lists)
                        for lst_name in item.get("list_names") or []:
                            lst = (
                                await db.execute(
                                    select(CustomList).where(
                                        CustomList.user_id == job.user_id, CustomList.name == lst_name
                                    )
                                )
                            ).scalar_one_or_none()
                            if lst is None:
                                lst = CustomList(user_id=job.user_id, name=lst_name, created_at=now)
                                db.add(lst)
                                await db.flush()
                            li = (
                                await db.execute(
                                    select(CustomListItem).where(
                                        CustomListItem.list_id == lst.id,
                                        CustomListItem.tmdb_id == tid,
                                        CustomListItem.media_type == mtype,
                                    )
                                )
                            ).scalar_one_or_none()
                            if li is None:
                                db.add(
                                    CustomListItem(
                                        list_id=lst.id,
                                        tmdb_id=tid,
                                        media_type=mtype,
                                        position=0,
                                        added_at=now,
                                    )
                                )

                        if item.get("status") == "Completed":
                            cyc = (
                                await db.execute(
                                    select(RewatchCycle).where(
                                        RewatchCycle.user_id == job.user_id,
                                        RewatchCycle.tmdb_id == tid,
                                        RewatchCycle.media_type == mtype,
                                        RewatchCycle.cycle_number == 0,
                                    )
                                )
                            ).scalar_one_or_none()
                            if cyc is None:
                                db.add(
                                    RewatchCycle(
                                        user_id=job.user_id,
                                        tmdb_id=tid,
                                        media_type=mtype,
                                        cycle_number=0,
                                        started_at=now,
                                        completed_at=now,
                                        rating=item.get("rating"),
                                    )
                                )
                except Exception as exc:
                    job.failed_items += 1
                    errors.append(f"{item.get('title')}: {exc}")

                job.processed_items = idx + 1
                job.checkpoint_index = idx + 1
                job.error_log_json = json.dumps(errors[:50])
                job.updated_at = utcnow()
                await db.commit()
                invalidate_user_cache(job.user_id)

            job.status = "completed"
            job.completed_at = utcnow()
            job.updated_at = utcnow()
            await db.commit()
            invalidate_user_cache(job.user_id)
            try:
                Path(job.payload_path).unlink(missing_ok=True)
            except OSError:
                pass

    async def list_jobs(self, db: AsyncSession, user_id: int) -> list[ImportJobResponse]:
        rows = (
            await db.execute(
                select(ImportJob).where(ImportJob.user_id == user_id).order_by(ImportJob.created_at.desc()).limit(20)
            )
        ).scalars().all()
        return [self._job_to_response(r) for r in rows]

    async def get_job(self, db: AsyncSession, user_id: int, job_id: int) -> Optional[ImportJobResponse]:
        job = (
            await db.execute(select(ImportJob).where(ImportJob.id == job_id, ImportJob.user_id == user_id))
        ).scalar_one_or_none()
        return self._job_to_response(job) if job else None

    async def cancel_job(self, db: AsyncSession, user_id: int, job_id: int) -> Optional[ImportJobResponse]:
        job = (
            await db.execute(select(ImportJob).where(ImportJob.id == job_id, ImportJob.user_id == user_id))
        ).scalar_one_or_none()
        if job is None:
            return None
        job.status = "cancelled"
        job.updated_at = utcnow()
        await db.commit()
        return self._job_to_response(job)
