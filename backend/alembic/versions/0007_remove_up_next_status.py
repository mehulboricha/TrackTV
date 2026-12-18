"""Convert any 'Up Next' user_library status rows to 'Watching'.

Revision ID: 0007_remove_up_next_status
Revises: 0006_split_cache_db
Create Date: 2026-12-19 01:50:00
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_remove_up_next_status"
down_revision: Union[str, None] = "0006_split_cache_db"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE user_library SET status = 'Watching' WHERE status = 'Up Next';")


def downgrade() -> None:
    pass
