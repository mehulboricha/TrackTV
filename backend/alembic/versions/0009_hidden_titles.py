"""Add hidden_titles table so users can permanently dismiss recommendations.

Revision ID: 0009_hidden_titles
Revises: 0008_app_settings
Create Date: 2026-12-20 12:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_hidden_titles"
down_revision: Union[str, None] = "0008_app_settings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "hidden_titles",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("poster_path", sa.String(length=255), nullable=True),
        sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "tmdb_id", "media_type", name="uq_hidden_title"),
    )
    op.create_index("ix_hidden_titles_user", "hidden_titles", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_hidden_titles_user", table_name="hidden_titles")
    op.drop_table("hidden_titles")
