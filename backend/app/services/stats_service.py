import asyncio
from datetime import date, datetime, timedelta
import json
from typing import Any, Optional
from zoneinfo import ZoneInfo

try:
    import orjson

    def _fast_loads(raw: str | bytes) -> Any:
        return orjson.loads(raw)
except ImportError:  # pragma: no cover
    def _fast_loads(raw: str | bytes) -> Any:
        return json.loads(raw)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import EpisodeLog, MediaCache, RewatchCycle, UserLibrary, ensure_utc
from app.schemas.stats import (
    HeatmapDay,
    StatsBreakdownItem,
    StatsOverviewResponse,
    YearlyWrappedSummary,
)
from app.services.user_cache import get_user_cache, set_user_cache


def _compute_longest_streak(dates: set[date]) -> int:
    if not dates:
        return 0
    sorted_days = sorted(dates)
    longest = 1
    current = 1
    for i in range(1, len(sorted_days)):
        if (sorted_days[i] - sorted_days[i - 1]).days == 1:
            current += 1
            longest = max(longest, current)
        else:
            current = 1
    return longest


async def compute_stats_overview(
    db: AsyncSession,
    cache_db: AsyncSession,
    user_id: int,
    year: Optional[int] = None,
    tz_name: str = "Asia/Kolkata",
) -> StatsOverviewResponse:
    cache_key = f"y:{year or 'all'}:{tz_name}"
    cached = get_user_cache("stats", user_id, cache_key, ttl_seconds=300.0)
    if cached is not None:
        return cached[0]

    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("UTC")

    libs = (
        await db.execute(select(UserLibrary).where(UserLibrary.user_id == user_id))
    ).scalars().all()
    logs = (
        await db.execute(select(EpisodeLog).where(EpisodeLog.user_id == user_id))
    ).scalars().all()
    cycles = (
        await db.execute(select(RewatchCycle).where(RewatchCycle.user_id == user_id))
    ).scalars().all()

    # Load MediaCache map for all library + logged items
    all_tids = {l.tmdb_id for l in libs} | {e.tmdb_id for e in logs}
    mc_rows = (
        await cache_db.execute(select(MediaCache).where(MediaCache.tmdb_id.in_(all_tids)))
    ).scalars().all() if all_tids else []

    def _aggregate_sync() -> StatsOverviewResponse:
        mc_map = {(m.tmdb_id, m.media_type): _fast_loads(m.payload_json) for m in mc_rows}
        return _compute_stats_sync(libs, logs, cycles, mc_map, year, tz)

    result = await asyncio.to_thread(_aggregate_sync)
    set_user_cache("stats", user_id, result, cache_key, ttl_seconds=300.0)
    return result


def _compute_stats_sync(
    libs: list[UserLibrary],
    logs: list[EpisodeLog],
    cycles: list[RewatchCycle],
    mc_map: dict[tuple[int, str], dict[str, Any]],
    year: Optional[int],
    tz: ZoneInfo,
) -> StatsOverviewResponse:

    # Filter logs & completed movie cycles by year if specified (undated logs included in All Time)
    filtered_logs: list[EpisodeLog] = []
    for e in logs:
        dt = ensure_utc(e.watched_at)
        if dt is None:
            if year is None:
                filtered_logs.append(e)
            continue
        local_dt = dt.astimezone(tz)
        if year is None or local_dt.year == year:
            filtered_logs.append(e)

    # Status counts across library
    status_counts: dict[str, int] = {}
    for l in libs:
        status_counts[l.status] = status_counts.get(l.status, 0) + 1

    # Total movie watches (from completed cycles or completed library entries)
    completed_movie_cycles = [
        c
        for c in cycles
        if c.media_type == "movie"
        and c.completed_at is not None
        and (year is None or ensure_utc(c.completed_at).astimezone(tz).year == year)
    ]
    cycle_movie_ids = {c.tmdb_id for c in completed_movie_cycles}
    extra_completed_movies = [
        l
        for l in libs
        if l.media_type == "movie"
        and l.status == "Completed"
        and l.tmdb_id not in cycle_movie_ids
        and (year is None or ensure_utc(l.updated_at).astimezone(tz).year == year)
    ]

    total_movie_watches = len(completed_movie_cycles) + len(extra_completed_movies)
    movie_minutes = 0
    activity_dates: dict[str, int] = {}
    activity_reactions: dict[str, dict[str, int]] = {}
    activity_titles: dict[str, list[str]] = {}

    def _record_day(d_str: str, title: Optional[str] = None, reaction: Optional[str] = None) -> None:
        activity_dates[d_str] = activity_dates.get(d_str, 0) + 1
        if title:
            bucket = activity_titles.setdefault(d_str, [])
            if title not in bucket and len(bucket) < 3:
                bucket.append(title)
        if reaction:
            rb = activity_reactions.setdefault(d_str, {})
            rb[reaction] = rb.get(reaction, 0) + 1

    for c in completed_movie_cycles:
        payload = mc_map.get((c.tmdb_id, "movie")) or {}
        movie_minutes += int(payload.get("runtime") or 110)
        d_str = ensure_utc(c.completed_at).astimezone(tz).date().isoformat()
        _record_day(d_str, payload.get("title") or payload.get("name"), None)

    for l in extra_completed_movies:
        payload = mc_map.get((l.tmdb_id, "movie")) or {}
        movie_minutes += int(payload.get("runtime") or 110)
        d_str = ensure_utc(l.updated_at).astimezone(tz).date().isoformat()
        _record_day(d_str, l.title, l.reaction_tag)

    # Episode watch time & show binge counts
    episode_minutes = 0
    show_ep_counts: dict[int, int] = {}
    reaction_counts: dict[str, int] = {}
    lib_title_map = {l.tmdb_id: l.title for l in libs}

    for e in filtered_logs:
        payload = mc_map.get((e.tmdb_id, "tv")) or {}
        runtimes = [int(x) for x in (payload.get("episode_run_time") or []) if isinstance(x, (int, float)) and x > 0]
        avg_rt = int(round(sum(runtimes) / len(runtimes))) if runtimes else 42
        episode_minutes += avg_rt
        show_ep_counts[e.tmdb_id] = show_ep_counts.get(e.tmdb_id, 0) + 1

        if e.watched_at is not None:
            d_str = ensure_utc(e.watched_at).astimezone(tz).date().isoformat()
            show_name = lib_title_map.get(e.tmdb_id) or payload.get("name") or payload.get("title")
            _record_day(d_str, show_name, e.reaction_tag)
        if e.reaction_tag:
            reaction_counts[e.reaction_tag] = reaction_counts.get(e.reaction_tag, 0) + 1

    for l in libs:
        if l.reaction_tag:
            reaction_counts[l.reaction_tag] = reaction_counts.get(l.reaction_tag, 0) + 1

    # Genre, decade, country, rating breakdowns across library
    genre_counts: dict[str, int] = {}
    decade_counts: dict[str, int] = {}
    country_counts: dict[str, int] = {}
    rating_counts: dict[str, int] = {}

    for l in libs:
        payload = mc_map.get((l.tmdb_id, l.media_type)) or {}
        for g in payload.get("genres") or []:
            name = g.get("name") if isinstance(g, dict) else str(g)
            if name:
                genre_counts[name] = genre_counts.get(name, 0) + 1

        rel = payload.get("release_date") or payload.get("first_air_date") or ""
        if len(rel) >= 4 and rel[:4].isdigit():
            yr = int(rel[:4])
            decade = f"{(yr // 10) * 10}s"
            decade_counts[decade] = decade_counts.get(decade, 0) + 1

        for cc in payload.get("origin_country") or []:
            country_counts[cc] = country_counts.get(cc, 0) + 1

        if l.rating is not None:
            r_lbl = f"{l.rating:.1f}★"
            rating_counts[r_lbl] = rating_counts.get(r_lbl, 0) + 1

    # Heatmap over trailing 365 days (or selected year)
    today = datetime.now(tz).date()
    if year is not None:
        start_hm = date(year, 1, 1)
        end_hm = date(year, 12, 31)
    else:
        end_hm = today
        start_hm = today - timedelta(days=364)

    heatmap: list[HeatmapDay] = []
    cur = start_hm
    while cur <= end_hm:
        d_iso = cur.isoformat()
        r_map = activity_reactions.get(d_iso)
        dom_reaction = max(r_map.items(), key=lambda kv: kv[1])[0] if r_map else None
        heatmap.append(
            HeatmapDay(
                date=d_iso,
                count=activity_dates.get(d_iso, 0),
                dominant_reaction=dom_reaction,
                titles=activity_titles.get(d_iso, []),
            )
        )
        cur += timedelta(days=1)

    active_date_objs = {date.fromisoformat(k) for k, v in activity_dates.items() if v > 0}
    longest_streak = _compute_longest_streak(active_date_objs)

    # Top binged show
    top_show_name = None
    top_show_eps = 0
    if show_ep_counts:
        top_tid, top_show_eps = max(show_ep_counts.items(), key=lambda x: x[1])
        top_payload = mc_map.get((top_tid, "tv")) or {}
        top_show_name = top_payload.get("name") or next((l.title for l in libs if l.tmdb_id == top_tid), None)

    # Completion vs drop rate
    completed_total = status_counts.get("Completed", 0)
    dropped_total = status_counts.get("Dropped", 0)
    lib_total = len(libs)
    completion_pct = round((completed_total / lib_total) * 100, 1) if lib_total else 0.0
    drop_pct = round((dropped_total / lib_total) * 100, 1) if lib_total else 0.0

    # Velocity (episodes per active week spanned)
    if filtered_logs:
        log_dates = [ensure_utc(e.watched_at).astimezone(tz).date() for e in filtered_logs]
        span_weeks = max(1.0, ((max(log_dates) - min(log_dates)).days + 1) / 7.0)
        velocity = round(len(filtered_logs) / span_weeks, 1)
    else:
        velocity = 0.0

    total_hours = round((movie_minutes + episode_minutes) / 60.0, 1)
    top_genre = max(genre_counts.items(), key=lambda x: x[1])[0] if genre_counts else None
    top_reaction = max(reaction_counts.items(), key=lambda x: x[1])[0] if reaction_counts else None

    wrapped = YearlyWrappedSummary(
        year_label=str(year) if year is not None else "All Time",
        total_hours=total_hours,
        total_movies=total_movie_watches,
        total_episodes=len(filtered_logs),
        top_genre=top_genre,
        top_reaction=top_reaction,
        top_binged_show=top_show_name,
        top_binged_episodes=top_show_eps,
        longest_streak_days=longest_streak,
        binge_velocity_eps_per_week=velocity,
        completion_rate_percent=completion_pct,
        drop_rate_percent=drop_pct,
    )

    def _to_items(d: dict[str, int], sort_by_key: bool = False) -> list[StatsBreakdownItem]:
        items = [StatsBreakdownItem(label=k, count=v) for k, v in d.items()]
        if sort_by_key:
            items.sort(key=lambda i: i.label)
        else:
            items.sort(key=lambda i: i.count, reverse=True)
        return items[:12]

    result = StatsOverviewResponse(
        wrapped=wrapped,
        status_counts=status_counts,
        heatmap=heatmap,
        genres=_to_items(genre_counts),
        decades=_to_items(decade_counts, sort_by_key=True),
        countries=_to_items(country_counts),
        reactions=_to_items(reaction_counts),
        ratings=_to_items(rating_counts, sort_by_key=True),
    )
    return result
