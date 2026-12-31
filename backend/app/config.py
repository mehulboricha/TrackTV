from functools import lru_cache
from pathlib import Path
from typing import Optional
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
    app_version: str = "2.0.0"

    tmdb_api_key: str = ""
    tmdb_base_url: str = "https://api.themoviedb.org/3"
    tmdb_image_base_url: str = "https://image.tmdb.org/t/p"
    tmdb_rate_limit_rps: float = Field(default=10.0, ge=0.5, le=40.0)

    default_country: str = Field(default="IN", min_length=2, max_length=2)
    tz: str = "Asia/Kolkata"

    # Cache & retention defaults (overridable live via Admin UI in app_settings)
    metadata_ttl_days: int = Field(default=175, ge=1, le=175)
    watch_providers_ttl_days: int = Field(default=14, ge=1, le=30)
    cache_max_mb: int = Field(default=4096, ge=128, le=20000)
    image_cache_max_mb: Optional[int] = Field(default=None, ge=32, le=20000)
    image_cache_ttl_days: int = Field(default=175, ge=1, le=175)
    imdb_sync_interval_hours: int = Field(default=24, ge=1, le=168)

    data_dir: Path = Path("/data")
    config_dir: Optional[Path] = None
    cache_dir: Optional[Path] = None
    static_dir: Path = Path("/app/static")
    secret_key: str = ""
    admin_initial_password: str = ""
    https_port: int = Field(default=4568, ge=1, le=65535)
    https_only: bool = False
    backup_retention_count: int = Field(default=14, ge=1, le=90)
    session_ttl_days: int = Field(default=30, ge=1, le=365)
    log_level: str = "WARNING"
    memory_profile: str = "auto"

    def model_post_init(self, __context) -> None:
        if self.image_cache_max_mb is not None and "cache_max_mb" not in self.model_fields_set:
            self.cache_max_mb = max(128, min(20000, int(self.image_cache_max_mb)))

    @field_validator("default_country")
    @classmethod
    def normalize_country(cls, v: str) -> str:
        return v.strip().upper()

    @property
    def resolved_config_dir(self) -> Path:
        return self.config_dir or (self.data_dir / "config")

    @property
    def resolved_cache_dir(self) -> Path:
        return self.cache_dir or (self.data_dir / "cache")

    @property
    def db_path(self) -> Path:
        return self.resolved_config_dir / "tracktv.db"

    @property
    def cache_db_path(self) -> Path:
        return self.resolved_cache_dir / "cache.db"

    @property
    def image_cache_dir(self) -> Path:
        return self.resolved_cache_dir / "image_cache"

    @property
    def imports_dir(self) -> Path:
        return self.resolved_cache_dir / "imports"

    @property
    def certs_dir(self) -> Path:
        return self.resolved_config_dir / "certs"

    @property
    def backups_dir(self) -> Path:
        return self.resolved_cache_dir / "backups"

    @property
    def secret_key_path(self) -> Path:
        return self.resolved_config_dir / ".secret_key"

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


@lru_cache
def detect_runtime_profile() -> dict[str, int]:
    """Scale worker threads, SQLite helpers, and LRU caps from cgroup/affinity CPUs & RAM."""
    import math
    import os

    cpus = max(1, os.cpu_count() or 2)
    try:
        if hasattr(os, "sched_getaffinity"):
            aff = len(os.sched_getaffinity(0))
            if aff >= 1:
                cpus = min(cpus, aff)
    except OSError:
        pass
    try:
        cpu_max = Path("/sys/fs/cgroup/cpu.max")
        if cpu_max.exists():
            parts = cpu_max.read_text().strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                quota, period = int(parts[0]), max(1, int(parts[1]))
                cpus = max(1, min(cpus, math.ceil(quota / period)))
        else:
            q_p = Path("/sys/fs/cgroup/cpu/cpu.cfs_quota_us")
            p_p = Path("/sys/fs/cgroup/cpu/cpu.cfs_period_us")
            if q_p.exists() and p_p.exists():
                quota = int(q_p.read_text().strip())
                period = max(1, int(p_p.read_text().strip()))
                if quota > 0:
                    cpus = max(1, min(cpus, math.ceil(quota / period)))
    except (OSError, ValueError):
        pass

    mem_mb = 2048
    try:
        cg = Path("/sys/fs/cgroup/memory.max")
        if cg.exists():
            raw = cg.read_text().strip()
            if raw.isdigit():
                mem_mb = min(mem_mb, max(256, int(raw) // (1024 * 1024)))
    except OSError:
        pass
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text().splitlines():
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    mem_mb = min(mem_mb, max(256, kb // 1024))
                    break
    except (OSError, ValueError):
        pass

    profile_mode = (get_settings().memory_profile or "auto").strip().lower()
    use_low_mem = profile_mode == "low" or (profile_mode != "standard" and mem_mb <= 1024)

    if use_low_mem:
        return {
            "effective_cpus": cpus,
            "worker_threads": min(3, max(2, cpus)),
            "image_convert_concurrency": max(1, min(2, cpus)),
            "image_meta_lru": 512,
            "parsed_json_lru": 32,
            "sqlite_config_mmap_mb": 16,
            "sqlite_config_cache_kb": 8000,
            "sqlite_cache_mmap_mb": 32,
            "sqlite_cache_cache_kb": 16000,
            "rec_candidate_limit": 200,
        }
    return {
        "effective_cpus": cpus,
        "worker_threads": min(6, max(2, cpus + 1)),
        "image_convert_concurrency": max(2, min(3, cpus)),
        "image_meta_lru": 2048,
        "parsed_json_lru": 128,
        "sqlite_config_mmap_mb": 64,
        "sqlite_config_cache_kb": 16000,
        "sqlite_cache_mmap_mb": 128,
        "sqlite_cache_cache_kb": 32000,
        "rec_candidate_limit": 400,
    }
