"""TrackTV v2.0 core hardening schema: token_version, include_specials, shared lists, nullable watched_at, indexes.

Revision ID: 0010_v2_core_hardening
Revises: 0009_hidden_titles
Create Date: 2026-12-26 03:15:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0010_v2_core_hardening"
down_revision: Union[str, None] = "0009_hidden_titles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default="1", nullable=False))
    op.add_column("user_library", sa.Column("include_specials", sa.Boolean(), server_default="0", nullable=False))
    op.add_column("custom_lists", sa.Column("is_shared", sa.Boolean(), server_default="0", nullable=False))

    with op.batch_alter_table("episode_logs") as batch_op:
        batch_op.alter_column("watched_at", existing_type=sa.DateTime(timezone=True), nullable=True)

    op.create_index("ix_episode_logs_user_show_rw", "episode_logs", ["user_id", "tmdb_id", "rewatch_number"])
    op.create_index("ix_episode_logs_watched_at", "episode_logs", ["user_id", "watched_at"])
    op.create_index("ix_custom_lists_user", "custom_lists", ["user_id"])
    op.create_index("ix_custom_list_items_list", "custom_list_items", ["list_id"])
    op.create_index("ix_notification_channels_user", "notification_channels", ["user_id"])
    op.create_index("ix_media_server_tokens_user", "media_server_tokens", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_media_server_tokens_user", table_name="media_server_tokens")
    op.drop_index("ix_notification_channels_user", table_name="notification_channels")
    op.drop_index("ix_custom_list_items_list", table_name="custom_list_items")
    op.drop_index("ix_custom_lists_user", table_name="custom_lists")
    op.drop_index("ix_episode_logs_watched_at", table_name="episode_logs")
    op.drop_index("ix_episode_logs_user_show_rw", table_name="episode_logs")

    with op.batch_alter_table("episode_logs") as batch_op:
        batch_op.alter_column("watched_at", existing_type=sa.DateTime(timezone=True), nullable=False)

    op.drop_column("custom_lists", "is_shared")
    op.drop_column("user_library", "include_specials")
    op.drop_column("users", "token_version")
