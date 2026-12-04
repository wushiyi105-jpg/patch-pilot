"""Case lifecycle: copy a small repository, run the fixed test, check and apply a patch."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from patch_pilot.adapters.db import Store
from patch_pilot.domain.errors import Conflict, NotFound, ValidationError
from patch_pilot.domain.rules import (
    MAX_IMPORT_BYTES,
    MAX_TEXT_FILES,
    TEXT_SUFFIXES,
    now_iso,
    summarize_pytest,
    truncate,
    validate_patch,
)
from patch_pilot.ports import RunnerPort

FIXED_COMMAND = "python -m pytest -q"
SAMPLE_CART = '''"""Tiny cart fee rules used by the sample case."""


def shipping_fee(subtotal_cents: int) -> int:
    if subtotal_cents > 5000:
        return 0
    return 499
'''
SAMPLE_TEST = '''from cart import shipping_fee


def test_free_shipping_at_threshold():
    assert shipping_fee(5000) == 0


def test_standard_fee_below_threshold():
    assert shipping_fee(4999) == 499
'''


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _git(workspace: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        shell=False,
        timeout=30,
    )


def _init_repo(workspace: Path) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    for args in (
        ("init", "-q"),
        ("config", "user.email", "patch-pilot@localhost"),
        ("config", "user.name", "Patch Pilot"),
        ("add", "-A"),
        ("commit", "-q", "-m", "baseline"),
    ):
        result = _git(workspace, *args)
        if result.returncode != 0:
            raise ValidationError(f"Could not prepare the copied workspace: {result.stderr.strip()}")


def _safe_source(path: Path) -> Path:
    if not path.is_absolute():
        raise ValidationError("Enter an absolute source folder path")
    if path.is_symlink():
        raise ValidationError("A symlinked source folder is not accepted")
    if not path.is_dir():
        raise ValidationError("Source folder does not exist")
    return path.resolve()


def _copy_text_tree(source: Path, destination: Path) -> tuple[int, int]:
    files = 0
    total = 0
    for current, dirnames, filenames in os.walk(source, followlinks=False):
        current_path = Path(current)
        dirnames[:] = [
            name for name in dirnames
            if name not in {".git", "data", "__pycache__", ".venv", "node_modules", ".pytest_cache"}
            and not (current_path / name).is_symlink()
        ]
        for name in filenames:
            item = current_path / name
            if item.is_symlink():
                continue
            if item.suffix.lower() not in TEXT_SUFFIXES:
                continue
            if item.stat().st_size > 400_000:
                raise ValidationError(f"Text file is larger than 400 KB: {item}")
            relative = item.relative_to(source)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            files += 1
            total += item.stat().st_size
            if files > MAX_TEXT_FILES:
                raise ValidationError(f"Source folder has more than {MAX_TEXT_FILES} text files")
            if total > MAX_IMPORT_BYTES:
                raise ValidationError("Source text files exceed the 2 MB import budget")
    return files, total


class CaseService:
    def __init__(self, store: Store, data_dir: Path, runner: RunnerPort) -> None:
        self.store = store
        self.data_dir = data_dir
        self.runner = runner

    def workspace(self, case_id: str) -> Path:
        case = self.store.get_case(case_id)
        if not case:
            raise NotFound("Case not found")
        path = (self.data_dir / case["workspace"]).resolve()
        try:
            path.relative_to(self.data_dir.resolve())
        except ValueError as exc:
            raise Conflict("Case workspace is outside the data directory") from exc
        return path

    def create_sample(self, title: str = "Threshold bug in a shipping fee") -> dict[str, Any]:
        case_id = _id("case")
        workspace = self.data_dir / "cases" / case_id / "repo"
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / "cart.py").write_text(SAMPLE_CART, encoding="utf-8")
        (workspace / "test_cart.py").write_text(SAMPLE_TEST, encoding="utf-8")
        (workspace / "README.md").write_text("# Sample cart case\n\nOne boundary test is red.\n", encoding="utf-8")
        _init_repo(workspace)
        result = self.runner.run(str(workspace), FIXED_COMMAND)
        now = now_iso()
        return self.store.create_case(
            {
                "id": case_id,
                "title": title.strip()[:120] or "Untitled case",
                "source_kind": "sample",
                "source_ref": "built-in cart threshold",
                "workspace": f"cases/{case_id}/repo",
                "status": "verified" if result.status == "passed" else "red",
                "initial_log": result.log,
                "last_log": result.log,
                "patch_text": "",
                "created_at": now,
                "updated_at": now,
            }
        )

    def import_folder(self, source_value: str, title: str = "") -> dict[str, Any]:
        source = _safe_source(Path(source_value.strip()).expanduser())
        staging = self.data_dir / "cases" / f"_staging_{uuid.uuid4().hex[:8]}" / "repo"
        try:
            files, total = _copy_text_tree(source, staging)
            if files == 0:
                raise ValidationError("No supported text files were found in that folder")
            if not any(p.name.startswith("test_") or p.name.endswith("_test.py") for p in staging.rglob("*.py")):
                raise ValidationError("No pytest-style test file was found (test_*.py or *_test.py)")
            _init_repo(staging)
            case_id = _id("case")
            final_parent = self.data_dir / "cases" / case_id
            final_parent.mkdir(parents=True, exist_ok=True)
            final_workspace = final_parent / "repo"
            shutil.move(str(staging), str(final_workspace))
            result = self.runner.run(str(final_workspace), FIXED_COMMAND)
            now = now_iso()
            return self.store.create_case(
                {
                    "id": case_id,
                    "title": title.strip()[:120] or source.name[:120] or "Imported case",
                    "source_kind": "folder",
                    "source_ref": str(source),
                    "workspace": f"cases/{case_id}/repo",
                    "status": "verified" if result.status == "passed" else "red",
                    "initial_log": result.log,
                    "last_log": result.log,
                    "patch_text": "",
                    "created_at": now,
                    "updated_at": now,
                }
            )
        finally:
            staging_root = staging.parent
            if staging_root.exists():
                shutil.rmtree(staging_root, ignore_errors=True)

    def run(self, case_id: str) -> dict[str, Any]:
        case = self.store.get_case(case_id)
        if not case:
            raise NotFound("Case not found")
        result = self.runner.run(str(self.workspace(case_id)), FIXED_COMMAND)
        status = "verified" if result.status == "passed" else "red"
        self.store.update_case(case_id, status=status, last_log=result.log, updated_at=now_iso())
        return self.store.get_case(case_id) or {}

    def diff(self, case_id: str) -> str:
        workspace = self.workspace(case_id)
        result = _git(workspace, "diff", "--no-color")
        if result.returncode != 0:
            return f"Could not read the diff: {result.stderr.strip()}"
        return truncate(result.stdout or "(no working-tree changes)")

    def file_count(self, case_id: str) -> int:
        workspace = self.workspace(case_id)
        return sum(1 for path in workspace.rglob("*") if path.is_file() and ".git" not in path.parts)

    def check_patch(self, case_id: str, patch_text: str) -> tuple[bool, str]:
        validate_patch(patch_text)
        workspace = self.workspace(case_id)
        patch_file = self.data_dir / "cases" / case_id / "candidate.diff"
        patch_file.write_text(patch_text.strip() + "\n", encoding="utf-8")
        result = _git(workspace, "apply", "--check", str(patch_file))
        detail = (result.stdout + result.stderr).strip() or "git apply --check passed"
        return result.returncode == 0, detail

    def apply_patch(self, case_id: str, patch_text: str) -> dict[str, Any]:
        case = self.store.get_case(case_id)
        if not case:
            raise NotFound("Case not found")
        paths = validate_patch(patch_text)
        workspace = self.workspace(case_id)
        attempt_id = _id("attempt")
        now = now_iso()
        patch_file = self.data_dir / "cases" / case_id / "pending.diff"
        patch_file.write_text(patch_text.strip() + "\n", encoding="utf-8")
        check = _git(workspace, "apply", "--check", str(patch_file))
        if check.returncode != 0:
            log = f"$ git apply --check\n{check.stderr.strip()}\n\ncheck: failed"
            attempt = self.store.add_attempt(
                {
                    "id": attempt_id,
                    "case_id": case_id,
                    "status": "check_failed",
                    "patch_text": patch_text,
                    "log": log,
                    "created_at": now,
                    "applied_at": None,
                }
            )
            self.store.update_case(case_id, patch_text=patch_text, updated_at=now)
            return attempt
        applied = _git(workspace, "apply", str(patch_file))
        if applied.returncode != 0:
            log = f"$ git apply\n{applied.stderr.strip()}\n\napply: failed"
            attempt = self.store.add_attempt(
                {
                    "id": attempt_id,
                    "case_id": case_id,
                    "status": "apply_failed",
                    "patch_text": patch_text,
                    "log": log,
                    "created_at": now,
                    "applied_at": None,
                }
            )
            self.store.update_case(case_id, patch_text=patch_text, updated_at=now)
            return attempt
        verification = self.runner.run(str(workspace), FIXED_COMMAND)
        status = "verified" if verification.status == "passed" else "red"
        log = f"$ git apply\napplied files: {', '.join(paths)}\n\n{verification.log}"
        attempt = self.store.add_attempt(
            {
                "id": attempt_id,
                "case_id": case_id,
                "status": status,
                "patch_text": patch_text,
                "log": log,
                "created_at": now,
                "applied_at": now,
            }
        )
        self.store.update_case(
            case_id,
            status=status,
            last_log=verification.log,
            patch_text=patch_text,
            updated_at=now_iso(),
        )
        return attempt

    def reset(self, case_id: str) -> None:
        workspace = self.workspace(case_id)
        result = _git(workspace, "reset", "--hard", "HEAD")
        if result.returncode != 0:
            raise Conflict(f"Could not reset the workspace: {result.stderr.strip()}")
        clean = _git(workspace, "clean", "-fd")
        if clean.returncode != 0:
            raise Conflict(f"Could not clean the workspace: {clean.stderr.strip()}")
        self.store.update_case(case_id, status="red", patch_text="", updated_at=now_iso())

    def export_payload(self, case_id: str) -> dict[str, Any]:
        case = self.store.get_case(case_id)
        if not case:
            raise NotFound("Case not found")
        attempts = self.store.list_attempts(case_id)
        tasks = self.store.list_tasks(case_id, limit=3)
        return {
            "case": case,
            "attempts": attempts,
            "tasks": tasks,
            "diff": self.diff(case_id),
            "summary": summarize_pytest(case["last_log"]),
            "test_command": FIXED_COMMAND,
        }

    def export_markdown(self, case_id: str) -> str:
        payload = self.export_payload(case_id)
        case = payload["case"]
        lines = [
            f"# Patch Pilot record - {case['title']}",
            "",
            f"- Case: `{case['id']}`",
            f"- Source: `{case['source_kind']}` / `{case['source_ref']}`",
            f"- Status: `{case['status']}`",
            f"- Fixed command: `{FIXED_COMMAND}`",
            f"- Summary: {payload['summary']}",
            "",
            "## Failure log",
            "",
            "```text",
            case["last_log"] or case["initial_log"],
            "```",
            "",
            "## Current diff",
            "",
            "```diff",
            payload["diff"],
            "```",
        ]
        if payload["attempts"]:
            lines += ["", "## Attempts", ""]
            for attempt in payload["attempts"]:
                lines += [
                    f"### {attempt['created_at']} - {attempt['status']}",
                    "",
                    "```diff",
                    attempt["patch_text"],
                    "```",
                    "",
                    "```text",
                    attempt["log"],
                    "```",
                    "",
                ]
        if payload["tasks"]:
            latest = payload["tasks"][0]
            result = latest.get("result") or {}
            lines += ["", "## Latest model task", "", f"- Status: `{latest['status']}`"]
            if result.get("judgment"):
                lines += [f"- Judgement: {json.dumps(result['judgment'], ensure_ascii=False)}"]
            if result.get("explanation"):
                lines += ["", result["explanation"]]
        return "\n".join(lines).strip() + "\n"

    def export_filename(self, case_id: str, extension: str) -> str:
        case = self.store.get_case(case_id)
        slug = re.sub(r"[^a-z0-9]+", "-", (case or {}).get("title", "patch").lower()).strip("-")[:50]
        return f"{(slug or 'patch')}-{case_id}.{extension}"
