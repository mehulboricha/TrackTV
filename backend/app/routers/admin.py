import os
import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    AppSetting,
    EpisodeLog,
    MediaCache,
    PersonCache,
    SeasonCache,
    User,
    UserLibrary,
    WatchProvidersCache,
    utcnow,
)
from app.db.session import engine, get_cache_db, get_db
from app.routers.auth import (
    apply_runtime_settings_from_db,
    get_backups_enabled_flag,
    get_debug_mode_flag,
    to_user_response,
)
from app.schemas.auth import (
    AdminCreateUserRequest,
    AdminSettingsResponse,
    AdminSettingsUpdateRequest,
    AdminUpdateUserRequest,
    AdminUserSummary,
    BackupFileSummary,
    LoginResponse,
    RestoreBackupRequest,
)
from app.services.auth import create_session_token, hash_secret, require_admin, set_session_cookie
from app.services.backup_service import (
    create_rolling_backup_async,
    delete_backup,
    list_backups,
    restore_backup_async,
)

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
    lib_counts = dict(
        (
            await db.execute(
                select(UserLibrary.user_id, func.count()).group_by(UserLibrary.user_id)
            )
        ).all()
    )
    ep_counts = dict(
        (
            await db.execute(
                select(EpisodeLog.user_id, func.count()).group_by(EpisodeLog.user_id)
            )
        ).all()
    )
    return [
        AdminUserSummary(
            **to_user_response(u).model_dump(),
            library_count=int(lib_counts.get(u.id, 0)),
            episode_log_count=int(ep_counts.get(u.id, 0)),
        )
        for u in users
    ]


@router.post("/users", response_model=AdminUserSummary, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: AdminCreateUserRequest,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminUserSummary:
    if not body.password:
        raise HTTPException(
            status_code=400,
            detail="Provide a password for the new user.",
        )

    existing = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Username '{body.username}' already exists")

    user = User(
        username=body.username,
        display_name=body.display_name.strip(),
        avatar_color=body.avatar_color,
        password_hash=hash_secret(body.password),
        pin_hash=None,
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
    request: Request,
    response: Response,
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

    revoke_tokens = False
    if body.username is not None and body.username != user.username:
        clash = (
            await db.execute(select(User).where(User.username == body.username, User.id != user.id))
        ).scalar_one_or_none()
        if clash is not None:
            raise HTTPException(status_code=409, detail=f"Username '{body.username}' already exists")
        user.username = body.username
        revoke_tokens = True
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.role is not None and body.role != user.role:
        user.role = body.role
        revoke_tokens = True
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        if not body.is_active:
            revoke_tokens = True
    if body.avatar_color is not None:
        user.avatar_color = body.avatar_color
    if body.preferred_country is not None:
        user.preferred_country = body.preferred_country
    if body.spoiler_shield is not None:
        user.spoiler_shield = body.spoiler_shield
    if body.password is not None:
        user.password_hash = hash_secret(body.password)
        revoke_tokens = True
    if revoke_tokens:
        user.token_version += 1

    await db.commit()
    await db.refresh(user)
    if revoke_tokens and user.id == admin.id:
        settings = request.app.state.settings
        token = create_session_token(
            user_id=user.id,
            role=user.role,
            secret_key=request.app.state.secret_key,
            ttl_days=settings.session_ttl_days,
            token_version=user.token_version,
        )
        set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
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
        token_version=target.token_version,
    )
    set_session_cookie(response, request, token, settings.session_ttl_days * 86400)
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


async def _tmdb_settings_meta(db: AsyncSession, s) -> tuple[bool, str, str | None]:
    ui_row = await db.get(AppSetting, "tmdb_api_key")
    has_ui = bool(ui_row is not None and ui_row.value.strip())
    key = s.tmdb_api_key.strip()
    if not s.tmdb_configured:
        return False, "none", None
    source = "ui" if has_ui else "env"
    hint = f"••••{key[-4:]}" if len(key) >= 4 else "••••"
    return True, source, hint


@router.get("/settings", response_model=AdminSettingsResponse)
async def get_admin_settings(
    request: Request,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminSettingsResponse:
    s = request.app.state.settings
    await apply_runtime_settings_from_db(db, s)
    tmdb_configured, tmdb_key_source, tmdb_key_hint = await _tmdb_settings_meta(db, s)
    return AdminSettingsResponse(
        debug_mode=await get_debug_mode_flag(db),
        backups_enabled=await get_backups_enabled_flag(db),
        https_only=s.https_only,
        cache_max_mb=s.cache_max_mb,
        metadata_ttl_days=s.metadata_ttl_days,
        watch_providers_ttl_days=s.watch_providers_ttl_days,
        image_cache_ttl_days=s.image_cache_ttl_days,
        backup_retention_count=s.backup_retention_count,
        tmdb_rate_limit_rps=s.tmdb_rate_limit_rps,
        tmdb_configured=tmdb_configured,
        tmdb_key_source=tmdb_key_source,
        tmdb_key_hint=tmdb_key_hint,
    )


@router.patch("/settings", response_model=AdminSettingsResponse)
async def update_admin_settings(
    body: AdminSettingsUpdateRequest,
    request: Request,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminSettingsResponse:
    async def _set_val(key: str, val: str) -> None:
        row = await db.get(AppSetting, key)
        if row is None:
            db.add(AppSetting(key=key, value=val, updated_at=utcnow()))
        else:
            row.value = val
            row.updated_at = utcnow()

    s = request.app.state.settings
    if body.https_only is not None:
        if body.https_only:
            certs_ready = (s.certs_dir / "server.crt").exists() and (s.certs_dir / "server.key").exists()
            https_mgr = getattr(request.app.state, "https_manager", None)
            if not certs_ready or (https_mgr is not None and not https_mgr.is_active):
                raise HTTPException(
                    status_code=400,
                    detail="Generate and activate an HTTPS certificate before enabling HTTPS-only mode.",
                )
        await _set_val("https_only", "true" if body.https_only else "false")
        s.https_only = bool(body.https_only)

    if body.tmdb_api_key is not None:
        cleaned_key = body.tmdb_api_key.strip()
        if cleaned_key:
            await _set_val("tmdb_api_key", cleaned_key)
            s.tmdb_api_key = cleaned_key
        else:
            existing_key = await db.get(AppSetting, "tmdb_api_key")
            if existing_key is not None:
                await db.delete(existing_key)
            s.tmdb_api_key = os.environ.get("TMDB_API_KEY", "").strip()

    if body.debug_mode is not None:
        await _set_val("debug_mode", "true" if body.debug_mode else "false")
    if body.backups_enabled is not None:
        await _set_val("backups_enabled", "true" if body.backups_enabled else "false")

    for key in (
        "cache_max_mb",
        "metadata_ttl_days",
        "watch_providers_ttl_days",
        "image_cache_ttl_days",
        "backup_retention_count",
    ):
        v = getattr(body, key)
        if v is not None:
            await _set_val(key, str(int(v)))
            setattr(s, key, int(v))

    if body.tmdb_rate_limit_rps is not None:
        rps = max(0.5, min(40.0, float(body.tmdb_rate_limit_rps)))
        await _set_val("tmdb_rate_limit_rps", str(rps))
        s.tmdb_rate_limit_rps = rps
        request.app.state.tmdb_client.rate_limiter.set_rate(rps)

    await db.commit()
    tmdb_configured, tmdb_key_source, tmdb_key_hint = await _tmdb_settings_meta(db, s)
    return AdminSettingsResponse(
        debug_mode=await get_debug_mode_flag(db),
        backups_enabled=await get_backups_enabled_flag(db),
        https_only=s.https_only,
        cache_max_mb=s.cache_max_mb,
        metadata_ttl_days=s.metadata_ttl_days,
        watch_providers_ttl_days=s.watch_providers_ttl_days,
        image_cache_ttl_days=s.image_cache_ttl_days,
        backup_retention_count=s.backup_retention_count,
        tmdb_rate_limit_rps=s.tmdb_rate_limit_rps,
        tmdb_configured=tmdb_configured,
        tmdb_key_source=tmdb_key_source,
        tmdb_key_hint=tmdb_key_hint,
    )


@router.post("/cache-gc")
async def trigger_cache_gc(
    request: Request,
    _admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> dict:
    swept = await request.app.state.image_cache.run_cache_gc(cache_db, db=db)
    stats = await request.app.state.image_cache.disk_stats()
    return {"swept": swept, "image_cache": stats}


@router.post("/cache-clear")
async def clear_server_cache(
    request: Request,
    payload: dict = Body(default_factory=dict),
    _admin: User = Depends(require_admin),
    cache_db: AsyncSession = Depends(get_cache_db),
) -> dict:
    scope = str(payload.get("scope") or "images").strip().lower()
    removed_images = await request.app.state.image_cache.clear_image_cache(cache_db)
    cleared_tables = 0
    if scope == "all":
        for model in (SeasonCache, WatchProvidersCache, PersonCache, MediaCache):
            res = await cache_db.execute(delete(model))
            cleared_tables += int(res.rowcount or 0)
        await cache_db.commit()
        try:
            await cache_db.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
            await cache_db.execute(text("VACUUM"))
        except Exception:
            pass
    stats = await request.app.state.image_cache.disk_stats()
    return {"scope": scope, "removed_images": removed_images, "cleared_rows": cleared_tables, "image_cache": stats}


@router.post("/tmdb/test")
async def test_tmdb_key(
    request: Request,
    payload: dict = Body(default_factory=dict),
    _admin: User = Depends(require_admin),
) -> dict:
    s = request.app.state.settings
    raw_key = str(payload.get("tmdb_api_key") or "").strip() or s.tmdb_api_key.strip()
    if not raw_key or raw_key == "your_tmdb_api_key_or_v4_token_here":
        return {"ok": False, "mode": "none", "detail": "No TMDB API key configured."}
    is_v4 = "." in raw_key and len(raw_key) > 40
    mode = "v4" if is_v4 else "v3"
    headers = {"Authorization": f"Bearer {raw_key}"} if is_v4 else {}
    params = {} if is_v4 else {"api_key": raw_key}
    url = f"{s.tmdb_base_url.rstrip('/')}/configuration"
    try:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(url, headers=headers, params=params)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            async with httpx.AsyncClient(
                timeout=5.0, transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0")
            ) as client:
                resp = await client.get(url, headers=headers, params=params)
        if resp.status_code == 200:
            return {"ok": True, "mode": mode, "status_code": 200, "detail": f"Valid TMDB {mode} credentials."}
        return {
            "ok": False,
            "mode": mode,
            "status_code": resp.status_code,
            "detail": f"TMDB rejected key (HTTP {resp.status_code}).",
        }
    except httpx.HTTPError as exc:
        return {"ok": False, "mode": mode, "detail": f"Network error reaching TMDB: {exc.__class__.__name__}"}


@router.get("/backups", response_model=list[BackupFileSummary])
async def get_rolling_backups(
    request: Request,
    _admin: User = Depends(require_admin),
) -> list[BackupFileSummary]:
    return [BackupFileSummary(**b) for b in list_backups(request.app.state.settings)]


@router.post("/backups/run", response_model=BackupFileSummary, status_code=status.HTTP_201_CREATED)
async def trigger_rolling_backup(
    request: Request,
    _admin: User = Depends(require_admin),
) -> BackupFileSummary:
    summary = await create_rolling_backup_async(request.app.state.settings)
    return BackupFileSummary(**summary)


@router.post("/backups/restore")
async def restore_rolling_backup(
    body: RestoreBackupRequest,
    request: Request,
    _admin: User = Depends(require_admin),
) -> dict:
    try:
        safety = await restore_backup_async(request.app.state.settings, body.filename, engine)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "restored", "restored_from": body.filename, "pre_restore_snapshot": safety}


@router.delete("/backups/{filename}", status_code=204)
async def delete_rolling_backup(
    filename: str,
    request: Request,
    _admin: User = Depends(require_admin),
) -> Response:
    try:
        deleted = delete_backup(request.app.state.settings, filename)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Backup not found")
    return Response(status_code=204)
