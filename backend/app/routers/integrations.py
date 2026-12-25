from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_cache_db, get_db
from app.services.auth import get_current_user, require_admin
from app.services.integrations_service import (
    load_integrations_config,
    public_integrations_view,
    pull_media_server_inventory,
    run_ai_deep_cut_curator,
    save_integrations_config,
    submit_arr_request,
)

router = APIRouter(prefix="/api", tags=["integrations"])


class IntegrationsConfigUpdateRequest(BaseModel):
    media_server_type: Optional[str] = Field(default=None, max_length=24)
    media_server_url: Optional[str] = Field(default=None, max_length=255)
    media_server_api_key: Optional[str] = Field(default=None, max_length=255)
    arr_provider: Optional[str] = Field(default=None, max_length=24)
    arr_url: Optional[str] = Field(default=None, max_length=255)
    arr_api_key: Optional[str] = Field(default=None, max_length=255)
    ai_provider: Optional[str] = Field(default=None, max_length=24)
    ai_api_key: Optional[str] = Field(default=None, max_length=255)
    ai_model: Optional[str] = Field(default=None, max_length=64)
    ai_base_url: Optional[str] = Field(default=None, max_length=255)


class ArrMediaRequest(BaseModel):
    media_type: str = Field(pattern="^(movie|tv)$")
    tmdb_id: int = Field(ge=1)
    title: str = Field(default="", max_length=255)


@router.get("/integrations/config")
async def get_integrations_config(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = await load_integrations_config(db)
    return public_integrations_view(cfg)


@router.put("/integrations/config")
async def update_integrations_config(
    body: IntegrationsConfigUpdateRequest,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = await save_integrations_config(db, body.model_dump(exclude_none=True))
    return public_integrations_view(cfg)


@router.post("/integrations/pull-sync")
async def trigger_pull_sync(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = await load_integrations_config(db)
    try:
        return await pull_media_server_inventory(db, current_user.id, cfg)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Media server sync failed: {exc}") from exc


@router.get("/integrations/arr-status")
async def get_arr_status(
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = await load_integrations_config(db)
    configured = bool(cfg.get("arr_provider") and cfg.get("arr_url") and cfg.get("arr_api_key"))
    ai_configured = bool(cfg.get("ai_provider") and cfg.get("ai_api_key"))
    return {
        "configured": configured,
        "provider": cfg.get("arr_provider") if configured else None,
        "ai_configured": ai_configured,
    }


@router.post("/integrations/request")
async def request_media_via_arr(
    body: ArrMediaRequest,
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cfg = await load_integrations_config(db)
    try:
        return await submit_arr_request(cfg, body.media_type, body.tmdb_id, body.title)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Request failed: {exc}") from exc


@router.post("/recommendations/ai-curator")
async def ai_deep_cut_curator(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> dict:
    cfg = await load_integrations_config(db)
    try:
        gems = await run_ai_deep_cut_curator(
            db, cache_db, current_user.id, cfg, request.app.state.media_service
        )
        return {"results": gems}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"AI curator failed: {exc}") from exc
