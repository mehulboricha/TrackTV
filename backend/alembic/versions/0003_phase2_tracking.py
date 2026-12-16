"""Phase 2 tracking: rewatch_cycles table and library reaction/rewatch fields.

Revision ID: 0003_phase2_tracking
Revises: 0002_multi_user_admin
Create Date: 2026-12-16 00:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase2_tracking"
down_revision: Union[str, None] = "0002_multi_user_admin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("user_library") as batch_op:
        batch_op.add_column(sa.Column("reaction_tag", sa.String(length=32), nullable=True))
        batch_op.add_column(
            sa.Column("current_rewatch", sa.Integer(), nullable=False, server_default="0")
        )

    op.create_table(
        "rewatch_cycles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=16), nullable=False),
        sa.Column("cycle_number", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rating", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "tmdb_id", "media_type", "cycle_number", name="uq_rewatch_cycle"),
    )
    op.create_index("ix_rewatch_cycles_user_item", "rewatch_cycles", ["user_id", "tmdb_id", "media_type"])


def downgrade() -> None:
    op.drop_index("ix_rewatch_cycles_user_item", table_name="rewatch_cycles")
    op.drop_table("rewatch_cycles")
    with op.batch_alter_table("user_library") as batch_op:
        batch_op.drop_column("current_rewatch")
        batch_op.drop_column("reaction_tag")
