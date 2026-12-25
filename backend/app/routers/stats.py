from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User
from app.db.session import get_cache_db, get_db
from app.schemas.stats import StatsOverviewResponse
from app.services.auth import get_current_user
from app.services.stats_service import compute_stats_overview

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("/overview", response_model=StatsOverviewResponse)
async def stats_overview(
    request: Request,
    year: Optional[int] = Query(default=None, ge=1990, le=2100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> StatsOverviewResponse:
    settings = request.app.state.settings
    return await compute_stats_overview(db, cache_db, current_user.id, year=year, tz_name=settings.tz)
