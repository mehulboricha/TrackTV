from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting, EpisodeLog, User, UserLibrary, utcnow
from app.db.session import get_db
from app.routers.auth import get_debug_mode_flag, to_user_response
from app.schemas.auth import (
    AdminCreateUserRequest,
    AdminSettingsResponse,
    AdminSettingsUpdateRequest,
    AdminUpdateUserRequest,
    AdminUserSummary,
    LoginResponse,
)
from app.services.auth import SESSION_COOKIE_NAME, create_session_token, hash_secret, require_admin

router = APIRouter(prefix="/api/admin", tags=["admin"])


async def _build_admin_summary(db: AsyncSession, user: User) -> AdminUserSummary:
    lib_count = int(
        (
            await db.execute(
                select(func.count()).select_from(UserLibrary).where(UserLibrary.user_id == user.id)
            )
        ).scalar_one()
    )
    ep_count = int(
        (
            await db.execute(
                select(func.count()).select_from(EpisodeLog).where(EpisodeLog.user_id == user.id)
            )
        ).scalar_one()
    )
    base = to_user_response(user)
    return AdminUserSummary(
        **base.model_dump(),
        library_count=lib_count,
        episode_log_count=ep_count,
    )


@router.get("/users", response_model=list[AdminUserSummary])
async def list_users(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[AdminUserSummary]:
    users = (await db.execute(select(User).order_by(User.id.asc()))).scalars().all()
    return [await _build_admin_summary(db, u) for u in users]


@router.post("/users", response_model=AdminUserSummary, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminCreateUserRequest,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminUserSummary:
    if not body.password and not body.pin:
        raise HTTPException(
            status_code=400,
            detail="Provide at least a password or a 4-8 digit PIN for the new user.",
        )

    existing = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Username '{body.username}' already exists")

    user = User(
        username=body.username,
        display_name=body.display_name.strip(),
        avatar_color=body.avatar_color,
        password_hash=hash_secret(body.password) if body.password else None,
        pin_hash=hash_secret(body.pin) if body.pin else None,
        role=body.role,
        is_active=True,
        spoiler_shield=body.spoiler_shield,
        preferred_country=body.preferred_country,
        created_at=utcnow(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return await _build_admin_summary(db, user)


@router.patch("/users/{user_id}", response_model=AdminUserSummary)
async def update_user(
    user_id: int,
    body: AdminUpdateUserRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminUserSummary:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if user.id == admin.id:
        if body.is_active is False:
            raise HTTPException(status_code=400, detail="Admin cannot suspend their own active account")
        if body.role == "member":
            active_admins = int(
                (
                    await db.execute(
                        select(func.count())
                        .select_from(User)
                        .where(User.role == "admin", User.is_active.is_(True))
                    )
                ).scalar_one()
            )
            if active_admins <= 1:
                raise HTTPException(status_code=400, detail="Cannot demote the last active admin")

    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
    if body.avatar_color is not None:
        user.avatar_color = body.avatar_color
    if body.preferred_country is not None:
        user.preferred_country = body.preferred_country
    if body.spoiler_shield is not None:
        user.spoiler_shield = body.spoiler_shield
    if body.password is not None:
        user.password_hash = hash_secret(body.password)
    if body.pin is not None:
        user.pin_hash = hash_secret(body.pin)
    elif body.clear_pin:
        user.pin_hash = None

    await db.commit()
    await db.refresh(user)
    return await _build_admin_summary(db, user)


@router.delete("/users/{user_id}", status_code=204)
async def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Admin cannot delete their own account")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    await db.delete(user)
    await db.commit()
    return Response(status_code=204)


@router.post("/users/{user_id}/impersonate", response_model=LoginResponse)
async def impersonate_user(
    user_id: int,
    request: Request,
    response: Response,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Already signed in as this user")
    target = await db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if not target.is_active:
        raise HTTPException(status_code=400, detail="Cannot impersonate a suspended user")

    settings = request.app.state.settings
    token = create_session_token(
        user_id=target.id,
        role=target.role,
        secret_key=request.app.state.secret_key,
        ttl_days=settings.session_ttl_days,
        impersonated_by=admin.id,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=settings.session_ttl_days * 86400,
        path="/",
    )
    debug_mode = await get_debug_mode_flag(db)
    return LoginResponse(
        user=to_user_response(
            target,
            impersonated_by_id=admin.id,
            impersonated_by_username=admin.username,
            debug_mode=debug_mode,
        ),
        access_token=token,
    )


@router.get("/settings", response_model=AdminSettingsResponse)
async def get_admin_settings(
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminSettingsResponse:
    return AdminSettingsResponse(debug_mode=await get_debug_mode_flag(db))


@router.patch("/settings", response_model=AdminSettingsResponse)
async def update_admin_settings(
    body: AdminSettingsUpdateRequest,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminSettingsResponse:
    row = await db.get(AppSetting, "debug_mode")
    val = "true" if body.debug_mode else "false"
    if row is None:
        row = AppSetting(key="debug_mode", value=val, updated_at=utcnow())
        db.add(row)
    else:
        row.value = val
        row.updated_at = utcnow()
    await db.commit()
    return AdminSettingsResponse(debug_mode=body.debug_mode)
