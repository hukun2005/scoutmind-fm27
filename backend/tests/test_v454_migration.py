"""V4.5.4 货币系统迁移：SQLite 升级 / 回滚 / 再升级，且不破坏既有数据。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

BACKEND_DIR = Path(__file__).resolve().parents[1]
NEW_TABLES = {
    "currency_rate_snapshots",
    "currency_display_preferences",
    "save_currency_profiles",
    "currency_conversions",
    "club_transfer_relationships",
}


def _alembic(database_url: str, *args: str) -> None:
    env = os.environ.copy()
    env["SCOUTMIND_DATABASE_URL"] = database_url
    code = "from alembic.config import main; main([%s])" % ", ".join(repr(arg) for arg in args)
    subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def test_v454_upgrade_downgrade_upgrade(tmp_path) -> None:
    database_url = f"sqlite:///{(tmp_path / 'v454.db').as_posix()}"
    _alembic(database_url, "upgrade", "head")
    engine = create_engine(database_url, future=True)
    tables = set(inspect(engine).get_table_names())
    assert NEW_TABLES <= tables
    assert "transfer_history" in tables
    with engine.begin() as connection:
        connection.execute(
            text(
                "insert into users (id, username, created_at, updated_at) "
                "values (1, 'local', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        )
        connection.execute(
            text(
                "insert into fm_saves (id, user_id, name, is_active, created_at, updated_at) "
                "values (1, 1, 'Keep Me', 1, '2026-01-01 00:00:00', '2026-01-01 00:00:00')"
            )
        )
    engine.dispose()

    # 回滚到 V4.5.4 迁移之前（后续新增迁移也要一并回滚，不能只回滚 -1 步）。
    _alembic(database_url, "downgrade", "d3f1a2b4c5e6")
    engine = create_engine(database_url, future=True)
    remaining = set(inspect(engine).get_table_names())
    assert NEW_TABLES.isdisjoint(remaining)
    with engine.connect() as connection:
        assert connection.execute(text("select name from fm_saves")).scalar_one() == "Keep Me"
    engine.dispose()

    _alembic(database_url, "upgrade", "head")
    engine = create_engine(database_url, future=True)
    assert NEW_TABLES <= set(inspect(engine).get_table_names())
    engine.dispose()
