from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize SQLite naive/aware timestamps to UTC aware datetime."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


# ============================================================================
# PERMANENT USER TABLES (Never expire; strictly decoupled from TMDB cache)
# ============================================================================


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    avatar_color: Mapped[str] = mapped_column(String(16), default="#F59E0B", nullable=False)
    pin_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="member", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    spoiler_shield: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    preferred_country: Mapped[str] = mapped_column(String(2), default="IN", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class UserLibrary(Base):
    __tablename__ = "user_library"
    __table_args__ = (
        UniqueConstraint("user_id", "tmdb_id", "media_type", name="uq_user_library_item"),
        Index("ix_user_library_user_status", "user_id", "status"),
        Index("ix_user_library_external_ids", "imdb_id", "tvdb_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)  # movie | tv
    imdb_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tvdb_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    poster_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default="Plan to Watch", nullable=False
    )  # Watching, Up Next, Plan to Watch, On Hold, Dropped, Completed
    rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reaction_tag: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    rewatch_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_rewatch: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class EpisodeLog(Base):
    __tablename__ = "episode_logs"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "tmdb_id",
            "season_number",
            "episode_number",
            "rewatch_number",
            name="uq_episode_log_watch",
        ),
        Index("ix_episode_logs_user_show", "user_id", "tmdb_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    season_number: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_number: Mapped[int] = mapped_column(Integer, nullable=False)
    watched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    rewatch_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reaction_tag: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    favorite_character: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RewatchCycle(Base):
    __tablename__ = "rewatch_cycles"
    __table_args__ = (
        UniqueConstraint("user_id", "tmdb_id", "media_type", "cycle_number", name="uq_rewatch_cycle"),
        Index("ix_rewatch_cycles_user_item", "user_id", "tmdb_id", "media_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)
    cycle_number: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rating: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class CustomList(Base):
    __tablename__ = "custom_lists"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CustomListItem(Base):
    __tablename__ = "custom_list_items"
    __table_args__ = (
        UniqueConstraint("list_id", "tmdb_id", "media_type", name="uq_custom_list_item"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    list_id: Mapped[int] = mapped_column(Integer, ForeignKey("custom_lists.id", ondelete="CASCADE"), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(16), nullable=False)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ImdbRating(Base):
    __tablename__ = "imdb_ratings"

    tconst: Mapped[str] = mapped_column(String(20), primary_key=True)
    average_rating: Mapped[float] = mapped_column(Float, nullable=False)
    num_votes: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# CACHED METADATA TABLES (Max 175-Day TTL; ETag & Stale-While-Revalidate)
# ============================================================================


class MediaCache(Base):
    __tablename__ = "media_cache"
    __table_args__ = (
        Index("ix_media_cache_expires", "expires_at"),
        Index("ix_media_cache_external", "imdb_id", "tvdb_id"),
    )

    tmdb_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_type: Mapped[str] = mapped_column(String(16), primary_key=True)  # movie | tv
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    etag: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    imdb_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    tvdb_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SeasonCache(Base):
    __tablename__ = "season_cache"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tmdb_id", "media_type"],
            ["media_cache.tmdb_id", "media_cache.media_type"],
            ondelete="CASCADE",
        ),
        Index("ix_season_cache_expires", "expires_at"),
    )

    tmdb_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    season_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_type: Mapped[str] = mapped_column(String(16), default="tv", nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    etag: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class WatchProvidersCache(Base):
    __tablename__ = "watch_providers_cache"
    __table_args__ = (Index("ix_watch_providers_expires", "expires_at"),)

    tmdb_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    media_type: Mapped[str] = mapped_column(String(16), primary_key=True)
    country_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PersonCache(Base):
    __tablename__ = "person_cache"

    person_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    etag: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ImageMeta(Base):
    __tablename__ = "image_meta"

    file_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    dominant_hex: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    muted_hex: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
