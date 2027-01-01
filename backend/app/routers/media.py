from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MediaCache, User, UserLibrary, WatchProvidersCache, utcnow
from app.db.session import get_cache_db, get_db
from app.schemas.media import (
    LibraryEntryResponse,
    LibraryUpsertRequest,
    MediaDetailResponse,
    MediaType,
    PersonDetailResponse,
    SearchResponse,
    SeasonDetailResponse,
    TrendingResponse,
)
from app.services.auth import get_current_user, get_optional_user
from app.services.user_cache import get_user_cache, invalidate_user_cache, serialize_with_etag, set_user_cache
from app.services.media_service import parse_exclude_keys
from app.services.tmdb_client import TMDBCircuitOpenError, TMDBNotConfiguredError, TMDBUpstreamError

router = APIRouter(prefix="/api", tags=["media"])


def _handle_tmdb_error(exc: Exception) -> HTTPException:
    if isinstance(exc, TMDBNotConfiguredError):
        return HTTPException(
            status_code=503,
            detail="TMDB_API_KEY is not configured. Add it to .env to fetch uncached titles.",
        )
    if isinstance(exc, TMDBCircuitOpenError):
        return HTTPException(
            status_code=503,
            detail="TMDB circuit breaker is open due to rate limits. Please retry shortly.",
        )
    if isinstance(exc, TMDBUpstreamError):
        status = 404 if exc.status_code == 404 else 502
        return HTTPException(status_code=status, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@router.get("/search", response_model=SearchResponse)
async def search_titles(
    request: Request,
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1, le=20),
    local_only: bool = Query(default=False),
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> SearchResponse:
    service = request.app.state.media_service
    uid = current_user.id if current_user else 0
    try:
        return await service.search_media(db, cache_db, query=q, page=page, local_only=local_only, user_id=uid)
    except (TMDBCircuitOpenError, TMDBUpstreamError) as exc:
        raise _handle_tmdb_error(exc) from exc


@router.get("/discover/trending", response_model=TrendingResponse)
async def get_trending(
    request: Request,
    media_type: str = Query(default="all", pattern="^(all|movie|tv)$"),
    time_window: str = Query(default="week", pattern="^(day|week)$"),
    exclude_ids: Optional[str] = Query(default=None, max_length=2500),
    seed: int = Query(default=0, ge=0, le=1_000_000),
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.media_service
    uid = current_user.id if current_user else 0
    res = await service.get_trending(
        db,
        cache_db,
        media_type=media_type,
        time_window=time_window,
        user_id=uid,
        exclude_ids=parse_exclude_keys(exclude_ids),
        seed=seed,
    )
    raw_bytes, etag = serialize_with_etag(res)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)


@router.get("/media/{media_type}/{tmdb_id}", response_model=MediaDetailResponse)
async def get_media_detail(
    request: Request,
    response: Response,
    media_type: MediaType,
    tmdb_id: int,
    country: str | None = Query(default=None, min_length=2, max_length=2),
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.media_service
    uid = current_user.id if current_user else 0
    effective_country = country or (current_user.preferred_country if current_user else None)
    try:
        res = await service.get_media_detail(
            db, cache_db, media_type=media_type, tmdb_id=tmdb_id, country=effective_country, user_id=uid
        )
    except (TMDBNotConfiguredError, TMDBCircuitOpenError, TMDBUpstreamError) as exc:
        raise _handle_tmdb_error(exc) from exc
    raw_bytes, etag = serialize_with_etag(res)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)


@router.get("/media/tv/{tmdb_id}/season/{season_number}", response_model=SeasonDetailResponse)
async def get_season_detail(
    request: Request,
    tmdb_id: int,
    season_number: int,
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.media_service
    uid = current_user.id if current_user else 0
    try:
        res = await service.get_season_detail(
            db, cache_db, tmdb_id=tmdb_id, season_number=season_number, user_id=uid
        )
    except (TMDBNotConfiguredError, TMDBCircuitOpenError, TMDBUpstreamError) as exc:
        raise _handle_tmdb_error(exc) from exc
    raw_bytes, etag = serialize_with_etag(res)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)


@router.get("/person/{person_id}", response_model=PersonDetailResponse)
async def get_person_detail(
    request: Request,
    person_id: int,
    current_user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.media_service
    uid = current_user.id if current_user else 0
    try:
        res = await service.get_person_detail(db, cache_db, person_id=person_id, user_id=uid)
    except (TMDBNotConfiguredError, TMDBCircuitOpenError, TMDBUpstreamError) as exc:
        raise _handle_tmdb_error(exc) from exc
    raw_bytes, etag = serialize_with_etag(res)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)


@router.get("/library", response_model=list[LibraryEntryResponse])
async def list_library(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cached = get_user_cache("library", current_user.id, ttl_seconds=120.0)
    if cached is not None:
        items, etag = cached
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "private, no-cache"
        return items

    rows = (
        await db.execute(
            select(UserLibrary)
            .where(UserLibrary.user_id == current_user.id)
            .order_by(UserLibrary.updated_at.desc())
        )
    ).scalars().all()
    items = [LibraryEntryResponse.model_validate(r, from_attributes=True) for r in rows]
    etag = set_user_cache("library", current_user.id, items, ttl_seconds=120.0)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, no-cache"
    return items


@router.post("/library", response_model=LibraryEntryResponse)
async def upsert_library_entry(
    body: LibraryUpsertRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> LibraryEntryResponse:
    cached = await cache_db.get(MediaCache, (body.tmdb_id, body.media_type))
    stmt = select(UserLibrary).where(
        UserLibrary.user_id == current_user.id,
        UserLibrary.tmdb_id == body.tmdb_id,
        UserLibrary.media_type == body.media_type,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    now = utcnow()

    if body.media_type == "tv" and body.status == "Completed":
        tracking_service = request.app.state.tracking_service
        rewatch_num = existing.current_rewatch if existing else 0
        can_complete, reason = await tracking_service.can_tv_be_completed(
            db, cache_db, current_user.id, body.tmdb_id, rewatch_num
        )
        if not can_complete:
            raise HTTPException(
                status_code=400,
                detail=reason or "Cannot mark series as Completed yet.",
            )

    if existing is None:
        title = body.title or "Untitled"
        if title == "Untitled" and cached is not None:
            import json

            parsed = json.loads(cached.payload_json)
            title = parsed.get("title") or parsed.get("name") or title

        existing = UserLibrary(
            user_id=current_user.id,
            tmdb_id=body.tmdb_id,
            media_type=body.media_type,
            imdb_id=cached.imdb_id if cached else None,
            tvdb_id=cached.tvdb_id if cached else None,
            title=title,
            poster_path=body.poster_path,
            status=body.status or "Plan to Watch",
            include_specials=bool(body.include_specials) if body.include_specials is not None else False,
            rating=round(body.rating * 2) / 2 if body.rating is not None else None,
            reaction_tag=body.reaction_tag,
            notes=body.notes,
            added_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        if body.status is not None:
            existing.status = body.status
        if body.include_specials is not None:
            existing.include_specials = body.include_specials
        if body.title:
            existing.title = body.title
        if body.poster_path is not None:
            existing.poster_path = body.poster_path
        if body.clear_rating:
            existing.rating = None
        elif body.rating is not None:
            existing.rating = round(body.rating * 2) / 2
        if body.clear_reaction:
            existing.reaction_tag = None
        elif body.reaction_tag is not None:
            existing.reaction_tag = body.reaction_tag
        if body.notes is not None:
            existing.notes = body.notes
        if cached:
            existing.imdb_id = existing.imdb_id or cached.imdb_id
            existing.tvdb_id = existing.tvdb_id or cached.tvdb_id
        existing.updated_at = now

    await db.commit()
    invalidate_user_cache(current_user.id)
    await db.refresh(existing)
    return LibraryEntryResponse.model_validate(existing, from_attributes=True)


@router.delete("/library/{media_type}/{tmdb_id}", status_code=204)
async def delete_library_entry(
    media_type: MediaType,
    tmdb_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    stmt = select(UserLibrary).where(
        UserLibrary.user_id == current_user.id,
        UserLibrary.tmdb_id == tmdb_id,
        UserLibrary.media_type == media_type,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        await db.delete(existing)
        await db.commit()
        invalidate_user_cache(current_user.id)
    return Response(status_code=204)


@router.get("/library/streaming-arrivals")
async def get_streaming_arrivals(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    """Return Plan-to-Watch titles that have flatrate/free streaming providers cached in user's country."""
    import json

    libs = (
        await db.execute(
            select(UserLibrary.tmdb_id, UserLibrary.media_type).where(
                UserLibrary.user_id == current_user.id,
                UserLibrary.status == "Plan to Watch",
            )
        )
    ).all()
    if not libs:
        return []
    tids = {r[0] for r in libs}
    lib_set = {(int(r[0]), str(r[1])) for r in libs}
    wp_rows = (
        await cache_db.execute(select(WatchProvidersCache).where(WatchProvidersCache.tmdb_id.in_(tids)))
    ).scalars().all()
    cc = (current_user.preferred_country or "IN").upper()
    out: list[dict] = []
    for wp in wp_rows:
        if (wp.tmdb_id, wp.media_type) not in lib_set:
            continue
        try:
            results = json.loads(wp.payload_json).get("results") or {}
        except json.JSONDecodeError:
            continue
        block = results.get(cc) or results.get("US") or {}
        flat = block.get("flatrate") or block.get("free") or []
        if flat:
            out.append(
                {
                    "tmdb_id": wp.tmdb_id,
                    "media_type": wp.media_type,
                    "providers": [p.get("provider_name") for p in flat[:3] if p.get("provider_name")],
                }
            )
    return out
