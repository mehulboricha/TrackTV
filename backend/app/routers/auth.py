from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting, User
from app.db.session import get_db
from app.schemas.auth import (
    LoginRequest,
    LoginResponse,
    PublicProfile,
    UpdateMeRequest,
    UserResponse,
)
from app.services.auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_current_user,
    get_token_payload,
    hash_secret,
    verify_secret,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def get_debug_mode_flag(db: AsyncSession) -> bool:
    row = await db.get(AppSetting, "debug_mode")
    return bool(row and row.value.strip().lower() == "true")


def to_user_response(
    user: User,
    impersonated_by_id: int | None = None,
    impersonated_by_username: str | None = None,
    debug_mode: bool = False,
) -> UserResponse:
    using_default = user.username == "tracktv" and verify_secret("tracktv", user.password_hash)
    effective_debug = bool(debug_mode and user.role == "admin")
    return UserResponse(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        avatar_color=user.avatar_color,
        role=user.role,
        is_active=user.is_active,
        spoiler_shield=user.spoiler_shield,
        preferred_country=user.preferred_country,
        has_password=bool(user.password_hash),
        has_pin=bool(user.pin_hash),
        using_default_password=using_default,
        debug_mode=effective_debug,
        impersonated_by_id=impersonated_by_id,
        impersonated_by_username=impersonated_by_username,
        created_at=user.created_at,
    )


@router.get("/profiles", response_model=list[PublicProfile])
async def list_public_profiles(db: AsyncSession = Depends(get_db)) -> list[PublicProfile]:
    rows = (
        await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.id.asc()))
    ).scalars().all()
    return [
        PublicProfile(
            id=u.id,
            username=u.username,
            display_name=u.display_name,
            avatar_color=u.avatar_color,
            role=u.role,
            has_password=bool(u.password_hash),
            has_pin=bool(u.pin_hash),
        )
        for u in rows
    ]


@router.post("/login", response_model=LoginResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    user = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    verified = False
    if body.password and verify_secret(body.password, user.password_hash):
        verified = True
    elif body.pin and verify_secret(body.pin, user.pin_hash):
        verified = True
    elif not user.password_hash and not user.pin_hash:
        # Passwordless household profile if explicitly created without credentials
        verified = True

    if not verified:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    settings = request.app.state.settings
    token = create_session_token(
        user_id=user.id,
        role=user.role,
        secret_key=request.app.state.secret_key,
        ttl_days=settings.session_ttl_days,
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
    return LoginResponse(user=to_user_response(user, debug_mode=debug_mode), access_token=token)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> Response:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return Response(status_code=204)


@router.get("/me", response_model=UserResponse)
async def get_me(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    payload = await get_token_payload(request)
    imp_id = payload.get("imp_by") if payload else None
    imp_username = None
    if imp_id:
        imp_user = await db.get(User, int(imp_id))
        imp_username = imp_user.username if imp_user else None
    debug_mode = await get_debug_mode_flag(db)
    return to_user_response(
        current_user,
        impersonated_by_id=int(imp_id) if imp_id else None,
        impersonated_by_username=imp_username,
        debug_mode=debug_mode,
    )


@router.post("/stop-impersonate", response_model=LoginResponse)
async def stop_impersonate(
    request: Request,
    response: Response,
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    payload = await get_token_payload(request)
    imp_id = payload.get("imp_by") if payload else None
    if not imp_id:
        raise HTTPException(status_code=400, detail="Current session is not impersonating another user")

    admin_user = await db.get(User, int(imp_id))
    if admin_user is None or not admin_user.is_active or admin_user.role != "admin":
        raise HTTPException(status_code=403, detail="Original admin account is no longer active")

    settings = request.app.state.settings
    token = create_session_token(
        user_id=admin_user.id,
        role=admin_user.role,
        secret_key=request.app.state.secret_key,
        ttl_days=settings.session_ttl_days,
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
    return LoginResponse(user=to_user_response(admin_user, debug_mode=debug_mode), access_token=token)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    body: UpdateMeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    user = await db.get(User, current_user.id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.avatar_color is not None:
        user.avatar_color = body.avatar_color
    if body.preferred_country is not None:
        user.preferred_country = body.preferred_country
    if body.spoiler_shield is not None:
        user.spoiler_shield = body.spoiler_shield

    if body.new_password is not None:
        if user.password_hash and not verify_secret(body.current_password or "", user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        user.password_hash = hash_secret(body.new_password)

    if body.new_pin is not None:
        user.pin_hash = hash_secret(body.new_pin)
    elif body.clear_pin:
        if not user.password_hash:
            raise HTTPException(status_code=400, detail="Cannot clear PIN when no password is set")
        user.pin_hash = None

    await db.commit()
    await db.refresh(user)
    debug_mode = await get_debug_mode_flag(db)
    return to_user_response(user, debug_mode=debug_mode)
