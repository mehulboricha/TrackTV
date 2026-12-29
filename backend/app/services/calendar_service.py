import asyncio
from datetime import date, datetime, timedelta
import json
import logging
import secrets
from typing import Any, Optional
from zoneinfo import ZoneInfo

try:
    import orjson

    def _fast_loads(raw: str | bytes) -> Any:
        return orjson.loads(raw)
except ImportError:  # pragma: no cover
    def _fast_loads(raw: str | bytes) -> Any:
        return json.loads(raw)

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.models import (
    MediaCache,
    NotificationChannel,
    SeasonCache,
    UserCalendarToken,
    UserLibrary,
    utcnow,
)
from app.schemas.calendar import (
    CalendarEvent,
    CalendarResponse,
    NotificationChannelCreateRequest,
    NotificationChannelResponse,
)

logger = logging.getLogger(__name__)


def _local_today(tz_name: str) -> date:
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz).date()


def _ics_escape(text_val: str) -> str:
    return (
        text_val.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


class CalendarService:
    """Release calendar, personal .ics feed, and webhook alerts (ntfy, Telegram, Discord, Home Assistant)."""

    def __init__(self, settings: Settings, webhook_transport: Optional[httpx.AsyncBaseTransport] = None) -> None:
        self.settings = settings
        self.webhook_transport = webhook_transport

    async def get_calendar(
        self,
        db: AsyncSession,
        cache_db: AsyncSession,
        user_id: int,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        tz_name: Optional[str] = None,
    ) -> CalendarResponse:
        effective_tz = tz_name or self.settings.tz
        today = _local_today(effective_tz)
        start_d = date.fromisoformat(start_date) if start_date else (today - timedelta(days=7))
        end_d = date.fromisoformat(end_date) if end_date else (today + timedelta(days=30))

        libs = (
            await db.execute(
                select(UserLibrary).where(
                    UserLibrary.user_id == user_id,
                    UserLibrary.status.in_(("Watching", "Plan to Watch", "On Hold")),
                )
            )
        ).scalars().all()

        lib_tids = {l.tmdb_id for l in libs}
        mc_rows = (
            await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(lib_tids)))
        ).scalars().all() if lib_tids else []
        tv_tids = {l.tmdb_id for l in libs if l.media_type == "tv"}
        season_rows = (
            await cache_db.execute(select(SeasonCache).where(SeasonCache.tmdb_id.in_(tv_tids)))
        ).scalars().all() if tv_tids else []

        def _build_events_sync() -> list[CalendarEvent]:
            mc_map = {(m.tmdb_id, m.media_type): _fast_loads(m.payload_json) for m in mc_rows}
            sc_by_tv: dict[int, list[SeasonCache]] = {}
            for sc in season_rows:
                sc_by_tv.setdefault(int(sc.tmdb_id), []).append(sc)

            events: list[CalendarEvent] = []
            seen_keys: set[tuple] = set()

            for lib in libs:
                payload = mc_map.get((lib.tmdb_id, lib.media_type))
                if payload is None:
                    continue
                poster = lib.poster_path or payload.get("poster_path")

                if lib.media_type == "movie":
                    rel = payload.get("release_date")
                    if rel and len(rel) >= 10:
                        try:
                            d = date.fromisoformat(rel[:10])
                            if start_d <= d <= end_d:
                                events.append(
                                    CalendarEvent(
                                        date=rel[:10],
                                        event_type="movie",
                                        tmdb_id=lib.tmdb_id,
                                        title=lib.title,
                                        poster_path=poster,
                                        overview=payload.get("overview") or "",
                                        library_status=lib.status,
                                        days_until=(d - today).days,
                                    )
                                )
                        except ValueError:
                            pass
                    continue

                for sc in sc_by_tv.get(lib.tmdb_id, []):
                    s_data = _fast_loads(sc.payload_json)
                    for ep in s_data.get("episodes") or []:
                        air = ep.get("air_date")
                        if not air or len(air) < 10:
                            continue
                        try:
                            d = date.fromisoformat(air[:10])
                        except ValueError:
                            continue
                        if start_d <= d <= end_d:
                            key = (lib.tmdb_id, int(ep.get("season_number", sc.season_number)), int(ep["episode_number"]))
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)
                            events.append(
                                CalendarEvent(
                                    date=air[:10],
                                    event_type="episode",
                                    tmdb_id=lib.tmdb_id,
                                    title=lib.title,
                                    poster_path=poster,
                                    season_number=key[1],
                                    episode_number=key[2],
                                    episode_name=ep.get("name") or f"Episode {key[2]}",
                                    overview=ep.get("overview") or "",
                                    library_status=lib.status,
                                    days_until=(d - today).days,
                                )
                            )

                next_ep = payload.get("next_episode_to_air")
                if isinstance(next_ep, dict) and next_ep.get("air_date"):
                    air = str(next_ep["air_date"])[:10]
                    try:
                        d = date.fromisoformat(air)
                        key = (lib.tmdb_id, int(next_ep.get("season_number", 1)), int(next_ep.get("episode_number", 1)))
                        if start_d <= d <= end_d and key not in seen_keys:
                            seen_keys.add(key)
                            events.append(
                                CalendarEvent(
                                    date=air,
                                    event_type="episode",
                                    tmdb_id=lib.tmdb_id,
                                    title=lib.title,
                                    poster_path=poster,
                                    season_number=key[1],
                                    episode_number=key[2],
                                    episode_name=next_ep.get("name") or f"Episode {key[2]}",
                                    overview=next_ep.get("overview") or "",
                                    library_status=lib.status,
                                    days_until=(d - today).days,
                                )
                            )
                    except ValueError:
                        pass

            events.sort(key=lambda e: (e.date, e.title, e.season_number or 0, e.episode_number or 0))
            return events

        events = await asyncio.to_thread(_build_events_sync)
        countdown = [e for e in events if e.days_until >= 0][:8]

        return CalendarResponse(
            start_date=start_d.isoformat(),
            end_date=end_d.isoformat(),
            timezone=effective_tz,
            events=events,
            upcoming_countdown=countdown,
        )

    async def get_or_create_ics_token(self, db: AsyncSession, user_id: int, rotate: bool = False) -> str:
        row = await db.get(UserCalendarToken, user_id)
        if row is None:
            row = UserCalendarToken(user_id=user_id, ics_token=secrets.token_urlsafe(24), created_at=utcnow())
            db.add(row)
            await db.commit()
        elif rotate:
            row.ics_token = secrets.token_urlsafe(24)
            await db.commit()
        return row.ics_token

    async def build_ics_by_token(self, db: AsyncSession, cache_db: AsyncSession, token: str) -> Optional[str]:
        row = (
            await db.execute(select(UserCalendarToken).where(UserCalendarToken.ics_token == token))
        ).scalar_one_or_none()
        if row is None:
            return None

        today = _local_today(self.settings.tz)
        cal = await self.get_calendar(
            db,
            cache_db,
            row.user_id,
            start_date=(today - timedelta(days=14)).isoformat(),
            end_date=(today + timedelta(days=90)).isoformat(),
        )
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//TrackTV//Release Calendar//EN",
            "CALSCALE:GREGORIAN",
            "X-WR-CALNAME:TrackTV Releases",
            f"X-WR-TIMEZONE:{cal.timezone}",
        ]
        for ev in cal.events:
            dt_compact = ev.date.replace("-", "")
            if ev.event_type == "episode":
                code = f"S{ev.season_number:02d}E{ev.episode_number:02d}"
                summary = f"{ev.title} {code}: {ev.episode_name or ''}".strip()
                uid = f"tracktv-tv-{ev.tmdb_id}-{code}@tracktv.local"
            else:
                summary = f"{ev.title} (Movie Release)"
                uid = f"tracktv-movie-{ev.tmdb_id}@tracktv.local"

            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{uid}",
                    f"DTSTART;VALUE=DATE:{dt_compact}",
                    f"SUMMARY:{_ics_escape(summary)}",
                    f"DESCRIPTION:{_ics_escape(ev.overview[:300])}",
                    "END:VEVENT",
                ]
            )
        lines.append("END:VCALENDAR")
        return "\r\n".join(lines) + "\r\n"

    # =========================================================================
    # WEBHOOK NOTIFICATIONS (ntfy, Telegram, Discord, Home Assistant)
    # =========================================================================

    def _channel_to_response(self, ch: NotificationChannel) -> NotificationChannelResponse:
        return NotificationChannelResponse(
            id=ch.id,
            provider=ch.provider,  # type: ignore[arg-type]
            name=ch.name,
            config=json.loads(ch.config_json),
            notify_episodes=ch.notify_episodes,
            notify_status_changes=ch.notify_status_changes,
            is_active=ch.is_active,
            last_notified_at=ch.last_notified_at,
            created_at=ch.created_at,
        )

    async def list_channels(self, db: AsyncSession, user_id: int) -> list[NotificationChannelResponse]:
        rows = (
            await db.execute(
                select(NotificationChannel)
                .where(NotificationChannel.user_id == user_id)
                .order_by(NotificationChannel.created_at.desc())
            )
        ).scalars().all()
        return [self._channel_to_response(r) for r in rows]

    async def create_channel(
        self, db: AsyncSession, user_id: int, req: NotificationChannelCreateRequest
    ) -> NotificationChannelResponse:
        ch = NotificationChannel(
            user_id=user_id,
            provider=req.provider,
            name=req.name.strip(),
            config_json=json.dumps(req.config),
            notify_episodes=req.notify_episodes,
            notify_status_changes=req.notify_status_changes,
            is_active=True,
            created_at=utcnow(),
        )
        db.add(ch)
        await db.commit()
        await db.refresh(ch)
        return self._channel_to_response(ch)

    async def delete_channel(self, db: AsyncSession, user_id: int, channel_id: int) -> bool:
        ch = (
            await db.execute(
                select(NotificationChannel).where(
                    NotificationChannel.id == channel_id, NotificationChannel.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if ch is None:
            return False
        await db.delete(ch)
        await db.commit()
        return True

    async def send_channel_notification(
        self, db: AsyncSession, ch: NotificationChannel, title: str, message: str
    ) -> bool:
        cfg = json.loads(ch.config_json)
        async with httpx.AsyncClient(timeout=10.0, transport=self.webhook_transport) as client:
            if ch.provider == "ntfy":
                server = str(cfg.get("server_url") or "https://ntfy.sh").rstrip("/")
                topic = str(cfg.get("topic") or "").lstrip("/")
                headers = {"Title": title}
                if cfg.get("token"):
                    headers["Authorization"] = f"Bearer {cfg['token']}"
                resp = await client.post(f"{server}/{topic}", content=message.encode("utf-8"), headers=headers)
                resp.raise_for_status()
            elif ch.provider == "telegram":
                token = str(cfg.get("bot_token") or "")
                chat_id = str(cfg.get("chat_id") or "")
                resp = await client.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={"chat_id": chat_id, "text": f"*{title}*\n{message}", "parse_mode": "Markdown"},
                )
                resp.raise_for_status()
            elif ch.provider == "discord":
                webhook_url = str(cfg.get("webhook_url") or "")
                resp = await client.post(
                    webhook_url,
                    json={"embeds": [{"title": title, "description": message, "color": 16098827}]},
                )
                resp.raise_for_status()
            elif ch.provider == "home_assistant":
                webhook_url = str(cfg.get("webhook_url") or "")
                headers = {}
                if cfg.get("token"):
                    headers["Authorization"] = f"Bearer {cfg['token']}"
                resp = await client.post(
                    webhook_url, json={"title": title, "message": message}, headers=headers
                )
                resp.raise_for_status()
            else:
                raise ValueError(f"Unsupported webhook provider: {ch.provider}")

        ch.last_notified_at = utcnow()
        await db.commit()
        return True
