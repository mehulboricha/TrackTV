from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "TrackTV"
    app_version: str = "0.1.0-phase1"

    tmdb_api_key: str = ""
    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_image_base_url: str = "https://image.tmdb.org/t/p"
    tmdb_rate_limit_rps: float = Field(default=10.0, ge=0.5, le=40.0)

    default_country: str = Field(default="IN", min_length=2, max_length=2)
    tz: str = "Asia/Kolkata"

    # Strict <= 175-day cap to comply with TMDB's 6-month caching rule
    metadata_ttl_days: int = Field(default=175, ge=1, le=175)
    watch_providers_ttl_days: int = Field(default=14, ge=1, le=30)
    image_cache_max_mb: int = Field(default=500, ge=32, le=10000)
    image_cache_ttl_days: int = Field(default=175, ge=1, le=175)

    data_dir: Path = Path("/data")
    static_dir: Path = Path("/app/static")
    secret_key: str = ""
    session_ttl_days: int = Field(default=30, ge=1, le=365)
    log_level: str = "INFO"

    @field_validator("default_country")
    @classmethod
    def normalize_country(cls, v: str) -> str:
        return v.strip().upper()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "tracktv.db"

    @property
    def image_cache_dir(self) -> Path:
        return self.data_dir / "image_cache"

    @property
    def tmdb_configured(self) -> bool:
        key = self.tmdb_api_key.strip()
        return bool(key) and key != "your_tmdb_api_key_or_v4_token_here"

    @property
    def is_tmdb_v4_token(self) -> bool:
        key = self.tmdb_api_key.strip()
        return "." in key and len(key) > 40


@lru_cache
def get_settings() -> Settings:
    return Settings()
