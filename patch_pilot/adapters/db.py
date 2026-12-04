"""SQLAlchemy Core store for cases, patch attempts, settings, model config, and AI tasks."""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from patch_pilot.paths import MIGRATIONS_DIR

DEFAULT_SETTINGS = {
    "display_name": "Local pilot",
    "role": "Maintainer",
    "export_format": "markdown",
    "last_case_id": "",
    "ai_config_version": "0",
}


class Store:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(
            f"sqlite:///{self.db_path.as_posix()}",
            future=True,
            connect_args={"check_same_thread": False},
        )

    def _alembic_config(self) -> Config:
        config = Config()
        config.set_main_option("script_location", str(MIGRATIONS_DIR))
        config.set_main_option("sqlalchemy.url", "sqlite:///" + self.db_path.as_posix())
        config.attributes["sqlalchemy_url"] = "sqlite:///" + self.db_path.as_posix()
        return config

    @contextmanager
    def _connection(self) -> Iterator[Connection]:
        with self.engine.begin() as connection:
            yield connection

    def init(self) -> None:
        command.upgrade(self._alembic_config(), "head")

    def migrate_down(self) -> None:
        command.downgrade(self._alembic_config(), "base")

    # Cases -----------------------------------------------------------------
    @staticmethod
    def _case(row: Any) -> dict[str, Any] | None:
        return dict(row._mapping) if row is not None else None

    def create_case(self, fields: dict[str, Any]) -> dict[str, Any]:
        columns = [
            "id", "title", "source_kind", "source_ref", "workspace", "status",
            "initial_log", "last_log", "patch_text", "created_at", "updated_at",
        ]
        with self._connection() as connection:
            connection.execute(
                text(f"INSERT INTO cases({','.join(columns)}) VALUES({','.join(':' + c for c in columns)})"),
                {column: fields.get(column) for column in columns},
            )
        return self.get_case(fields["id"]) or {}

    def update_case(self, case_id: str, **values: Any) -> None:
        allowed = {"title", "status", "last_log", "patch_text", "updated_at"}
        fields = {key: value for key, value in values.items() if key in allowed}
        if not fields:
            return
        assignments = ", ".join(f"{key}=:{key}" for key in fields)
        with self._connection() as connection:
            connection.execute(
                text(f"UPDATE cases SET {assignments} WHERE id=:id"),
                {**fields, "id": case_id},
            )

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(text("SELECT * FROM cases WHERE id=:id"), {"id": case_id}).fetchone()
        return self._case(row)

    def list_cases(self, limit: int = 60) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                text("SELECT * FROM cases ORDER BY updated_at DESC LIMIT :limit"), {"limit": limit}
            ).fetchall()
        return [dict(row._mapping) for row in rows]

    def stats(self) -> dict[str, int]:
        with self._connection() as connection:
            total = int(connection.execute(text("SELECT COUNT(*) FROM cases")).scalar_one())
            green = int(connection.execute(text("SELECT COUNT(*) FROM cases WHERE status='verified'")).scalar_one())
            red = int(connection.execute(text("SELECT COUNT(*) FROM cases WHERE status='red'")).scalar_one())
        return {"cases": total, "verified": green, "red": red}

    # Attempts --------------------------------------------------------------
    def add_attempt(self, fields: dict[str, Any]) -> dict[str, Any]:
        columns = ["id", "case_id", "status", "patch_text", "log", "created_at", "applied_at"]
        with self._connection() as connection:
            connection.execute(
                text(f"INSERT INTO attempts({','.join(columns)}) VALUES({','.join(':' + c for c in columns)})"),
                {column: fields.get(column) for column in columns},
            )
        return self.get_attempt(fields["id"]) or {}

    def get_attempt(self, attempt_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(text("SELECT * FROM attempts WHERE id=:id"), {"id": attempt_id}).fetchone()
        return dict(row._mapping) if row else None

    def list_attempts(self, case_id: str, limit: int = 12) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                text("SELECT * FROM attempts WHERE case_id=:case_id ORDER BY created_at DESC LIMIT :limit"),
                {"case_id": case_id, "limit": limit},
            ).fetchall()
        return [dict(row._mapping) for row in rows]

    # Settings --------------------------------------------------------------
    def get_settings(self) -> dict[str, str]:
        with self._connection() as connection:
            rows = connection.execute(text("SELECT key, value FROM settings")).fetchall()
        values = dict(DEFAULT_SETTINGS)
        values.update({str(row._mapping["key"]): str(row._mapping["value"]) for row in rows})
        return values

    def save_settings(self, values: dict[str, str], now: str) -> dict[str, str]:
        allowed = {key: str(values[key])[:500] for key in DEFAULT_SETTINGS if key in values}
        with self._connection() as connection:
            for key, value in allowed.items():
                connection.execute(
                    text(
                        "INSERT INTO settings(key, value, updated_at) VALUES(:key, :value, :now) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at"
                    ),
                    {"key": key, "value": value, "now": now},
                )
        return self.get_settings()

    # Model config ----------------------------------------------------------
    def get_ai_config(self, *, with_secret: bool = False) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(text("SELECT * FROM ai_config WHERE id=1")).fetchone()
        if row is None:
            return None
        data = dict(row._mapping)
        if not with_secret:
            data.pop("key_ciphertext", None)
        return data

    def save_ai_config(
        self,
        *,
        base_url: str,
        model: str,
        key_ciphertext: str,
        key_last4: str,
        version: int,
        now: str,
    ) -> dict[str, Any]:
        with self._connection() as connection:
            connection.execute(
                text(
                    "INSERT INTO ai_config(id, base_url, model, key_ciphertext, key_last4, version, updated_at) "
                    "VALUES(1, :base_url, :model, :key_ciphertext, :key_last4, :version, :now) "
                    "ON CONFLICT(id) DO UPDATE SET base_url=excluded.base_url, model=excluded.model, "
                    "key_ciphertext=excluded.key_ciphertext, key_last4=excluded.key_last4, "
                    "version=excluded.version, updated_at=excluded.updated_at"
                ),
                {
                    "base_url": base_url,
                    "model": model,
                    "key_ciphertext": key_ciphertext,
                    "key_last4": key_last4,
                    "version": version,
                    "now": now,
                },
            )
        return self.get_ai_config() or {}

    def delete_ai_config(self) -> None:
        with self._connection() as connection:
            connection.execute(text("DELETE FROM ai_config WHERE id=1"))

    # AI tasks --------------------------------------------------------------
    @staticmethod
    def _task(row: Any) -> dict[str, Any] | None:
        if row is None:
            return None
        data = dict(row._mapping)
        data["result"] = json.loads(data.pop("result_json")) if data.get("result_json") else None
        data["checkpoint"] = json.loads(data["checkpoint_json"]) if data.get("checkpoint_json") else {}
        data["scope"] = json.loads(data.pop("scope_json"))
        data["cancel_requested"] = bool(data.get("cancel_requested"))
        return data

    def create_task(self, fields: dict[str, Any]) -> dict[str, Any]:
        columns = [
            "id", "case_id", "status", "config_version", "config_fingerprint", "scope_json",
            "result_json", "checkpoint_json", "budget_calls", "calls_used", "attempts",
            "max_attempts", "lease_owner", "lease_expires", "cancel_requested", "error",
            "created_at", "updated_at",
        ]
        with self._connection() as connection:
            connection.execute(
                text(f"INSERT INTO assistant_tasks({','.join(columns)}) "
                     f"VALUES({','.join(':' + c for c in columns)})"),
                {column: fields.get(column) for column in columns},
            )
        return self.get_task(fields["id"]) or {}

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(text("SELECT * FROM assistant_tasks WHERE id=:id"), {"id": task_id}).fetchone()
        return self._task(row)

    def list_tasks(self, case_id: str, limit: int = 6) -> list[dict[str, Any]]:
        with self._connection() as connection:
            rows = connection.execute(
                text("SELECT * FROM assistant_tasks WHERE case_id=:case_id ORDER BY created_at DESC LIMIT :limit"),
                {"case_id": case_id, "limit": limit},
            ).fetchall()
        return [self._task(row) or {} for row in rows]

    def active_task(self, case_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute(
                text(
                    "SELECT * FROM assistant_tasks WHERE case_id=:case_id "
                    "AND status IN ('queued','running','awaiting_confirmation') "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {"case_id": case_id},
            ).fetchone()
        return self._task(row)

    def confirm_task(self, task_id: str, version: int, fingerprint: str, now: str) -> bool:
        with self._connection() as connection:
            result = connection.execute(
                text(
                    "UPDATE assistant_tasks SET status='queued', updated_at=:now "
                    "WHERE id=:id AND status='awaiting_confirmation' "
                    "AND config_version=:version AND config_fingerprint=:fingerprint"
                ),
                {"now": now, "id": task_id, "version": version, "fingerprint": fingerprint},
            )
        return result.rowcount == 1

    def claim_task(self, task_id: str, owner: str, now: str, lease_until: str) -> bool:
        with self._connection() as connection:
            result = connection.execute(
                text(
                    "UPDATE assistant_tasks SET status='running', attempts=attempts+1, "
                    "lease_owner=:owner, lease_expires=:lease_until, updated_at=:now "
                    "WHERE id=:id AND status IN ('queued','interrupted') AND attempts < max_attempts "
                    "AND (lease_expires IS NULL OR lease_expires <= :now)"
                ),
                {"owner": owner, "lease_until": lease_until, "now": now, "id": task_id},
            )
        return result.rowcount == 1

    def reserve_call(self, task_id: str, owner: str, now: str, lease_until: str) -> bool:
        with self._connection() as connection:
            result = connection.execute(
                text(
                    "UPDATE assistant_tasks SET calls_used=calls_used+1, lease_expires=:lease_until, "
                    "updated_at=:now WHERE id=:id AND lease_owner=:owner AND status='running' "
                    "AND cancel_requested=0 AND calls_used < budget_calls "
                    "AND lease_expires IS NOT NULL AND lease_expires > :now"
                ),
                {"lease_until": lease_until, "now": now, "id": task_id, "owner": owner},
            )
        return result.rowcount == 1

    def save_checkpoint(self, task_id: str, owner: str, checkpoint: dict[str, Any], now: str) -> bool:
        with self._connection() as connection:
            result = connection.execute(
                text(
                    "UPDATE assistant_tasks SET checkpoint_json=:checkpoint, updated_at=:now "
                    "WHERE id=:id AND lease_owner=:owner AND status='running' AND cancel_requested=0 "
                    "AND lease_expires IS NOT NULL AND lease_expires > :now"
                ),
                {
                    "checkpoint": json.dumps(checkpoint, ensure_ascii=False),
                    "now": now,
                    "id": task_id,
                    "owner": owner,
                },
            )
        return result.rowcount == 1

    def finish_task(
        self,
        task_id: str,
        status: str,
        *,
        result: dict[str, Any] | None,
        error: str | None,
        now: str,
    ) -> None:
        with self._connection() as connection:
            connection.execute(
                text(
                    "UPDATE assistant_tasks SET status=:status, result_json=:result, error=:error, "
                    "lease_owner=NULL, lease_expires=NULL, updated_at=:now WHERE id=:id"
                ),
                {
                    "status": status,
                    "result": json.dumps(result, ensure_ascii=False) if result is not None else None,
                    "error": error,
                    "now": now,
                    "id": task_id,
                },
            )

    def cancel_task(self, task_id: str, now: str) -> bool:
        with self._connection() as connection:
            result = connection.execute(
                text(
                    "UPDATE assistant_tasks SET cancel_requested=1, updated_at=:now, "
                    "status=CASE WHEN status IN ('awaiting_confirmation','queued') THEN 'cancelled' ELSE status END "
                    "WHERE id=:id AND status IN ('awaiting_confirmation','queued','running')"
                ),
                {"now": now, "id": task_id},
            )
        return result.rowcount == 1

    def is_cancelled(self, task_id: str) -> bool:
        with self._connection() as connection:
            value = connection.execute(
                text("SELECT cancel_requested FROM assistant_tasks WHERE id=:id"), {"id": task_id}
            ).scalar_one_or_none()
        return bool(value)
