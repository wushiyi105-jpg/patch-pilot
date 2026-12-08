from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from patch_pilot.adapters.crypto import SecretBox
from patch_pilot.adapters.db import Store
from patch_pilot.adapters.model_api import FakeModelClient, OpenAICompatibleClient
from patch_pilot.adapters.runner import RunResult
from patch_pilot.app.assistant import AssistantService
from patch_pilot.app.cases import CaseService
from patch_pilot.domain.errors import Conflict, ValidationError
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


def test_preview_and_confirm_require_model_configuration(tmp_path: Path) -> None:
    store = Store(tmp_path / "db.sqlite3")
    store.init()
    cases = CaseService(store, tmp_path, GreenRunner())
    case = cases.create_sample("No model")
    assistant = AssistantService(store, cases, SecretBox(tmp_path / "secret.key"), FakeModelClient(), start_workers=False)

    with pytest.raises(ValidationError, match="Model access is not configured"):
        assistant.preview(case["id"], "Goal", ["cart.py"])

    box = SecretBox(tmp_path / "secret.key")
    store.save_ai_config(
        base_url="https://api.example.com/v1",
        model="fake-model",
        key_ciphertext=box.encrypt("sk-test-1234"),
        key_last4="1234",
        version=1,
        now=now_iso(),
    )
    task = assistant.preview(case["id"], "Goal", ["cart.py"])
    store.delete_ai_config()
    with pytest.raises(ValidationError, match="Model access was removed after preview"):
        assistant.confirm(task["id"])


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
    entries = [("cart.py", number, f"{number}: ", "x" * 1000) for number in range(1, 20)]
    observation, sent = assistant._line_observation(entries, 6_000)
    assert len(observation) <= 6_000
    assert "truncated" in observation
    assert 0 < len(sent["cart.py"]) < len(entries)
    assert all(len(value) <= 1000 for value in sent["cart.py"].values())


class ScriptedModel:
    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.calls: list[list[dict]] = []

    def complete(self, base_url, api_key, model, messages):
        self.calls.append(json.loads(json.dumps(messages)))
        return self.responses.pop(0)


class RecordingModelServer:
    """Real HTTP endpoint that records the JSON request bodies it receives."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = responses
        self.bodies: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:  # noqa: A003
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.bodies.append(payload)
                content = outer.responses.pop(0)
                body = json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def _tool_json(name: str, arguments: dict, *, patch: str = "", evidence: list[dict] | None = None) -> str:
    return json.dumps(
        {
            "judgment": {
                "root_cause": "checking",
                "severity": "low",
                "confidence": 0.5,
                "evidence": evidence or [],
            },
            "explanation": "Need one more read.",
            "patch": patch,
            "tool_request": {"name": name, "arguments": arguments},
            "next_action": "Read one more line.",
        }
    )


def test_unknown_tool_name_is_bounded_before_next_request(tmp_path: Path) -> None:
    huge_name = "x" * 7_000
    model = ScriptedModel(
        [
            _tool_json(huge_name, {}),
            json.dumps(
                {
                    "judgment": {
                        "root_cause": "boundary",
                        "severity": "low",
                        "confidence": 0.5,
                        "evidence": [{"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}],
                    },
                    "explanation": "Use the known line.",
                    "patch": PATCH,
                    "tool_request": None,
                }
            ),
        ]
    )
    assistant, _, cases, case, _ = make_service(tmp_path, model)
    task = run_task(assistant, case["id"])
    assert task["status"] == "succeeded"
    observation = model.calls[1][-1]["content"]
    assert "not registered" in observation
    assert huge_name not in observation
    assert len(observation) < 7_000
    assert task["result"]["tool_trace"][0]["sent"] is True


def test_exhausted_tool_budget_stops_before_next_observation(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("patch_pilot.app.assistant.MAX_TASK_TOOL_CHARS", 10)
    model = ScriptedModel([_tool_json("list_files", {}), _tool_json("list_files", {})])
    assistant, _, cases, case, _ = make_service(tmp_path, model)
    task = run_task(assistant, case["id"])
    assert task["status"] == "partial"
    assert len(model.calls) == 2
    assert task["result"]["tool_trace"][-1]["sent"] is False


def test_production_http_body_bounds_unknown_tool_name(tmp_path: Path) -> None:
    huge_name = "x" * 7_000
    huge_extra = "Z" * 7_000
    first = json.loads(_tool_json(huge_name, {"payload": huge_extra}))
    first["unexpected_field"] = huge_extra
    first["judgment"]["unexpected_quote"] = huge_extra
    server = RecordingModelServer(
        [
            json.dumps(first),
            json.dumps(
                {
                    "judgment": {
                        "root_cause": "boundary",
                        "severity": "low",
                        "confidence": 0.5,
                        "evidence": [{"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}],
                    },
                    "explanation": "Use the known line.",
                    "patch": PATCH,
                    "tool_request": None,
                }
            ),
        ]
    )
    try:
        assistant, store, cases, case, box = make_service(
            tmp_path, OpenAICompatibleClient(timeout=5)
        )
        store.save_ai_config(
            base_url=server.base_url,
            model="synthetic",
            key_ciphertext=box.encrypt("sk-test-1234"),
            key_last4="1234",
            version=2,
            now=now_iso(),
        )
        task = run_task(assistant, case["id"])
        assert task["status"] == "succeeded"
        assert len(server.bodies) == 2
        body = server.bodies[1]
        serialized = json.dumps(body, ensure_ascii=False)
        assert huge_name not in serialized
        assert huge_extra not in serialized
        assert "not registered" in body["messages"][-1]["content"]
        assert all(len(str(item.get("content", ""))) <= 12_000 for item in body["messages"])
        assert sum(len(str(item.get("content", ""))) for item in body["messages"]) <= 60_000
        assert len(serialized) < 70_000
        raws = store.list_raw_responses(task["id"])
        assert len(raws) == 2
        assert huge_name in raws[0]["content"]
        assert huge_extra in raws[0]["content"]
    finally:
        server.close()


def test_production_http_body_stops_at_exhausted_budget(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("patch_pilot.app.assistant.MAX_TASK_TOOL_CHARS", 10)
    server = RecordingModelServer([_tool_json("list_files", {}), _tool_json("list_files", {})])
    try:
        assistant, store, cases, case, box = make_service(
            tmp_path, OpenAICompatibleClient(timeout=5)
        )
        store.save_ai_config(
            base_url=server.base_url,
            model="synthetic",
            key_ciphertext=box.encrypt("sk-test-1234"),
            key_last4="1234",
            version=2,
            now=now_iso(),
        )
        task = run_task(assistant, case["id"])
        assert task["status"] == "partial"
        assert len(server.bodies) == 2
        observations = [
            body["messages"][-1]["content"]
            for body in server.bodies
            if body["messages"][-1]["content"].startswith("TOOL_OBSERVATION")
        ]
        assert len(observations) == 1
        assert len(observations[0]) < 200
    finally:
        server.close()


def test_tool_lines_are_committed_only_after_a_real_request(tmp_path: Path) -> None:
    assistant, _, _, _, _ = make_service(tmp_path, FakeModelClient())
    scope = {"sent_lines": {}, "tool_chars_used": 0}
    messages: list[dict] = []
    entries = [("cart.py", 1, "1: ", "line one")]
    appended = assistant._append_tool_observation(messages, {"next_action": "read"}, "", entries, scope)
    assert appended is not None
    observation, sent = appended
    assert scope["sent_lines"] == {}
    assert scope["tool_chars_used"] == 0
    assistant._commit_tool_observation(scope, sent, len(observation))
    assert scope["sent_lines"]["cart.py"][1] == "line one"
    assert scope["tool_chars_used"] == len(observation)


def test_tool_line_is_citable_only_after_the_next_request(tmp_path: Path) -> None:
    assistant, _, cases, case, _ = make_service(tmp_path, FakeModelClient())
    workspace = cases.workspace(case["id"])
    path = workspace / "cart.py"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines.extend(f"# filler {number}" for number in range(1, 1_200))
    lines.append("UNIQUE_BOUNDARY_MARKER = 1")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    unique_line = len(lines)
    model = ScriptedModel(
        [
            _tool_json("read_file", {"path": "cart.py", "start": unique_line - 2, "end": unique_line}),
            json.dumps(
                {
                    "judgment": {
                        "root_cause": "boundary",
                        "severity": "low",
                        "confidence": 0.5,
                        "evidence": [
                            {"path": "cart.py", "line": unique_line, "quote": "UNIQUE_BOUNDARY_MARKER = 1"}
                        ],
                    },
                    "explanation": "The line was actually sent.",
                    "patch": PATCH,
                    "tool_request": None,
                }
            ),
        ]
    )
    assistant2 = AssistantService(
        assistant.store, cases, assistant.secrets, model, start_workers=False
    )
    task = run_task(assistant2, case["id"])
    assert task["status"] == "succeeded"
    assert task["result"]["judgment"]["evidence"][0]["line"] == unique_line


def test_unsent_fourth_tool_result_cannot_support_success(tmp_path: Path) -> None:
    assistant, _, cases, case, _ = make_service(tmp_path, FakeModelClient())
    workspace = cases.workspace(case["id"])
    path = workspace / "cart.py"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines.extend(f"# filler {number}" for number in range(1, 1_200))
    lines.append("UNIQUE_UNSENT_MARKER = 1")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    unique_line = len(lines)
    model = ScriptedModel(
        [
            _tool_json("list_files", {}),
            _tool_json("list_files", {}),
            _tool_json("list_files", {}),
            _tool_json(
                "read_file",
                {"path": "cart.py", "start": unique_line, "end": unique_line},
                patch=PATCH,
                evidence=[{"path": "cart.py", "line": unique_line, "quote": "UNIQUE_UNSENT_MARKER = 1"}],
            ),
        ]
    )
    assistant2 = AssistantService(
        assistant.store, cases, assistant.secrets, model, start_workers=False
    )
    task = run_task(assistant2, case["id"])
    assert task["status"] == "partial"
    assert task["result"]["tool_trace"][-1]["sent"] is False
    assert any("was not provided" in item for item in task["result"]["problems"])
