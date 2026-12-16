import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MediaServerToken, User
from app.db.session import get_cache_db, get_db
from app.schemas.phase5 import (
    MediaServerTokenCreateRequest,
    MediaServerTokenResponse,
    MovieCollectionResponse,
    ScrobbleEventResponse,
    ScrobbleResultResponse,
    ServerType,
)
from app.services.auth import get_current_user

router = APIRouter(prefix="/api", tags=["phase5"])


@router.post("/scrobble/{server_type}/{token}", response_model=ScrobbleResultResponse)
async def receive_scrobble(
    server_type: ServerType,
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> ScrobbleResultResponse:
    token_row = (
        await db.execute(
            select(MediaServerToken).where(
                MediaServerToken.webhook_token == token,
                MediaServerToken.server_type == server_type,
            )
        )
    ).scalar_one_or_none()
    if token_row is None:
        raise HTTPException(status_code=404, detail="Invalid media server webhook token")

    content_type = (request.headers.get("content-type") or "").lower()
    raw_payload: dict[str, Any] = {}

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        payload_field = form.get("payload")
        if isinstance(payload_field, str):
            raw_payload = json.loads(payload_field)
        else:
            raise HTTPException(status_code=400, detail="Missing 'payload' field in Plex webhook form")
    else:
        body = await request.body()
        if body:
            try:
                raw_payload = json.loads(body.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc

    scrobble_svc = request.app.state.scrobble_service
    return await scrobble_svc.process_webhook(db, cache_db, token_row, raw_payload)


@router.get("/integrations/tokens", response_model=list[MediaServerTokenResponse])
async def list_media_server_tokens(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MediaServerTokenResponse]:
    return await request.app.state.scrobble_service.list_tokens(db, current_user.id)


@router.post(
    "/integrations/tokens",
    response_model=MediaServerTokenResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_media_server_token(
    body: MediaServerTokenCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MediaServerTokenResponse:
    return await request.app.state.scrobble_service.create_token(
        db, current_user.id, body.server_type, body.name
    )


@router.delete("/integrations/tokens/{token_id}", status_code=204)
async def delete_media_server_token(
    token_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    ok = await request.app.state.scrobble_service.delete_token(db, current_user.id, token_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Webhook token not found")
    return Response(status_code=204)


@router.get("/integrations/events", response_model=list[ScrobbleEventResponse])
async def list_scrobble_events(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ScrobbleEventResponse]:
    return await request.app.state.scrobble_service.list_events(db, current_user.id)


@router.get("/media/movie/{tmdb_id}/collection", response_model=Optional[MovieCollectionResponse])
async def get_movie_collection(
    tmdb_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> Optional[MovieCollectionResponse]:
    return await request.app.state.scrobble_service.get_movie_collection(
        db, cache_db, tmdb_id, current_user.id
    )
