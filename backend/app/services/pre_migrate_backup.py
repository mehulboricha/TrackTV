"""Automatic pre-migration SQLite safety backup before `alembic upgrade head`."""

from pathlib import Path
import sqlite3

from alembic.config import Config
from alembic.script import ScriptDirectory

from app.config import get_settings
from app.services.backup_service import create_rolling_backup


def run_pre_migrate_backup_if_needed() -> None:
    settings = get_settings()
    db_path = settings.db_path
    if not db_path.exists() or db_path.stat().st_size == 0:
        return

    alembic_ini = Path(__file__).resolve().parents[2] / "alembic.ini"
    if not alembic_ini.exists():
        return

    cfg = Config(str(alembic_ini))
    script = ScriptDirectory.from_config(cfg)
    heads = set(script.get_heads())
    if not heads:
        return

    conn = sqlite3.connect(str(db_path), timeout=10)
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'"
        ).fetchone()
        if not row:
            current_revs: set[str] = set()
        else:
            current_revs = {r[0] for r in conn.execute("SELECT version_num FROM alembic_version").fetchall()}
    finally:
        conn.close()

    if current_revs == heads:
        return

    create_rolling_backup(settings, prefix="pre-migrate")


if __name__ == "__main__":
    run_pre_migrate_backup_if_needed()
