from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NotificationChannel, User
from app.db.session import get_cache_db, get_db
from app.schemas.calendar import (
    CalendarResponse,
    CalendarTokenResponse,
    NotificationChannelCreateRequest,
    NotificationChannelResponse,
)
from app.services.auth import get_current_user
from app.services.user_cache import get_user_cache, set_user_cache

router = APIRouter(prefix="/api", tags=["calendar"])


@router.get("/calendar", response_model=CalendarResponse)
async def get_release_calendar(
    request: Request,
    response: Response,
    start: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
):
    cache_key = f"{start or ''}:{end or ''}"
    cached = get_user_cache("calendar", current_user.id, cache_key, ttl_seconds=300.0)
    if cached is not None:
        res, etag = cached
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
        response.headers["ETag"] = etag
        response.headers["Cache-Control"] = "private, no-cache"
        return res

    res = await request.app.state.calendar_service.get_calendar(
        db, cache_db, current_user.id, start_date=start, end_date=end
    )
    etag = set_user_cache("calendar", current_user.id, res, cache_key, ttl_seconds=300.0)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "private, no-cache"
    return res


@router.get("/calendar/token", response_model=CalendarTokenResponse)
async def get_calendar_token(
    request: Request,
    rotate: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CalendarTokenResponse:
    token = await request.app.state.calendar_service.get_or_create_ics_token(db, current_user.id, rotate=rotate)
    return CalendarTokenResponse(ics_token=token, feed_path=f"/api/calendar/feed/{token}.ics")


@router.get("/calendar/feed/{token}.ics")
async def download_ics_feed(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> Response:
    ics_text = await request.app.state.calendar_service.build_ics_by_token(db, cache_db, token)
    if ics_text is None:
        raise HTTPException(status_code=404, detail="Calendar feed not found")
    return Response(
        content=ics_text,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'inline; filename="tracktv-calendar.ics"'},
    )


@router.get("/notifications/channels", response_model=list[NotificationChannelResponse])
async def list_notification_channels(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationChannelResponse]:
    return await request.app.state.calendar_service.list_channels(db, current_user.id)


@router.post(
    "/notifications/channels",
    response_model=NotificationChannelResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_notification_channel(
    body: NotificationChannelCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NotificationChannelResponse:
    return await request.app.state.calendar_service.create_channel(db, current_user.id, body)


@router.delete("/notifications/channels/{channel_id}", status_code=204)
async def delete_notification_channel(
    channel_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    ok = await request.app.state.calendar_service.delete_channel(db, current_user.id, channel_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Notification channel not found")
    return Response(status_code=204)


@router.post("/notifications/channels/{channel_id}/test")
async def test_notification_channel(
    channel_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ch = (
        await db.execute(
            select(NotificationChannel).where(
                NotificationChannel.id == channel_id, NotificationChannel.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    if ch is None:
        raise HTTPException(status_code=404, detail="Notification channel not found")

    try:
        await request.app.state.calendar_service.send_channel_notification(
            db,
            ch,
            "TrackTV Test Notification",
            f"Connected successfully for @{current_user.username}!",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Webhook delivery failed: {exc}") from exc
    return {"delivered": True}
