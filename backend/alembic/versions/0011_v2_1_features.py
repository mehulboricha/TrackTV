"""TrackTV v2.1 features: smart list rules and household nudges.

Revision ID: 0011_v2_1_features
Revises: 0010_v2_core_hardening
Create Date: 2026-12-29 18:30:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0011_v2_1_features"
down_revision: Union[str, None] = "0010_v2_core_hardening"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("custom_lists", sa.Column("rule_json", sa.Text(), nullable=True))
    op.create_table(
        "household_nudges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sender_id", sa.Integer(), nullable=False),
        sa.Column("recipient_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("poster_path", sa.String(length=255), nullable=True),
        sa.Column("is_mystery", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("seen", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["sender_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["recipient_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_household_nudges_recipient", "household_nudges", ["recipient_id", "seen"])


def downgrade() -> None:
    op.drop_index("ix_household_nudges_recipient", table_name="household_nudges")
    op.drop_table("household_nudges")
    op.drop_column("custom_lists", "rule_json")
