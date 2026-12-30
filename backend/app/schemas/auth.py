from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


def _clean_username(v: str) -> str:
    cleaned = v.strip().lower()
    if not cleaned or not all(c.isalnum() or c in ("_", "-", ".") for c in cleaned):
        raise ValueError("Username may contain only letters, numbers, '.', '-', and '_'")
    return cleaned


class PublicProfile(BaseModel):
    id: int
    username: str
    display_name: str
    avatar_color: str
    role: str
    has_password: bool


class UserResponse(BaseModel):
    id: int
    username: str
    display_name: str
    avatar_color: str
    role: str
    is_active: bool
    spoiler_shield: bool
    preferred_country: str
    has_password: bool
    using_default_password: bool = False
    debug_mode: bool = False
    impersonated_by_id: Optional[int] = None
    impersonated_by_username: Optional[str] = None
    created_at: datetime


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: Optional[str] = Field(default=None, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, v: str) -> str:
        return v.strip().lower()


class LoginResponse(BaseModel):
    user: UserResponse
    access_token: str


class SetupStatusResponse(BaseModel):
    needs_setup: bool


class InitialSetupRequest(BaseModel):
    username: str = Field(default="admin", min_length=2, max_length=64)
    display_name: str = Field(default="TrackTV Admin", min_length=1, max_length=120)
    password: str = Field(min_length=4, max_length=128)
    preferred_country: str = Field(default="IN", min_length=2, max_length=2)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _clean_username(v)

    @field_validator("preferred_country")
    @classmethod
    def normalize_cc(cls, v: str) -> str:
        return v.strip().upper()


class UpdateMeRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    avatar_color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    preferred_country: Optional[str] = Field(default=None, min_length=2, max_length=2)
    spoiler_shield: Optional[bool] = None
    current_password: Optional[str] = Field(default=None, max_length=128)
    new_password: Optional[str] = Field(default=None, min_length=4, max_length=128)

    @field_validator("preferred_country")
    @classmethod
    def normalize_cc(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v else None


class AdminSettingsResponse(BaseModel):
    debug_mode: bool = False
    backups_enabled: bool = True
    https_only: bool = False
    cache_max_mb: int = 4096
    metadata_ttl_days: int = 175
    watch_providers_ttl_days: int = 14
    image_cache_ttl_days: int = 175
    backup_retention_count: int = 14
    tmdb_rate_limit_rps: float = 10.0
    tmdb_configured: bool = False
    tmdb_key_source: str = "none"
    tmdb_key_hint: Optional[str] = None


class AdminSettingsUpdateRequest(BaseModel):
    debug_mode: Optional[bool] = None
    backups_enabled: Optional[bool] = None
    https_only: Optional[bool] = None
    cache_max_mb: Optional[int] = Field(default=None, ge=128, le=20000)
    metadata_ttl_days: Optional[int] = Field(default=None, ge=1, le=175)
    watch_providers_ttl_days: Optional[int] = Field(default=None, ge=1, le=30)
    image_cache_ttl_days: Optional[int] = Field(default=None, ge=1, le=175)
    backup_retention_count: Optional[int] = Field(default=None, ge=1, le=90)
    tmdb_rate_limit_rps: Optional[float] = Field(default=None, ge=0.5, le=40.0)
    tmdb_api_key: Optional[str] = Field(default=None, max_length=512)


class BackupFileSummary(BaseModel):
    filename: str
    size_bytes: int
    created_at: datetime


class RestoreBackupRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


class AdminUserSummary(UserResponse):
    library_count: int = 0
    episode_log_count: int = 0


class AdminCreateUserRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=4, max_length=128)
    role: Literal["admin", "member"] = "member"
    avatar_color: str = Field(default="#38BDF8", pattern=r"^#[0-9A-Fa-f]{6}$")
    preferred_country: str = Field(default="IN", min_length=2, max_length=2)
    spoiler_shield: bool = True

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        return _clean_username(v)

    @field_validator("preferred_country")
    @classmethod
    def normalize_cc(cls, v: str) -> str:
        return v.strip().upper()


class AdminUpdateUserRequest(BaseModel):
    username: Optional[str] = Field(default=None, min_length=2, max_length=64)
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    role: Optional[Literal["admin", "member"]] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=4, max_length=128)
    avatar_color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    preferred_country: Optional[str] = Field(default=None, min_length=2, max_length=2)
    spoiler_shield: Optional[bool] = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: Optional[str]) -> Optional[str]:
        return _clean_username(v) if v is not None else None

    @field_validator("preferred_country")
    @classmethod
    def normalize_cc(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v else None
