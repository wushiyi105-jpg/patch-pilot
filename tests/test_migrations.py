from __future__ import annotations

from pathlib import Path

from sqlalchemy import inspect

from patch_pilot.adapters.db import Store


def test_migration_round_trip(tmp_path: Path) -> None:
    store = Store(tmp_path / "migration.sqlite3")
    store.init()
    tables = set(inspect(store.engine).get_table_names())
    assert {"cases", "attempts", "settings", "ai_config", "assistant_tasks", "alembic_version"} <= tables
    store.migrate_down()
    remaining = set(inspect(store.engine).get_table_names())
    assert "cases" not in remaining
    store.init()
    assert "assistant_tasks" in set(inspect(store.engine).get_table_names())
