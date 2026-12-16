from datetime import date
import json
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import NotificationChannel, User
import app.db.session as session_mod
from app.db.session import get_cache_db, get_db
from app.schemas.phase3 import (
    CalendarResponse,
    CalendarTokenResponse,
    ImportFormat,
    ImportJobResponse,
    NotificationChannelCreateRequest,
    NotificationChannelResponse,
    StatsOverviewResponse,
    SyncStatusResponse,
)
from app.services.auth import get_current_user, require_admin
from app.services.backup_service import create_sqlite_snapshot, export_user_json_backup
from app.services.imdb_sync_service import (
    get_sync_status,
    run_imdb_bulk_sync,
    run_returning_tv_changes_sync,
)
from app.services.stats_service import compute_stats_overview

router = APIRouter(prefix="/api", tags=["phase3"])


# =============================================================================
# IMPORTERS
# =============================================================================


@router.post("/imports/upload", response_model=ImportJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_import(
    request: Request,
    file: UploadFile = File(...),
    source_format: ImportFormat = Form(default="auto"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportJobResponse:
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Import file exceeds 50 MB limit")

    importer = request.app.state.importer_service
    try:
        return await importer.enqueue_import(
            db,
            user_id=current_user.id,
            source_format=source_format,
            filename=file.filename or "import.dat",
            raw_bytes=raw,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to parse import file: {exc}") from exc


@router.get("/imports/jobs", response_model=list[ImportJobResponse])
async def list_import_jobs(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ImportJobResponse]:
    importer = request.app.state.importer_service
    return await importer.list_jobs(db, current_user.id)


@router.get("/imports/jobs/{job_id}", response_model=ImportJobResponse)
async def get_import_job(
    job_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportJobResponse:
    importer = request.app.state.importer_service
    job = await importer.get_job(db, current_user.id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    return job


@router.post("/imports/jobs/{job_id}/cancel", response_model=ImportJobResponse)
async def cancel_import_job(
    job_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportJobResponse:
    importer = request.app.state.importer_service
    job = await importer.cancel_job(db, current_user.id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    return job


# =============================================================================
# PORTABLE BACKUPS
# =============================================================================


@router.get("/backup/export.json")
async def download_json_backup(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    payload = await export_user_json_backup(db, current_user)
    stamp = date.today().strftime("%Y%m%d")
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": f'attachment; filename="tracktv-{current_user.username}-{stamp}.json"'
        },
    )


@router.get("/admin/backup/sqlite")
async def download_sqlite_backup(
    request: Request,
    background_tasks: BackgroundTasks,
    _admin: User = Depends(require_admin),
) -> FileResponse:
    settings = request.app.state.settings
    snapshot = create_sqlite_snapshot(settings)
    background_tasks.add_task(lambda p: p.unlink(missing_ok=True), snapshot)
    stamp = date.today().strftime("%Y%m%d")
    return FileResponse(
        path=snapshot,
        media_type="application/x-sqlite3",
        filename=f"tracktv-db-{stamp}.sqlite",
    )


# =============================================================================
# ADMIN SYNC CONTROLS (IMDb Bulk + Daily TV Changes)
# =============================================================================


@router.get("/admin/sync/status", response_model=SyncStatusResponse)
async def sync_status(
    _admin: User = Depends(require_admin),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> SyncStatusResponse:
    data = await get_sync_status(cache_db)
    return SyncStatusResponse(**data)


@router.post("/admin/sync/imdb", status_code=status.HTTP_202_ACCEPTED)
async def trigger_imdb_sync(
    request: Request,
    background_tasks: BackgroundTasks,
    _admin: User = Depends(require_admin),
) -> dict:
    settings = request.app.state.settings
    background_tasks.add_task(run_imdb_bulk_sync, settings, session_mod.CacheSessionLocal)
    return {"started": True, "job": "imdb_ratings"}


@router.post("/admin/sync/tv-changes")
async def trigger_tv_changes_sync(
    request: Request,
    _admin: User = Depends(require_admin),
) -> dict:
    return await run_returning_tv_changes_sync(
        request.app.state.media_service,
        session_mod.AsyncSessionLocal,
        session_mod.CacheSessionLocal,
        request.app.state.calendar_service,
    )


# =============================================================================
# RELEASE CALENDAR, .ICS FEED & WEBHOOK ALERTS
# =============================================================================


@router.get("/calendar", response_model=CalendarResponse)
async def get_release_calendar(
    request: Request,
    start: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> CalendarResponse:
    cal_svc = request.app.state.calendar_service
    return await cal_svc.get_calendar(db, cache_db, current_user.id, start_date=start, end_date=end)


@router.get("/calendar/token", response_model=CalendarTokenResponse)
async def get_calendar_token(
    request: Request,
    rotate: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CalendarTokenResponse:
    cal_svc = request.app.state.calendar_service
    token = await cal_svc.get_or_create_ics_token(db, current_user.id, rotate=rotate)
    return CalendarTokenResponse(ics_token=token, feed_path=f"/api/calendar/feed/{token}.ics")


@router.get("/calendar/feed/{token}.ics")
async def download_ics_feed(
    token: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> Response:
    cal_svc = request.app.state.calendar_service
    ics_text = await cal_svc.build_ics_by_token(db, cache_db, token)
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
    cal_svc = request.app.state.calendar_service
    return await cal_svc.list_channels(db, current_user.id)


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
    cal_svc = request.app.state.calendar_service
    return await cal_svc.create_channel(db, current_user.id, body)


@router.delete("/notifications/channels/{channel_id}", status_code=204)
async def delete_notification_channel(
    channel_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    cal_svc = request.app.state.calendar_service
    ok = await cal_svc.delete_channel(db, current_user.id, channel_id)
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

    cal_svc = request.app.state.calendar_service
    try:
        await cal_svc.send_channel_notification(
            db,
            ch,
            "TrackTV Test Notification",
            f"Connected successfully for @{current_user.username}!",
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Webhook delivery failed: {exc}") from exc
    return {"delivered": True}


# =============================================================================
# STATS & YEARLY WRAPPED
# =============================================================================


@router.get("/stats/overview", response_model=StatsOverviewResponse)
async def stats_overview(
    request: Request,
    year: Optional[int] = Query(default=None, ge=1990, le=2100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> StatsOverviewResponse:
    settings = request.app.state.settings
    return await compute_stats_overview(db, cache_db, current_user.id, year=year, tz_name=settings.tz)
