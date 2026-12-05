"""One bounded repair task: judge, explain, generate a diff, and choose read-only tools."""

from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from patch_pilot.adapters.crypto import SecretBox
from patch_pilot.adapters.db import Store
from patch_pilot.app.cases import CaseService
from patch_pilot.domain.errors import (
    ConfigurationChanged,
    Conflict,
    ModelFailure,
    NotFound,
    ValidationError,
)
from patch_pilot.domain.rules import (
    MAX_FILE_BYTES,
    MAX_READ_BYTES,
    check_evidence,
    config_fingerprint,
    host_of,
    normalize_rel,
    now_iso,
    patch_sha256,
    read_text_file,
    resolve_under,
    truncate,
    validate_patch,
)
from patch_pilot.ports import ModelPort

SYSTEM_PROMPT = """You repair one small Python repository.
Return only one JSON object with this shape:
{
  "judgment": {
    "root_cause": "short technical cause",
    "severity": "low|medium|high",
    "confidence": 0.0,
    "evidence": [{"path": "relative.py", "line": 1, "quote": "exact text on that line"}]
  },
  "explanation": "plain-language reason and uncertainty",
  "patch": "unified git diff, or empty string if not ready",
  "tool_request": {"name": "read_file|search_text|list_files", "arguments": {}} or null,
  "next_action": "one sentence",
  "needs_review": false
}
Rules:
- Use only files inside the confirmed scope. Never invent an evidence quote.
- Quote only text that was actually provided in this conversation.
- A tool request is optional. Use one only when it will change your next decision.
- The patch must begin with diff --git, be minimal, and not touch tests unless the failure is in a test.
- Do not run commands, install packages, claim the patch was applied, or invent test results.
- If evidence is insufficient, return an empty patch and needs_review true.
"""

MAX_TOOL_OBSERVATION_CHARS = 6_000
MAX_TASK_TOOL_CHARS = 12_000
MAX_SEARCH_MATCHES = 40
MAX_REPLAY_ASSISTANT_CHARS = 12_000
MAX_HISTORY_CHARS = 60_000
MAX_REPLAY_FIELD_CHARS = 2_000
MAX_REPLAY_PATCH_CHARS = 8_000
MAX_REPLAY_EVIDENCE = 8

TOOL_SCHEMA = {
    "read_file": {"path": "relative path", "start": "optional 1-based line", "end": "optional line"},
    "search_text": {"query": "text to find", "path": "optional relative path"},
    "list_files": {},
}


def _future(seconds: int = 120) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).replace(microsecond=0).isoformat()


class AssistantService:
    def __init__(
        self,
        store: Store,
        cases: CaseService,
        secrets: SecretBox,
        model: ModelPort,
        *,
        start_workers: bool = True,
    ) -> None:
        self.store = store
        self.cases = cases
        self.secrets = secrets
        self.model = model
        self.start_workers = start_workers

    # Preview ---------------------------------------------------------------
    def preview(
        self, case_id: str, goal: str, files: list[str], *, continued_from: str = ""
    ) -> dict[str, Any]:
        case = self.store.get_case(case_id)
        if not case:
            raise NotFound("Case not found")
        config = self.store.get_ai_config(with_secret=True)
        if not config:
            raise ValidationError("Model access is not configured")
        selected = list(dict.fromkeys(normalize_rel(value) for value in files if value.strip()))[:4]
        if not selected:
            available = self.cases_text_files(case_id)
            selected = ([value for value in available if value.endswith(".py")] or available)[:4]
        if not selected:
            raise ValidationError("Select at least one text file")
        excerpts: dict[str, str] = {}
        hashes: dict[str, str] = {}
        total = 0
        for relative in selected:
            original = read_text_file(self.cases.workspace(case_id), relative, limit=MAX_READ_BYTES)
            text = original
            if total + len(text) > 12_000:
                text = text[: max(0, 12_000 - total)]
            excerpts[relative] = text
            hashes[relative] = __import__("hashlib").sha256(original.encode("utf-8")).hexdigest()
            total += len(text)
            if total >= 12_000:
                break
        if not excerpts:
            raise ValidationError("The selected files produced no sendable excerpt")
        fingerprint = config_fingerprint(
            config["base_url"], config["model"], config["key_last4"], int(config["version"])
        )
        revision = self.cases.workspace_revision(case_id)
        scope = {
            "case_id": case_id,
            "goal": goal.strip()[:500] or "Make the red test green with the smallest safe change.",
            "files": list(excerpts),
            "file_hashes": hashes,
            "excerpts": excerpts,
            "sent_lines": {
                relative: {str(number): line for number, line in enumerate(text.splitlines(), 1)}
                for relative, text in excerpts.items()
            },
            "tool_chars_used": 0,
            "workspace_revision": revision,
            "log": truncate(case["last_log"], 8_000),
            "destination": {
                "host": host_of(config["base_url"]),
                "model": config["model"],
                "protocol": "OpenAI-compatible chat/completions",
            },
            "sent_fields": ["case id", "test failure log", "selected file excerpts", "repair goal"],
        }
        if continued_from:
            scope["continued_from"] = continued_from[:80]
        now = now_iso()
        task = self.store.create_task(
            {
                "id": f"task_{uuid.uuid4().hex[:12]}",
                "case_id": case_id,
                "status": "awaiting_confirmation",
                "config_version": int(config["version"]),
                "config_fingerprint": fingerprint,
                "scope_json": json.dumps(scope, ensure_ascii=False),
                "result_json": None,
                "checkpoint_json": "{}",
                "budget_calls": 4,
                "calls_used": 0,
                "attempts": 0,
                "max_attempts": 2,
                "lease_owner": None,
                "lease_expires": None,
                "cancel_requested": 0,
                "error": None,
                "continued_from": continued_from[:80] or None,
                "created_at": now,
                "updated_at": now,
            }
        )
        return task

    def cases_text_files(self, case_id: str) -> list[str]:
        from patch_pilot.domain.rules import list_text_files

        return list_text_files(self.cases.workspace(case_id))

    def confirm(self, task_id: str) -> dict[str, Any]:
        task = self.store.get_task(task_id)
        if not task:
            raise NotFound("Task not found")
        config = self.store.get_ai_config(with_secret=True)
        if not config:
            raise ValidationError("Model access was removed after preview")
        fingerprint = config_fingerprint(
            config["base_url"], config["model"], config["key_last4"], int(config["version"])
        )
        self._check_workspace(task["case_id"], task["scope"])
        if not self.store.confirm_task(task_id, int(config["version"]), fingerprint, now_iso()):
            raise Conflict("Task is not awaiting confirmation, or the model configuration changed")
        if self.start_workers:
            threading.Thread(target=self.run_task, args=(task_id,), daemon=True).start()
        return self.store.get_task(task_id) or {}

    def cancel(self, task_id: str) -> None:
        if not self.store.get_task(task_id):
            raise NotFound("Task not found")
        self.store.cancel_task(task_id, now_iso())

    # Worker ---------------------------------------------------------------
    def run_task(self, task_id: str) -> None:
        owner = f"worker_{uuid.uuid4().hex[:8]}"
        now = now_iso()
        lease_until = _future()
        if not self.store.claim_task(task_id, owner, now, lease_until):
            return
        task = self.store.get_task(task_id)
        if not task:
            return
        try:
            scope = task["scope"]
            case = self.store.get_case(task["case_id"])
            if not case:
                raise NotFound("Case not found")
            self._check_workspace(task["case_id"], scope)
            trace: list[dict[str, Any]] = []
            messages = self._initial_messages(scope)
            final: dict[str, Any] | None = None
            unread_tool = False
            pending_sent: dict[str, dict[int, str]] | None = None
            pending_chars = 0
            for step in range(4):
                if self.store.is_cancelled(task_id):
                    self.store.finish_task(
                        task_id, owner, "cancelled", result=None, error="Cancelled by the user", now=now_iso()
                    )
                    return
                self._check_workspace(task["case_id"], scope)
                config = self._current_config(task)
                if not self.store.reserve_call(task_id, owner, now_iso(), _future()):
                    break
                raw = self.model.complete(config["base_url"], self._key(config), config["model"], messages)
                self.store.add_raw_response(task_id, step + 1, raw, now_iso())
                if pending_sent is not None:
                    self._commit_tool_observation(scope, pending_sent, pending_chars)
                    if trace:
                        trace[-1]["sent"] = True
                    pending_sent = None
                    pending_chars = 0
                if self.store.is_cancelled(task_id):
                    self.store.finish_task(
                        task_id, owner, "cancelled", result=None, error="Cancelled by the user", now=now_iso()
                    )
                    return
                data = self._parse(raw)
                request = data.get("tool_request")
                if request:
                    if step + 1 >= 4:
                        # There is no fifth model call: do not pretend the result was read.
                        trace.append(
                            {
                                "step": step + 1,
                                "request": request,
                                "observation": "",
                                "sent": False,
                                "next_action": str(data.get("next_action", ""))[:300],
                            }
                        )
                        final = data
                        unread_tool = True
                        break
                    text, entries = self._execute_tool(task["case_id"], request, scope)
                    appended = self._append_tool_observation(messages, data, text, entries, scope)
                    if appended is None:
                        # The task-wide data budget cannot fit another observation. Keep it
                        # in the trace, but never mark unsent text as model-visible.
                        trace.append(
                            {
                                "step": step + 1,
                                "request": request,
                                "observation": truncate(text, 2_000),
                                "sent": False,
                                "next_action": str(data.get("next_action", ""))[:300],
                            }
                        )
                        final = data
                        unread_tool = True
                        break
                    observation, pending_sent = appended
                    pending_chars = len(observation)
                    trace.append(
                        {
                            "step": step + 1,
                            "request": request,
                            "observation": truncate(observation, 2_000),
                            "sent": False,
                            "next_action": str(data.get("next_action", ""))[:300],
                        }
                    )
                    if not self.store.save_checkpoint(
                        task_id,
                        owner,
                        {"trace": trace, "last_action": data.get("next_action", "")},
                        now_iso(),
                    ):
                        return
                    final = data
                    continue
                trace.append(
                    {
                        "step": step + 1,
                        "request": None,
                        "observation": "",
                        "sent": False,
                        "next_action": str(data.get("next_action", ""))[:300],
                    }
                )
                final = data
                break
            if final is None:
                self.store.finish_task(
                    task_id,
                    owner,
                    "partial",
                    result={"tool_trace": trace, "needs_review": True},
                    error="The task ended without a usable response",
                    now=now_iso(),
                )
                return
            self._check_workspace(task["case_id"], scope)
            result, status = self._finalize(
                task["case_id"], final, trace, scope, force_partial=unread_tool
            )
            if self.store.is_cancelled(task_id):
                status = "cancelled"
            self.store.finish_task(task_id, owner, status, result=result, error=result.get("error"), now=now_iso())
        except ConfigurationChanged as exc:
            self.store.finish_task(task_id, owner, "failed", result=None, error=str(exc), now=now_iso())
        except ModelFailure as exc:
            self.store.finish_task(task_id, owner, "failed", result=None, error=str(exc), now=now_iso())
        except (ValidationError, Conflict, NotFound) as exc:
            self.store.finish_task(task_id, owner, "failed", result=None, error=str(exc), now=now_iso())
        except Exception as exc:  # defensive: a local task must never leave a running row behind
            self.store.finish_task(
                task_id, owner, "failed", result=None, error=f"Task failed: {exc}", now=now_iso()
            )

    def run_sync(self, task_id: str) -> dict[str, Any]:
        self.run_task(task_id)
        return self.store.get_task(task_id) or {}

    # Internal -------------------------------------------------------------
    def _current_config(self, task: dict[str, Any]) -> dict[str, Any]:
        config = self.store.get_ai_config(with_secret=True)
        if not config:
            raise ConfigurationChanged("The model configuration was removed during the task")
        fingerprint = config_fingerprint(
            config["base_url"], config["model"], config["key_last4"], int(config["version"])
        )
        if int(config["version"]) != int(task["config_version"]) or fingerprint != task["config_fingerprint"]:
            raise ConfigurationChanged("Configuration changed during the task; no further calls were made")
        return config

    def _key(self, config: dict[str, Any]) -> str:
        return self.secrets.decrypt(str(config["key_ciphertext"]))

    def _check_workspace(self, case_id: str, scope: dict[str, Any]) -> None:
        import hashlib

        for relative, expected in scope.get("file_hashes", {}).items():
            text = read_text_file(self.cases.workspace(case_id), relative, limit=MAX_READ_BYTES)
            actual = hashlib.sha256(text.encode("utf-8")).hexdigest()
            if actual != expected:
                raise Conflict("A selected file changed after preview; start a new preview")
        expected_revision = scope.get("workspace_revision")
        if expected_revision and self.cases.workspace_revision(case_id) != expected_revision:
            raise Conflict("The workspace changed after preview; start a new preview")

    def _initial_messages(self, scope: dict[str, Any]) -> list[dict]:
        blocks = [
            f"Case: {scope['case_id']}",
            f"Goal: {scope['goal']}",
            f"Failure log:\n{scope['log']}",
            "Confirmed files (only these are in scope): " + ", ".join(scope.get("files", [])),
            "Selected excerpts:",
        ]
        for relative, text in scope.get("excerpts", {}).items():
            blocks.append(f"--- {relative} ---\n{text}")
        return [
            {"role": "system", "content": SYSTEM_PROMPT + "\nTools: " + json.dumps(TOOL_SCHEMA)},
            {"role": "user", "content": "\n\n".join(blocks)},
        ]

    @staticmethod
    def _parse(raw: str) -> dict[str, Any]:
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ModelFailure("Model output did not match the repair schema", category="json") from exc
        if not isinstance(data, dict):
            raise ModelFailure("Model output must be one JSON object", category="json")
        return data

    @staticmethod
    def _clip_tool_text(text: str, limit: int) -> str:
        """Cap one tool observation, including a visible truncation marker."""
        if limit <= 0:
            return ""
        if len(text) <= limit:
            return text
        marker = f"\n… tool output truncated at {limit} characters"
        if limit <= len(marker):
            return marker[:limit]
        return text[: limit - len(marker)] + marker

    def _line_observation(
        self,
        entries: list[tuple[str, int, str, str]],
        limit: int,
    ) -> tuple[str, dict[str, dict[int, str]]]:
        """Render complete or explicitly clipped lines and report only those lines."""
        marker = f"\n… tool output truncated at {limit} characters"
        body_limit = max(0, limit - len(marker))
        chunks: list[str] = []
        sent: dict[str, dict[int, str]] = {}
        used = 0
        truncated = False
        for path, number, prefix, line_text in entries:
            separator = 1 if chunks else 0
            available = body_limit - used - separator
            if available <= 0:
                truncated = True
                break
            rendered = prefix + line_text
            if len(rendered) > available:
                fragment = rendered[:available]
                sent_text = line_text[: max(0, available - len(prefix))]
                if sent_text:
                    sent.setdefault(path, {})[number] = sent_text
                chunks.append(fragment)
                truncated = True
                break
            chunks.append(rendered)
            used += separator + len(rendered)
            sent.setdefault(path, {})[number] = line_text
        if not chunks:
            return "", {}
        observation = "\n".join(chunks)
        if truncated:
            observation += marker
        return observation, sent

    def _append_tool_observation(
        self,
        messages: list[dict],
        data: dict[str, Any],
        text: str,
        entries: list[tuple[str, int, str, str]],
        scope: dict[str, Any],
    ) -> tuple[str, dict[str, dict[int, str]]] | None:
        """Queue a bounded observation; commit its lines only after the next model call."""
        remaining = MAX_TASK_TOOL_CHARS - int(scope.get("tool_chars_used", 0))
        if remaining <= 0:
            return None
        limit = min(MAX_TOOL_OBSERVATION_CHARS, remaining)
        if entries:
            observation, sent = self._line_observation(entries, limit)
        else:
            observation = self._clip_tool_text(text, limit)
            sent = {}
        if not observation:
            return None
        observation_message = "TOOL_OBSERVATION\n" + observation + "\nContinue with the JSON contract."
        history_chars = sum(len(str(item.get("content", ""))) for item in messages)
        available = MAX_HISTORY_CHARS - history_chars - len(observation_message) - 32
        if available < 256:
            return None
        replay = self._bounded_replay_content(data, min(MAX_REPLAY_ASSISTANT_CHARS, available))
        messages.append({"role": "assistant", "content": replay})
        messages.append(
            {
                "role": "user",
                "content": observation_message,
            }
        )
        return observation, sent

    @staticmethod
    def _replay_value(value: Any, limit: int) -> str:
        return str(value)[:limit] if value is not None else ""

    @classmethod
    def _bounded_replay_content(cls, data: dict[str, Any], limit: int) -> str:
        """Rebuild assistant history from known fields only, then apply a hard cap.

        The raw response is retained separately for local audit. It is never placed
        back into the outbound conversation, where unknown or oversized fields would
        bypass the tool-output budget.
        """
        judgment = data.get("judgment") if isinstance(data.get("judgment"), dict) else {}
        raw_evidence = judgment.get("evidence") if isinstance(judgment.get("evidence"), list) else []
        evidence: list[dict[str, Any]] = []
        for item in raw_evidence[:MAX_REPLAY_EVIDENCE]:
            if not isinstance(item, dict):
                continue
            try:
                line = max(1, int(item.get("line", 1)))
            except (TypeError, ValueError):
                line = 1
            evidence.append(
                {
                    "path": cls._replay_value(item.get("path"), 200),
                    "line": line,
                    "quote": cls._replay_value(item.get("quote"), 300),
                }
            )
        try:
            confidence = min(1.0, max(0.0, float(judgment.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
        severity = judgment.get("severity")
        if severity not in {"low", "medium", "high"}:
            severity = "low"

        request = data.get("tool_request")
        safe_request = None
        if isinstance(request, dict):
            name = cls._replay_value(request.get("name"), 80)
            arguments = request.get("arguments") if isinstance(request.get("arguments"), dict) else {}
            safe_arguments: dict[str, Any] = {}
            if name == "read_file":
                safe_arguments["path"] = cls._replay_value(arguments.get("path"), 200)
                for key in ("start", "end"):
                    if key in arguments:
                        try:
                            safe_arguments[key] = int(arguments[key])
                        except (TypeError, ValueError):
                            pass
            elif name == "search_text":
                safe_arguments["query"] = cls._replay_value(arguments.get("query"), 120)
                if arguments.get("path") is not None:
                    safe_arguments["path"] = cls._replay_value(arguments.get("path"), 200)
            safe_request = {"name": name, "arguments": safe_arguments}

        safe = {
            "judgment": {
                "root_cause": cls._replay_value(judgment.get("root_cause"), MAX_REPLAY_FIELD_CHARS),
                "severity": severity,
                "confidence": confidence,
                "evidence": evidence,
            },
            "explanation": cls._replay_value(data.get("explanation"), MAX_REPLAY_FIELD_CHARS),
            "patch": cls._replay_value(data.get("patch"), MAX_REPLAY_PATCH_CHARS),
            "tool_request": safe_request,
            "next_action": cls._replay_value(data.get("next_action"), 300),
            "needs_review": bool(data.get("needs_review", False)),
        }
        serialized = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
        if len(serialized) <= limit:
            return serialized
        # A patch is the largest optional field; drop it before clipping the rest.
        safe["patch"] = ""
        serialized = json.dumps(safe, ensure_ascii=False, separators=(",", ":"))
        if len(serialized) <= limit:
            return serialized
        return serialized[:limit]

    def _commit_tool_observation(
        self,
        scope: dict[str, Any],
        sent: dict[str, dict[int, str]],
        chars: int,
    ) -> None:
        scope["tool_chars_used"] = int(scope.get("tool_chars_used", 0)) + chars
        for path, lines in sent.items():
            target = scope.setdefault("sent_lines", {}).setdefault(path, {})
            for number, line_text in lines.items():
                target[number] = line_text

    def _execute_tool(
        self, case_id: str, request: Any, scope: dict[str, Any]
    ) -> tuple[str, list[tuple[str, int, str, str]]]:
        self._check_workspace(case_id, scope)
        workspace = self.cases.workspace(case_id)
        if not isinstance(request, dict) or not isinstance(request.get("name"), str):
            return "TOOL_ERROR: tool request must contain a name", []
        name = request["name"]
        safe_name = name if len(name) <= 80 else name[:79] + "…"
        arguments = request.get("arguments") or {}
        if not isinstance(arguments, dict):
            return "TOOL_ERROR: arguments must be an object", []
        allowed = set(scope.get("files", []))
        if not allowed:
            return "TOOL_ERROR: the confirmed scope is empty", []
        try:
            if name == "list_files":
                return json.dumps(sorted(allowed)), []
            elif name == "read_file":
                relative = str(arguments.get("path", ""))
                if relative not in allowed:
                    return "TOOL_ERROR: path is outside the confirmed scope", []
                start = max(1, int(arguments.get("start", 1)))
                end = min(start + 79, int(arguments.get("end", start + 79)))
                text = read_text_file(workspace, relative, limit=MAX_FILE_BYTES)
                lines = text.splitlines()
                self._check_workspace(case_id, scope)
                entries = [
                    (relative, number, f"{number}: ", lines[number - 1])
                    for number in range(start, min(end, len(lines)) + 1)
                ]
                return "", entries
            elif name == "search_text":
                query = str(arguments.get("query", "")).strip()
                if not query or len(query) > 120:
                    return "TOOL_ERROR: query must be 1-120 characters", []
                selected = [str(arguments["path"])] if arguments.get("path") else sorted(allowed)
                if any(relative not in allowed for relative in selected):
                    return "TOOL_ERROR: search path is outside the confirmed scope", []
                entries: list[tuple[str, int, str, str]] = []
                for relative in selected:
                    path = resolve_under(workspace, relative)
                    self._check_workspace(case_id, scope)
                    if path.is_symlink() or not path.is_file():
                        continue
                    try:
                        lines = read_text_file(workspace, relative, limit=MAX_FILE_BYTES).splitlines()
                    except ValidationError:
                        continue
                    for number, line in enumerate(lines, 1):
                        if query.lower() in line.lower():
                            entries.append((relative, number, f"{relative}:{number}: ", line.strip()))
                            if len(entries) >= MAX_SEARCH_MATCHES:
                                break
                    if len(entries) >= MAX_SEARCH_MATCHES:
                        break
                return ("", entries) if entries else ("No matches", [])
            else:
                return f"TOOL_ERROR: tool {safe_name} is not registered", []
        except (ValidationError, ValueError, OSError) as exc:
            message = str(exc)
            if "File not found" in message:
                return "MISSING_FILE: " + message, []
            return "TOOL_ERROR: " + message, []

    def _finalize(
        self,
        case_id: str,
        data: dict[str, Any],
        trace: list[dict[str, Any]],
        scope: dict[str, Any],
        *,
        force_partial: bool = False,
    ) -> tuple[dict[str, Any], str]:
        judgment = data.get("judgment") if isinstance(data.get("judgment"), dict) else {}
        evidence = judgment.get("evidence") if isinstance(judgment.get("evidence"), list) else []
        checked, problems = check_evidence(
            self.cases.workspace(case_id),
            evidence,
            allowed_paths=scope.get("files", []),
            provided_excerpts=scope.get("excerpts", {}),
            provided_lines=scope.get("sent_lines") or None,
        )
        if not evidence:
            problems.append("No evidence lines were provided")
        try:
            confidence = max(0.0, min(1.0, float(judgment.get("confidence", 0))))
        except (TypeError, ValueError):
            confidence = 0.0
            problems.append("Confidence was not a number")
        normalized_judgment = {
            "root_cause": str(judgment.get("root_cause", ""))[:500],
            "severity": str(judgment.get("severity", "medium")),
            "confidence": confidence,
            "evidence": checked,
        }
        explanation = str(data.get("explanation", ""))[:4_000]
        patch = str(data.get("patch", ""))[:60_000]
        patch_check: dict[str, Any] = {"ok": False, "detail": "No patch was proposed"}
        if patch.strip():
            try:
                validate_patch(patch)
                ok, detail = self.cases.check_patch(
                    case_id, patch, expected_revision=str(scope.get("workspace_revision", ""))
                )
                patch_check = {"ok": ok, "detail": truncate(detail, 1_500)}
                if not ok:
                    problems.append("git apply --check failed")
            except ValidationError as exc:
                patch_check = {"ok": False, "detail": str(exc)}
                problems.append(str(exc))
        if force_partial:
            problems.append("The last tool observation was not sent to the model")
        needs_review = bool(data.get("needs_review")) or bool(problems) or not patch.strip() or not patch_check["ok"]
        result = {
            "judgment": normalized_judgment,
            "explanation": explanation,
            "patch": patch,
            "patch_check": patch_check,
            "patch_hash": patch_sha256(patch) if patch.strip() else "",
            "base_revision": scope.get("workspace_revision", ""),
            "tool_trace": trace,
            "needs_review": needs_review,
            "confidence": confidence,
            "problems": problems,
        }
        if not explanation and not normalized_judgment["root_cause"]:
            return {**result, "needs_review": True, "error": "The model did not return a judgement"}, "failed"
        if not patch.strip() or not patch_check["ok"]:
            return {**result, "error": "A usable patch was not produced"}, "partial"
        if needs_review:
            return {**result, "error": "Evidence or schema needs review before apply"}, "partial"
        return result, "succeeded"
