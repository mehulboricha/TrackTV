"""Initial TrackTV schema: permanent user tables, 175-day caches, and FTS5.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-16 00:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- Permanent User Tables ---
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("avatar_color", sa.String(length=16), nullable=False),
        sa.Column("pin_hash", sa.String(length=255), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("spoiler_shield", sa.Boolean(), nullable=False),
        sa.Column("preferred_country", sa.String(length=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=True)

    op.create_table(
        "user_library",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("imdb_id", sa.String(length=32), nullable=True),
        sa.Column("tvdb_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("poster_path", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("rating", sa.Float(), nullable=True),
        sa.Column("rewatch_count", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "tmdb_id", "media_type", name="uq_user_library_item"),
    )
    op.create_index("ix_user_library_user_status", "user_library", ["user_id", "status"])
    op.create_index("ix_user_library_external_ids", "user_library", ["imdb_id", "tvdb_id"])

    op.create_table(
        "episode_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("season_number", sa.Integer(), nullable=False),
        sa.Column("episode_number", sa.Integer(), nullable=False),
        sa.Column("watched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rewatch_number", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Float(), nullable=True),
        sa.Column("reaction_tag", sa.String(length=32), nullable=True),
        sa.Column("favorite_character", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "tmdb_id",
            "season_number",
            "episode_number",
            "rewatch_number",
            name="uq_episode_log_watch",
        ),
    )
    op.create_index("ix_episode_logs_user_show", "episode_logs", ["user_id", "tmdb_id"])

    op.create_table(
        "custom_lists",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "custom_list_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("list_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["list_id"], ["custom_lists.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("list_id", "tmdb_id", "media_type", name="uq_custom_list_item"),
    )

    op.create_table(
        "imdb_ratings",
        sa.Column("tconst", sa.String(length=20), nullable=False),
        sa.Column("average_rating", sa.Float(), nullable=False),
        sa.Column("num_votes", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tconst"),
    )

    # --- Cached Metadata Tables (Max 175-Day TTL) ---
    op.create_table(
        "media_cache",
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=64), nullable=True),
        sa.Column("imdb_id", sa.String(length=32), nullable=True),
        sa.Column("tvdb_id", sa.Integer(), nullable=True),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tmdb_id", "media_type"),
    )
    op.create_index("ix_media_cache_expires", "media_cache", ["expires_at"])
    op.create_index("ix_media_cache_external", "media_cache", ["imdb_id", "tvdb_id"])

    op.create_table(
        "season_cache",
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("season_number", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tmdb_id", "media_type"],
            ["media_cache.tmdb_id", "media_cache.media_type"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tmdb_id", "season_number"),
    )
    op.create_index("ix_season_cache_expires", "season_cache", ["expires_at"])

    op.create_table(
        "watch_providers_cache",
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("country_code", sa.String(length=2), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tmdb_id", "media_type", "country_code"),
    )
    op.create_index("ix_watch_providers_expires", "watch_providers_cache", ["expires_at"])

    op.create_table(
        "person_cache",
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("etag", sa.String(length=255), nullable=True),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("person_id"),
    )

    op.create_table(
        "image_meta",
        sa.Column("file_key", sa.String(length=255), nullable=False),
        sa.Column("dominant_hex", sa.String(length=16), nullable=True),
        sa.Column("muted_hex", sa.String(length=16), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("cached_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("file_key"),
    )

    # --- Instant Local FTS5 Search Index over Cached Titles ---
    op.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS media_fts USING fts5(
            tmdb_id UNINDEXED,
            media_type UNINDEXED,
            title,
            original_title,
            overview,
            genres,
            year,
            poster_path UNINDEXED,
            vote_average UNINDEXED,
            tokenize='unicode61'
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS media_fts;")
    op.drop_table("image_meta")
    op.drop_table("person_cache")
    op.drop_index("ix_watch_providers_expires", table_name="watch_providers_cache")
    op.drop_table("watch_providers_cache")
    op.drop_index("ix_season_cache_expires", table_name="season_cache")
    op.drop_table("season_cache")
    op.drop_index("ix_media_cache_external", table_name="media_cache")
    op.drop_index("ix_media_cache_expires", table_name="media_cache")
    op.drop_table("media_cache")
    op.drop_table("imdb_ratings")
    op.drop_table("custom_list_items")
    op.drop_table("custom_lists")
    op.drop_index("ix_episode_logs_user_show", table_name="episode_logs")
    op.drop_table("episode_logs")
    op.drop_index("ix_user_library_external_ids", table_name="user_library")
    op.drop_index("ix_user_library_user_status", table_name="user_library")
    op.drop_table("user_library")
    op.drop_index("ix_users_username", table_name="users")
    op.drop_table("users")
