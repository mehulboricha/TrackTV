from datetime import date

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
import app.db.session as session_mod
from app.db.session import get_cache_db, get_db
from app.schemas.importers import ImportFormat, ImportJobResponse, SyncStatusResponse
from app.services.auth import get_current_user, require_admin
from app.services.backup_service import create_sqlite_snapshot_async, export_user_json_backup
from app.services.imdb_sync_service import (
    get_sync_status,
    run_imdb_bulk_sync,
    run_returning_tv_changes_sync,
)

router = APIRouter(prefix="/api", tags=["importers"])


@router.post("/imports/preview")
async def preview_import(
    request: Request,
    file: UploadFile = File(...),
    source_format: ImportFormat = Form(default="auto"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(raw) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Import file exceeds 50 MB limit")
    importer = request.app.state.importer_service
    try:
        return await importer.preview_import(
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


@router.get("/imports/export/tvtime.csv")
async def export_tvtime_csv(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    csv_text = await request.app.state.importer_service.export_tvtime_csv(db, current_user.id)
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tracktv-tvtime-export.csv"'},
    )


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
    return await request.app.state.importer_service.list_jobs(db, current_user.id)


@router.get("/imports/jobs/{job_id}", response_model=ImportJobResponse)
async def get_import_job(
    job_id: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ImportJobResponse:
    job = await request.app.state.importer_service.get_job(db, current_user.id, job_id)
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
    job = await request.app.state.importer_service.cancel_job(db, current_user.id, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    return job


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
    snapshot = await create_sqlite_snapshot_async(request.app.state.settings)
    background_tasks.add_task(lambda p: p.unlink(missing_ok=True), snapshot)
    stamp = date.today().strftime("%Y%m%d")
    return FileResponse(
        path=snapshot,
        media_type="application/x-sqlite3",
        filename=f"tracktv-db-{stamp}.sqlite",
    )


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
