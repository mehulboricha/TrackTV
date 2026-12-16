"""Drop re-fetchable cache tables from config/tracktv.db (now stored in cache/cache.db).

Revision ID: 0006_split_cache_db
Revises: 0005_phase5_scrobble_ecosystem
Create Date: 2026-12-16 01:00:00
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0006_split_cache_db"
down_revision: Union[str, None] = "0005_phase5_scrobble_ecosystem"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for tbl in (
        "media_fts",
        "image_meta",
        "person_cache",
        "watch_providers_cache",
        "season_cache",
        "media_cache",
        "imdb_ratings",
        "sync_state",
    ):
        op.execute(f"DROP TABLE IF EXISTS {tbl};")


def downgrade() -> None:
    pass
