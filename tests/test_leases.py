from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from patch_pilot.adapters.db import Store
from patch_pilot.domain.rules import now_iso
from tests.test_ai import make_service


def _future(seconds: int = 120) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).replace(microsecond=0).isoformat()


def _queued_task(tmp_path: Path, assistant, store: Store, case: dict) -> dict:
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    assistant.confirm(task["id"])
    return store.get_task(task["id"]) or {}


def test_old_owner_cannot_finish_or_clear_a_new_owner(tmp_path: Path) -> None:
    assistant, store, _, case, _ = make_service(tmp_path, None)
    task = _queued_task(tmp_path, assistant, store, case)
    assert store.claim_task(task["id"], "owner-a", now_iso(), _future())
    assert not store.finish_task(
        task["id"], "owner-b", "succeeded", result={"wrong": True}, error=None, now=now_iso()
    )
    assert store.finish_task(task["id"], "owner-a", "succeeded", result={"ok": True}, error=None, now=now_iso())
    assert store.get_task(task["id"])["result"] == {"ok": True}
    assert store.finish_task(
        task["id"], "owner-a", "succeeded", result={"ok": True}, error=None, now=now_iso()
    )


def test_expired_lease_is_interrupted_not_resumed(tmp_path: Path) -> None:
    assistant, store, _, case, _ = make_service(tmp_path, None)
    task = _queued_task(tmp_path, assistant, store, case)
    assert store.claim_task(task["id"], "old-worker", now_iso(), "2000-01-01T00:00:00+00:00")
    recovered = store.get_task(task["id"])
    assert recovered["status"] == "interrupted"
    assert "not a resume" in recovered["error"]
    assert not store.finish_task(
        task["id"], "old-worker", "failed", result=None, error="late", now=now_iso()
    )


def test_cancelled_running_task_only_accepts_cancelled_terminal(tmp_path: Path) -> None:
    assistant, store, _, case, _ = make_service(tmp_path, None)
    task = _queued_task(tmp_path, assistant, store, case)
    assert store.claim_task(task["id"], "owner-a", now_iso(), _future())
    assert store.cancel_task(task["id"], now_iso())
    assert not store.finish_task(
        task["id"], "owner-a", "succeeded", result={"ok": True}, error=None, now=now_iso()
    )
    assert store.finish_task(task["id"], "owner-a", "cancelled", result=None, error="Cancelled", now=now_iso())


def test_cancelled_terminal_requires_a_live_lease(tmp_path: Path) -> None:
    assistant, store, _, case, _ = make_service(tmp_path, None)
    task = _queued_task(tmp_path, assistant, store, case)
    assert store.claim_task(task["id"], "old-worker", now_iso(), "2000-01-01T00:00:00+00:00")
    assert store.cancel_task(task["id"], now_iso())
    assert not store.finish_task(
        task["id"], "old-worker", "cancelled", result=None, error="Cancelled", now=now_iso()
    )
    assert store.get_task(task["id"])["status"] == "interrupted"
