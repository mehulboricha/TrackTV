"""Phase 5: media_server_tokens, media_server_inventory, scrobble_events.

Revision ID: 0005_phase5_scrobble_ecosystem
Revises: 0004_phase3_importers_calendar_stats
Create Date: 2026-12-16 00:40:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_phase5_scrobble_ecosystem"
down_revision: Union[str, None] = "0004_phase3_importers_calendar_stats"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "media_server_tokens",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("server_type", sa.String(length=24), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("webhook_token", sa.String(length=128), nullable=False),
        sa.Column("last_scrobble_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_media_server_tokens_webhook_token", "media_server_tokens", ["webhook_token"], unique=True)

    op.create_table(
        "media_server_inventory",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("server_type", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "tmdb_id", "media_type", "server_type", name="uq_media_server_inventory"),
    )
    op.create_index("ix_media_server_inv_lookup", "media_server_inventory", ["user_id", "tmdb_id", "media_type"])

    op.create_table(
        "scrobble_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("server_type", sa.String(length=24), nullable=False),
        sa.Column("event_name", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=True),
        sa.Column("media_type", sa.String(length=16), nullable=True),
        sa.Column("season_number", sa.Integer(), nullable=True),
        sa.Column("episode_number", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scrobble_events_user_time", "scrobble_events", ["user_id", "received_at"])


def downgrade() -> None:
    op.drop_index("ix_scrobble_events_user_time", table_name="scrobble_events")
    op.drop_table("scrobble_events")
    op.drop_index("ix_media_server_inv_lookup", table_name="media_server_inventory")
    op.drop_table("media_server_inventory")
    op.drop_index("ix_media_server_tokens_webhook_token", table_name="media_server_tokens")
    op.drop_table("media_server_tokens")
