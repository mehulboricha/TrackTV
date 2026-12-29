from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_cache_db, get_db
from app.schemas.recommendations import RecommendationsResponse
from app.services.auth import get_current_user
from app.services.media_service import parse_exclude_keys
from app.services.user_cache import compute_model_etag, get_user_cache, set_user_cache

router = APIRouter(prefix="/api/recommendations", tags=["recommendations"])


@router.get("", response_model=RecommendationsResponse)
async def get_recommendations(
    request: Request,
    response: Response,
    mode: str = Query(default="for_you", pattern="^(for_you|tonight)$"),
    media_type: str = Query(default="all", pattern="^(all|movie|tv)$"),
    max_runtime: Optional[int] = Query(default=None, ge=10, le=400),
    mood: Optional[str] = Query(default=None, max_length=32),
    language: Optional[str] = Query(default=None, max_length=8),
    min_rating: Optional[float] = Query(default=None, ge=0.0, le=10.0),
    exclude_genres: Optional[str] = Query(default=None, max_length=255),
    from_watchlist: bool = Query(default=False),
    exclude_ids: Optional[str] = Query(default=None, max_length=2500),
    seed: int = Query(default=0, ge=0, le=1_000_000),
    steer: Optional[str] = Query(default=None, pattern="^(lighter|shorter|wildcard|switch_vibe)$"),
    more_like: Optional[str] = Query(default=None, max_length=32),
    limit: int = Query(default=24, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    cache_key = (
        f"{mode}:{media_type}:{max_runtime}:{mood}:{language}:{min_rating}:"
        f"{exclude_genres}:{from_watchlist}:{exclude_ids}:{seed}:{steer}:{more_like}:{limit}"
    )
    cached = get_user_cache("recs", current_user.id, cache_key, ttl_seconds=180.0)
    if cached is not None:
        res, etag = cached
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "private, no-cache"
        return res

    rec_service = request.app.state.recommendation_service
    excl = [g.strip() for g in exclude_genres.split(",")] if exclude_genres else None
    more_like_key = next(iter(parse_exclude_keys(more_like)), None) if more_like else None
    res = await rec_service.get_recommendations(
        db=db,
        cache_db=cache_db,
        user_id=current_user.id,
        mode=mode,
        media_type_filter=media_type,
        max_runtime=max_runtime,
        mood=mood,
        language=language,
        min_rating=min_rating,
        exclude_genres=excl,
        from_watchlist=from_watchlist,
        exclude_ids=parse_exclude_keys(exclude_ids),
        seed=seed,
        steer=steer,
        more_like=more_like_key,
        limit=limit,
    )
    etag = set_user_cache("recs", current_user.id, res, cache_key, ttl_seconds=180.0)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, no-cache"
    return res


@router.get("/blend", response_model=RecommendationsResponse)
async def get_watch_together_blend(
    request: Request,
    response: Response,
    partner_user_id: int = Query(ge=1),
    media_type: str = Query(default="all", pattern="^(all|movie|tv)$"),
    max_runtime: Optional[int] = Query(default=None, ge=10, le=400),
    include_watchlist: bool = Query(default=True),
    exclude_ids: Optional[str] = Query(default=None, max_length=2500),
    seed: int = Query(default=0, ge=0, le=1_000_000),
    limit: int = Query(default=24, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    rec_service = request.app.state.recommendation_service
    try:
        res = await rec_service.get_watch_together_blend(
            db=db,
            cache_db=cache_db,
            user_id=current_user.id,
            partner_user_id=partner_user_id,
            media_type_filter=media_type,
            max_runtime=max_runtime,
            include_watchlist=include_watchlist,
            exclude_ids=parse_exclude_keys(exclude_ids),
            seed=seed,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    etag = compute_model_etag(res)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, no-cache"
    return res


@router.get("/starter-deck")
async def get_starter_deck(
    request: Request,
    limit: int = Query(default=12, ge=4, le=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    return await request.app.state.recommendation_service.get_starter_deck(
        db=db, cache_db=cache_db, user_id=current_user.id, limit=limit
    )
