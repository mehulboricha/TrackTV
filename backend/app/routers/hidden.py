from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_cache_db, get_db
from app.schemas.hidden import HideTitleRequest, HiddenTitleResponse
from app.services.auth import get_current_user
from app.services.user_cache import invalidate_user_cache

router = APIRouter(prefix="/api/hidden", tags=["hidden"])


@router.get("", response_model=list[HiddenTitleResponse])
async def list_hidden(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> list[HiddenTitleResponse]:
    service = request.app.state.hidden_title_service
    return await service.list_hidden(db, cache_db, current_user.id)


@router.post("", response_model=HiddenTitleResponse, status_code=status.HTTP_201_CREATED)
async def hide_title(
    body: HideTitleRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HiddenTitleResponse:
    service = request.app.state.hidden_title_service
    res = await service.hide(
        db,
        current_user.id,
        body.tmdb_id,
        body.media_type,
        body.title,
        body.poster_path,
    )
    invalidate_user_cache(current_user.id)
    return res


@router.delete("/{media_type}/{tmdb_id}", status_code=204)
async def unhide_title(
    media_type: str,
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    service = request.app.state.hidden_title_service
    if not await service.unhide(db, current_user.id, media_type, tmdb_id):
        raise HTTPException(status_code=404, detail="Hidden title not found")
    invalidate_user_cache(current_user.id)
    return Response(status_code=204)
