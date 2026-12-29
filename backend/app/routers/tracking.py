from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_cache_db, get_db
from app.schemas.media import MediaType
from app.schemas.tracking import (
    BulkSeasonWatchRequest,
    CustomListCreateRequest,
    CustomListDetailResponse,
    CustomListItemAddRequest,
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
    ShowProgressResponse,
    UpNextQueueResponse,
)
from app.services.auth import get_current_user
from app.services.user_cache import get_user_cache, serialize_with_etag

router = APIRouter(prefix="/api", tags=["tracking"])


@router.get("/tracking/up-next", response_model=UpNextQueueResponse)
async def get_up_next(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.tracking_service
    res = await service.get_up_next_queue(db, cache_db, current_user)
    cached = get_user_cache("up_next", current_user.id, f"s:{int(current_user.spoiler_shield)}")
    if cached is not None:
        _, etag = cached
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "private, no-cache"
    return res


@router.get("/tracking/shows/{tmdb_id}/progress", response_model=ShowProgressResponse)
async def get_show_progress(
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ShowProgressResponse:
    service = request.app.state.tracking_service
    return await service.get_show_progress(db, cache_db, current_user.id, tmdb_id)


@router.post("/tracking/episodes/watch", response_model=ShowProgressResponse)
async def watch_episode(
    body: EpisodeWatchRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ShowProgressResponse:
    service = request.app.state.tracking_service
    return await service.watch_episode(db, cache_db, current_user.id, body)


@router.delete(
    "/tracking/episodes/watch/{tmdb_id}/{season_number}/{episode_number}",
    response_model=ShowProgressResponse,
)
async def unwatch_episode(
    tmdb_id: int,
    season_number: int,
    episode_number: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ShowProgressResponse:
    service = request.app.state.tracking_service
    return await service.unwatch_episode(db, cache_db, current_user.id, tmdb_id, season_number, episode_number)


@router.patch("/tracking/episodes/log", response_model=EpisodeLogResponse)
async def update_episode_log(
    body: EpisodeLogUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> EpisodeLogResponse:
    service = request.app.state.tracking_service
    return await service.update_episode_log(db, cache_db, current_user.id, body)


@router.post("/tracking/episodes/mark-season", response_model=ShowProgressResponse)
async def mark_season(
    body: BulkSeasonWatchRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ShowProgressResponse:
    service = request.app.state.tracking_service
    return await service.mark_season(db, cache_db, current_user.id, body)


@router.post("/tracking/episodes/mark-up-to", response_model=ShowProgressResponse)
async def mark_up_to_here(
    body: MarkUpToHereRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ShowProgressResponse:
    service = request.app.state.tracking_service
    return await service.mark_up_to_here(db, cache_db, current_user.id, body)


@router.get("/tracking/rewatch/{media_type}/{tmdb_id}", response_model=list[RewatchCycleResponse])
async def list_rewatch_cycles(
    media_type: MediaType,
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[RewatchCycleResponse]:
    service = request.app.state.tracking_service
    return await service.list_cycles(db, current_user.id, media_type, tmdb_id)


@router.post("/tracking/rewatch/{media_type}/{tmdb_id}/start", response_model=list[RewatchCycleResponse])
async def start_rewatch(
    media_type: MediaType,
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> list[RewatchCycleResponse]:
    service = request.app.state.tracking_service
    return await service.start_rewatch(db, cache_db, current_user.id, media_type, tmdb_id)


@router.post("/tracking/rewatch/{media_type}/{tmdb_id}/complete", response_model=list[RewatchCycleResponse])
async def complete_rewatch(
    media_type: MediaType,
    tmdb_id: int,
    body: RewatchCompleteRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> list[RewatchCycleResponse]:
    service = request.app.state.tracking_service
    try:
        return await service.complete_watch_cycle(db, cache_db, current_user.id, media_type, tmdb_id, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =============================================================================
# CUSTOM LISTS
# =============================================================================


@router.get("/lists", response_model=list[CustomListResponse])
async def list_custom_lists(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    service = request.app.state.tracking_service
    res = await service.list_custom_lists(db, cache_db, current_user.id)
    raw_bytes, etag = serialize_with_etag(res)
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=raw_bytes, media_type="application/json", headers=headers)


@router.post("/lists", response_model=CustomListResponse, status_code=status.HTTP_201_CREATED)
async def create_custom_list(
    body: CustomListCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CustomListResponse:
    service = request.app.state.tracking_service
    return await service.create_custom_list(db, current_user.id, body)


@router.get("/lists/{list_id}", response_model=CustomListDetailResponse)
async def get_custom_list(
    list_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CustomListDetailResponse:
    service = request.app.state.tracking_service
    detail = await service.get_custom_list_detail(db, cache_db, current_user.id, list_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return detail


@router.patch("/lists/{list_id}", response_model=CustomListResponse)
async def update_custom_list(
    list_id: int,
    body: CustomListUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CustomListResponse:
    service = request.app.state.tracking_service
    updated = await service.update_custom_list(db, cache_db, current_user.id, list_id, body)
    if updated is None:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return updated


@router.delete("/lists/{list_id}", status_code=204)
async def delete_custom_list(
    list_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    service = request.app.state.tracking_service
    deleted = await service.delete_custom_list(db, current_user.id, list_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return Response(status_code=204)


@router.post("/lists/{list_id}/items", response_model=CustomListDetailResponse)
async def add_custom_list_item(
    list_id: int,
    body: CustomListItemAddRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CustomListDetailResponse:
    service = request.app.state.tracking_service
    detail = await service.add_item_to_list(db, cache_db, current_user.id, list_id, body.media_type, body.tmdb_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return detail


@router.delete("/lists/{list_id}/items/{media_type}/{tmdb_id}", response_model=CustomListDetailResponse)
async def remove_custom_list_item(
    list_id: int,
    media_type: MediaType,
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CustomListDetailResponse:
    service = request.app.state.tracking_service
    detail = await service.remove_item_from_list(db, cache_db, current_user.id, list_id, media_type, tmdb_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return detail


@router.get("/lists/{list_id}/arr-feed")
async def get_list_arr_feed(
    list_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    feed = await request.app.state.tracking_service.get_arr_feed_for_list(db, cache_db, current_user.id, list_id)
    if feed is None:
        raise HTTPException(status_code=404, detail="Custom list not found")
    return feed


@router.get("/household/nudges", response_model=list[HouseholdNudgeResponse])
async def list_household_nudges(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[HouseholdNudgeResponse]:
    return await request.app.state.tracking_service.list_household_nudges(db, current_user.id)


@router.post("/household/nudges", response_model=HouseholdNudgeResponse, status_code=status.HTTP_201_CREATED)
async def create_household_nudge(
    body: HouseholdNudgeCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HouseholdNudgeResponse:
    try:
        return await request.app.state.tracking_service.create_household_nudge(db, current_user, body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/household/nudges/{nudge_id}/dismiss", status_code=204)
async def dismiss_household_nudge(
    nudge_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    ok = await request.app.state.tracking_service.dismiss_household_nudge(db, current_user.id, nudge_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Nudge not found")
    return Response(status_code=204)
