from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AppSetting, User, utcnow
from app.db.session import get_db
from app.schemas.auth import (
    InitialSetupRequest,
    LoginRequest,
    LoginResponse,
    PublicProfile,
    SetupStatusResponse,
    UpdateMeRequest,
    UserResponse,
)
from app.services.auth import (
    SESSION_COOKIE_NAME,
    create_session_token,
    get_current_user,
    get_token_payload,
    hash_secret,
    login_rate_limiter,
    set_session_cookie,
    verify_secret,
)
from app.services.user_cache import invalidate_user_cache

router = APIRouter(prefix="/api/auth", tags=["auth"])


async def get_debug_mode_flag(db: AsyncSession) -> bool:
    row = await db.get(AppSetting, "debug_mode")
    return bool(row and row.value.strip().lower() == "true")


async def get_backups_enabled_flag(db: AsyncSession) -> bool:
    row = await db.get(AppSetting, "backups_enabled")
    if row is None:
        return True
    return row.value.strip().lower() != "false"


async def apply_runtime_settings_from_db(db: AsyncSession, settings) -> None:
    """Hydrate mutable cache/retention settings from app_settings into the live Settings instance."""
    int_specs = (
        ("cache_max_mb", 128, 20000),
        ("metadata_ttl_days", 1, 175),
        ("watch_providers_ttl_days", 1, 30),
        ("image_cache_ttl_days", 1, 175),
        ("backup_retention_count", 1, 90),
    )
    for key, lo, hi in int_specs:
        row = await db.get(AppSetting, key)
        if row is not None:
            try:
                val = int(row.value.strip())
                setattr(settings, key, max(lo, min(hi, val)))
            except ValueError:
                pass
    rps_row = await db.get(AppSetting, "tmdb_rate_limit_rps")
    if rps_row is not None:
        try:
            rps_val = float(rps_row.value.strip())
            settings.tmdb_rate_limit_rps = max(0.5, min(40.0, rps_val))
        except ValueError:
            pass
    https_row = await db.get(AppSetting, "https_only")
    certs_ready = (settings.certs_dir / "server.crt").exists() and (settings.certs_dir / "server.key").exists()
    settings.https_only = bool(https_row and https_row.value.strip().lower() == "true" and certs_ready)
    tmdb_row = await db.get(AppSetting, "tmdb_api_key")
    if tmdb_row is not None and tmdb_row.value.strip():
        settings.tmdb_api_key = tmdb_row.value.strip()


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
        using_default_password=using_default,
        debug_mode=effective_debug,
        impersonated_by_id=impersonated_by_id,
        impersonated_by_username=impersonated_by_username,
        created_at=user.created_at,
    )


@router.get("/setup-status", response_model=SetupStatusResponse)
async def get_setup_status(db: AsyncSession = Depends(get_db)) -> SetupStatusResponse:
    count = int((await db.execute(select(func.count()).select_from(User))).scalar_one())
    return SetupStatusResponse(needs_setup=(count == 0))


@router.post("/setup", response_model=LoginResponse, status_code=status.HTTP_201_CREATED)
async def initial_setup(
    body: InitialSetupRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> LoginResponse:
    count = int((await db.execute(select(func.count()).select_from(User))).scalar_one())
    if count > 0:
        raise HTTPException(status_code=409, detail="Initial setup has already been completed")

    admin = User(
        username=body.username,
        display_name=body.display_name.strip(),
        avatar_color="#F59E0B",
        password_hash=hash_secret(body.password),
        pin_hash=None,
        role="admin",
        is_active=True,
        spoiler_shield=True,
        preferred_country=body.preferred_country,
        token_version=1,
        created_at=utcnow(),
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)

    settings = request.app.state.settings
    token = create_session_token(
        user_id=admin.id,
        role=admin.role,
        secret_key=request.app.state.secret_key,
        ttl_days=settings.session_ttl_days,
        token_version=admin.token_version,
    )
    set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
    debug_mode = await get_debug_mode_flag(db)
    return LoginResponse(user=to_user_response(admin, debug_mode=debug_mode), access_token=token)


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
    client_ip = request.client.host if request.client else "unknown"
    login_rate_limiter.check_allowed(client_ip, body.username)

    user = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if user is None or not user.is_active:
        login_rate_limiter.record_failure(client_ip, body.username)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    verified = False
    if body.password and verify_secret(body.password, user.password_hash):
        verified = True
    elif not user.password_hash:
        # Passwordless household profile if explicitly created without credentials
        verified = True

    if not verified:
        login_rate_limiter.record_failure(client_ip, body.username)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    login_rate_limiter.clear(client_ip, body.username)
    settings = request.app.state.settings
    token = create_session_token(
        user_id=user.id,
        role=user.role,
        secret_key=request.app.state.secret_key,
        ttl_days=settings.session_ttl_days,
        token_version=user.token_version,
    )
    set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
    debug_mode = await get_debug_mode_flag(db)
    return LoginResponse(user=to_user_response(user, debug_mode=debug_mode), access_token=token)


@router.post("/logout", status_code=204)
async def logout() -> Response:
    resp = Response(status_code=204)
    resp.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return resp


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
        token_version=admin_user.token_version,
    )
    set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
    debug_mode = await get_debug_mode_flag(db)
    return LoginResponse(user=to_user_response(admin_user, debug_mode=debug_mode), access_token=token)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    body: UpdateMeRequest,
    request: Request,
    response: Response,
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

    creds_changed = False
    if body.new_password is not None:
        if user.password_hash and not verify_secret(body.current_password or "", user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        user.password_hash = hash_secret(body.new_password)
        creds_changed = True

    if creds_changed:
        user.token_version += 1

    await db.commit()
    invalidate_user_cache(user.id)
    await db.refresh(user)
    if creds_changed:
        settings = request.app.state.settings
        token = create_session_token(
            user_id=user.id,
            role=user.role,
            secret_key=request.app.state.secret_key,
            ttl_days=settings.session_ttl_days,
            token_version=user.token_version,
        )
        set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
    debug_mode = await get_debug_mode_flag(db)
    return to_user_response(user, debug_mode=debug_mode)
