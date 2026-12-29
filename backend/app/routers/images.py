from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_cache_db
from app.services.tmdb_client import TMDBCircuitOpenError, TMDBUpstreamError

router = APIRouter(tags=["images"])


@router.get("/api/images/{size}/{file_path}")
async def proxy_image(
    request: Request,
    size: str,
    file_path: str,
    cache_db: AsyncSession = Depends(get_cache_db),
) -> Response:
    image_cache = request.app.state.image_cache
    try:
        disk_path, webp_bytes, file_key, dominant_hex, muted_hex = await image_cache.get_or_fetch_webp_path(
            cache_db, size=size, filename=file_path
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except TMDBCircuitOpenError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except TMDBUpstreamError as exc:
        status = 404 if exc.status_code == 404 else 502
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    headers = {
        "Cache-Control": "public, max-age=15120000, immutable",
        "ETag": f'"{file_key}"',
    }
    if dominant_hex:
        headers["X-TrackTV-Accent"] = dominant_hex
    if muted_hex:
        headers["X-TrackTV-Muted"] = muted_hex

    inm = request.headers.get("If-None-Match", "")
    if inm and file_key in inm:
        return Response(status_code=304, headers=headers)

    if disk_path is not None:
        return FileResponse(disk_path, media_type="image/webp", headers=headers)
    return Response(content=webp_bytes, media_type="image/webp", headers=headers)
