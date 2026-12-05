from __future__ import annotations

import json
from pathlib import Path

import pytest

from patch_pilot.adapters.crypto import SecretBox
from patch_pilot.adapters.db import Store
from patch_pilot.adapters.model_api import FakeModelClient
from patch_pilot.adapters.runner import RunResult
from patch_pilot.app.assistant import AssistantService
from patch_pilot.app.cases import CaseService
from patch_pilot.domain.errors import Conflict
from patch_pilot.domain.rules import now_iso

PATCH = """diff --git a/cart.py b/cart.py
--- a/cart.py
+++ b/cart.py
@@ -4,4 +4,4 @@
 def shipping_fee(subtotal_cents: int) -> int:
-    if subtotal_cents > 5000:
+    if subtotal_cents >= 5000:
         return 0
     return 499
"""


class RedRunner:
    def run(self, workspace: str, command: str) -> RunResult:
        return RunResult(status="red", log="1 passed, 1 failed", exit_code=1, duration_ms=1)


class GreenRunner:
    def run(self, workspace: str, command: str) -> RunResult:
        return RunResult(status="passed", log="2 passed", exit_code=0, duration_ms=1)


def make_service(tmp_path: Path, model) -> tuple[AssistantService, Store, CaseService, dict, SecretBox]:
    store = Store(tmp_path / "db.sqlite3")
    store.init()
    cases = CaseService(store, tmp_path, GreenRunner())
    case = cases.create_sample("Sample")
    box = SecretBox(tmp_path / "secret.key")
    store.save_ai_config(
        base_url="https://api.example.com/v1",
        model="fake-model",
        key_ciphertext=box.encrypt("sk-test-1234"),
        key_last4="1234",
        version=1,
        now=now_iso(),
    )
    assistant = AssistantService(store, cases, box, model, start_workers=False)
    return assistant, store, cases, case, box


def run_task(assistant: AssistantService, case_id: str) -> dict:
    task = assistant.preview(case_id, "Make the boundary test pass.", ["cart.py", "test_cart.py"])
    assert task["status"] == "awaiting_confirmation"
    assistant.confirm(task["id"])
    return assistant.run_sync(task["id"])


def test_fake_model_judges_explains_generates_and_plans(tmp_path: Path) -> None:
    model = FakeModelClient()
    assistant, store, cases, case, _ = make_service(tmp_path, model)
    task = run_task(assistant, case["id"])
    assert task["status"] == "succeeded"
    result = task["result"]
    assert result["judgment"]["root_cause"]
    assert result["judgment"]["evidence"][0]["path"] == "cart.py"
    assert result["explanation"]
    assert "subtotal_cents >= 5000" in result["patch"]
    assert result["patch_check"]["ok"] is True
    assert result["tool_trace"][0]["request"]["name"] == "read_file"
    assert len(result["tool_trace"]) == 2
    assert task["calls_used"] == 2
    assert len(model.calls) == 2


def test_generated_patch_still_needs_explicit_apply(tmp_path: Path) -> None:
    assistant, store, cases, case, _ = make_service(tmp_path, FakeModelClient())
    task = run_task(assistant, case["id"])
    assert "subtotal_cents > 5000" in (cases.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")
    attempt = cases.apply_patch(
        case["id"],
        task["result"]["patch"],
        expected_revision=task["result"]["base_revision"],
    )
    assert attempt["status"] == "verified"
    assert "subtotal_cents >= 5000" in (cases.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")


def test_cancel_before_worker_sends_nothing(tmp_path: Path) -> None:
    model = FakeModelClient()
    assistant, store, cases, case, _ = make_service(tmp_path, model)
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    assistant.confirm(task["id"])
    assistant.cancel(task["id"])
    final = assistant.run_sync(task["id"])
    assert final["status"] == "cancelled"
    assert model.calls == []


def test_config_change_stops_next_call(tmp_path: Path) -> None:
    class ConfigChangingModel(FakeModelClient):
        def complete(self, base_url, api_key, model, messages):
            result = super().complete(base_url, api_key, model, messages)
            if not self.calls or len(self.calls) == 1:
                store.save_ai_config(
                    base_url="https://api.example.com/v1",
                    model="fake-model",
                    key_ciphertext=box.encrypt("sk-test-5678"),
                    key_last4="5678",
                    version=2,
                    now=now_iso(),
                )
            return result

    model = ConfigChangingModel()
    assistant, store, cases, case, box = make_service(tmp_path, model)
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    assistant.confirm(task["id"])
    final = assistant.run_sync(task["id"])
    assert final["status"] == "failed"
    assert "Configuration changed" in final["error"]


def test_bad_evidence_becomes_partial(tmp_path: Path) -> None:
    class BadEvidence:
        def complete(self, base_url, api_key, model, messages):
            return json.dumps(
                {
                    "judgment": {
                        "root_cause": "A claim",
                        "severity": "medium",
                        "confidence": 2,
                        "evidence": [{"path": "cart.py", "line": 5, "quote": "not on the line"}],
                    },
                    "explanation": "A plausible but unsupported explanation.",
                    "patch": PATCH,
                    "tool_request": None,
                }
            )

    assistant, store, cases, case, _ = make_service(tmp_path, BadEvidence())
    task = run_task(assistant, case["id"])
    assert task["status"] == "partial"
    assert task["result"]["needs_review"] is True
    assert task["result"]["judgment"]["confidence"] == 1.0
    assert any("Quote was not present in the provided excerpt" in item for item in task["result"]["problems"])


def test_budget_stops_a_tool_loop(tmp_path: Path) -> None:
    class LoopModel:
        def complete(self, base_url, api_key, model, messages):
            return json.dumps(
                {
                    "judgment": {"root_cause": "still checking", "severity": "low", "confidence": 0.1, "evidence": []},
                    "explanation": "Need another look.",
                    "patch": "",
                    "tool_request": {"name": "list_files", "arguments": {}},
                }
            )

    assistant, store, cases, case, _ = make_service(tmp_path, LoopModel())
    task = run_task(assistant, case["id"])
    assert task["status"] == "partial"
    assert task["calls_used"] == 4
    assert len(task["result"]["tool_trace"]) == 4


def test_tool_outside_confirmed_scope_is_rejected(tmp_path: Path) -> None:
    class MissingModel(FakeModelClient):
        pass

    model = MissingModel()
    assistant, store, cases, case, _ = make_service(tmp_path, model)
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    assistant.confirm(task["id"])
    # Replace the first request with a missing path by using a tiny wrapper.
    class MissingPathModel:
        def complete(self, base_url, api_key, model, messages):
            joined = "\n".join(str(m.get("content", "")) for m in messages)
            if "TOOL_OBSERVATION" not in joined:
                return json.dumps(
                    {
                        "judgment": {"root_cause": "check", "severity": "low", "confidence": 0.2, "evidence": []},
                        "explanation": "Need a file.",
                        "patch": "",
                        "tool_request": {"name": "read_file", "arguments": {"path": "missing.py"}},
                    }
                )
            return json.dumps(
                {
                    "judgment": {"root_cause": "missing file", "severity": "low", "confidence": 0.2, "evidence": []},
                    "explanation": "The selected file is absent.",
                    "patch": "",
                    "tool_request": None,
                    "needs_review": True,
                }
            )

    assistant2 = AssistantService(store, cases, SecretBox(tmp_path / "secret.key"), MissingPathModel(), start_workers=False)
    task2 = assistant2.preview(case["id"], "Goal", ["cart.py"])
    assistant2.confirm(task2["id"])
    final = assistant2.run_sync(task2["id"])
    assert final["status"] == "partial"
    assert "TOOL_ERROR: path is outside the confirmed scope" in final["result"]["tool_trace"][0]["observation"]


def test_invalid_json_fails_without_patch(tmp_path: Path) -> None:
    class BadJson:
        def complete(self, base_url, api_key, model, messages):
            return "not json"

    assistant, store, cases, case, _ = make_service(tmp_path, BadJson())
    task = run_task(assistant, case["id"])
    assert task["status"] == "failed"
    assert "repair schema" in task["error"]
    assert task["result"] is None


def test_list_files_only_returns_confirmed_scope(tmp_path: Path) -> None:
    class ListModel:
        def complete(self, base_url, api_key, model, messages):
            joined = "\n".join(str(item.get("content", "")) for item in messages)
            if "TOOL_OBSERVATION" not in joined:
                return json.dumps(
                    {
                        "judgment": {
                            "root_cause": "check",
                            "severity": "low",
                            "confidence": 0.5,
                            "evidence": [{"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}],
                        },
                        "explanation": "Need the confirmed file list.",
                        "patch": "",
                        "tool_request": {"name": "list_files", "arguments": {}},
                    }
                )
            return json.dumps(
                {
                    "judgment": {
                        "root_cause": "boundary",
                        "severity": "low",
                        "confidence": 0.5,
                        "evidence": [{"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}],
                    },
                    "explanation": "Use the confirmed file only.",
                    "patch": PATCH,
                    "tool_request": None,
                }
            )

    assistant, store, cases, case, _ = make_service(tmp_path, ListModel())
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    assistant.confirm(task["id"])
    task = assistant.run_sync(task["id"])
    assert json.loads(task["result"]["tool_trace"][0]["observation"]) == ["cart.py"]


def test_confirm_rejects_workspace_changed_after_preview(tmp_path: Path) -> None:
    assistant, store, cases, case, _ = make_service(tmp_path, FakeModelClient())
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    (cases.workspace(case["id"]) / "cart.py").write_text("changed = True\n", encoding="utf-8")
    with pytest.raises(Conflict, match="changed after preview"):
        assistant.confirm(task["id"])


def test_tool_observation_caps_text_and_tracks_only_sent_lines(tmp_path: Path) -> None:
    assistant, _, _, _, _ = make_service(tmp_path, FakeModelClient())
    scope = {"sent_lines": {}}
    entries = [("cart.py", number, f"{number}: ", "x" * 1000) for number in range(1, 20)]
    observation = assistant._line_observation(entries, 6_000, scope)
    assert len(observation) <= 6_000
    assert "truncated" in observation
    sent = scope["sent_lines"]["cart.py"]
    assert 0 < len(sent) < len(entries)
    assert all(len(value) <= 1000 for value in sent.values())
