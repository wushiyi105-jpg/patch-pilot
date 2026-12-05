"""Case lifecycle: copy a small repository, run the fixed test, check and apply a patch."""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from patch_pilot import __version__
from patch_pilot.adapters.db import Store
from patch_pilot.domain.errors import Conflict, NotFound, ValidationError
from patch_pilot.domain.rules import (
    MAX_IMPORT_BYTES,
    MAX_TEXT_FILES,
    TEXT_SUFFIXES,
    now_iso,
    normalize_patch_text,
    patch_sha256,
    resolve_under,
    summarize_pytest,
    truncate,
    validate_patch,
)
from patch_pilot.ports import RunnerPort

FIXED_COMMAND = "python -m pytest -q"
IGNORED_TREE_PARTS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache"}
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


@contextmanager
def _case_mutation_lock(case_dir: Path):
    """Cross-process lock for patch, run, and reset on one case."""
    case_dir.mkdir(parents=True, exist_ok=True)
    lock_path = case_dir / ".mutation.lock"
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    locked = False
    try:
        if os.fstat(descriptor).st_size == 0:
            os.write(descriptor, b"0")
        os.lseek(descriptor, 0, os.SEEK_SET)
        deadline = time.monotonic() + 10
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise Conflict(
                        "Another run, reset, or patch operation is still using this case; "
                        "wait for it to finish and retry"
                    ) from exc
                time.sleep(0.1)
        yield
    finally:
        if locked:
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)
        else:
            os.close(descriptor)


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

    def _case_dir(self, case_id: str) -> Path:
        return self.workspace(case_id).parent

    def workspace_revision(self, case_id: str) -> str:
        """Content digest for the whole copied workspace, including untracked files."""
        workspace = self.workspace(case_id)
        head = _git(workspace, "rev-parse", "HEAD").stdout.strip()
        digest = hashlib.sha256()
        digest.update(f"HEAD:{head}\n".encode("utf-8"))
        for path in sorted(workspace.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(workspace)
            if any(part in IGNORED_TREE_PARTS for part in relative.parts):
                continue
            digest.update(relative.as_posix().encode("utf-8"))
            digest.update(b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
        return "sha256:" + digest.hexdigest()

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
        baseline_status = "verified" if result.status == "passed" else "red"
        return self.store.create_case(
            {
                "id": case_id,
                "title": title.strip()[:120] or "Untitled case",
                "source_kind": "sample",
                "source_ref": "built-in cart threshold",
                "workspace": f"cases/{case_id}/repo",
                "status": baseline_status,
                "baseline_status": baseline_status,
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
            baseline_status = "verified" if result.status == "passed" else "red"
            return self.store.create_case(
                {
                    "id": case_id,
                    "title": title.strip()[:120] or source.name[:120] or "Imported case",
                    "source_kind": "folder",
                    "source_ref": str(source),
                    "workspace": f"cases/{case_id}/repo",
                    "status": baseline_status,
                    "baseline_status": baseline_status,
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
        if not self.store.get_case(case_id):
            raise NotFound("Case not found")
        with _case_mutation_lock(self._case_dir(case_id)):
            case = self.store.get_case(case_id)
            if not case:
                raise NotFound("Case not found")
            result = self.runner.run(str(self.workspace(case_id)), FIXED_COMMAND)
            status = "verified" if result.status == "passed" else "red"
            self.store.update_case(case_id, status=status, last_log=result.log, updated_at=now_iso())
        return self.store.get_case(case_id) or {}

    def _untracked_diff(self, workspace: Path) -> str:
        listed = _git(workspace, "ls-files", "--others", "--exclude-standard")
        if listed.returncode != 0:
            return ""
        chunks: list[str] = []
        for relative in listed.stdout.splitlines():
            if not relative.strip():
                continue
            path = resolve_under(workspace, relative)
            if not path.is_file() or path.is_symlink() or path.suffix.lower() not in TEXT_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            body = "".join(
                difflib.unified_diff(
                    [],
                    text.splitlines(keepends=True),
                    fromfile="/dev/null",
                    tofile=f"b/{relative}",
                )
            )
            chunks.append(f"diff --git a/{relative} b/{relative}\nnew file mode 100644\n{body}")
        return "\n".join(chunks)

    def diff(self, case_id: str) -> str:
        workspace = self.workspace(case_id)
        result = _git(workspace, "diff", "--no-color")
        if result.returncode != 0:
            return f"Could not read the diff: {result.stderr.strip()}"
        parts = [result.stdout.rstrip()]
        extra = self._untracked_diff(workspace).strip()
        if extra:
            parts.append(extra)
        content = "\n\n".join(part for part in parts if part)
        return truncate(content or "(no working-tree changes)")

    def file_count(self, case_id: str) -> int:
        workspace = self.workspace(case_id)
        return sum(1 for path in workspace.rglob("*") if path.is_file() and ".git" not in path.parts)

    def _patch_file(self, case_id: str, patch_text: str) -> Path:
        normalized = normalize_patch_text(patch_text).strip() + "\n"
        patch_hash = patch_sha256(patch_text)
        directory = self._case_dir(case_id) / "patches"
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{patch_hash}.diff"
        if target.exists():
            if target.read_text(encoding="utf-8") != normalized:
                raise Conflict("Patch hash collision; refusing to reuse a different patch file")
            return target
        temporary = directory / f".{patch_hash}.{uuid.uuid4().hex[:8]}.tmp"
        temporary.write_text(normalized, encoding="utf-8")
        os.replace(temporary, target)
        return target

    def _check_patch_locked(self, case_id: str, patch_text: str, expected_revision: str) -> tuple[bool, str]:
        validate_patch(patch_text)
        if not expected_revision:
            raise Conflict("The workspace revision is required; reopen the case before checking a patch")
        if self.workspace_revision(case_id) != expected_revision:
            raise Conflict("The workspace changed after the patch was prepared; preview again")
        workspace = self.workspace(case_id)
        patch_file = self._patch_file(case_id, patch_text)
        result = _git(workspace, "apply", "--check", str(patch_file))
        detail = (result.stdout + result.stderr).strip() or "git apply --check passed"
        return result.returncode == 0, detail

    def check_patch(
        self, case_id: str, patch_text: str, *, expected_revision: str
    ) -> tuple[bool, str]:
        with _case_mutation_lock(self._case_dir(case_id)):
            return self._check_patch_locked(case_id, patch_text, expected_revision)

    def _record_attempt(
        self,
        case_id: str,
        attempt_id: str,
        status: str,
        patch_text: str,
        log: str,
        now: str,
        *,
        applied_at: str | None,
        case_status: str | None = None,
    ) -> dict[str, Any]:
        values: dict[str, Any] = {"patch_text": patch_text, "updated_at": now}
        if case_status is not None:
            values["status"] = case_status
            values["last_log"] = log
        return self.store.add_attempt_and_update_case(
            {
                "id": attempt_id,
                "case_id": case_id,
                "status": status,
                "patch_text": patch_text,
                "log": log,
                "created_at": now,
                "applied_at": applied_at,
            },
            case_id,
            values,
        )

    def apply_patch(
        self,
        case_id: str,
        patch_text: str,
        *,
        expected_revision: str,
        expected_patch_hash: str | None = None,
    ) -> dict[str, Any]:
        if not expected_revision:
            raise Conflict("The workspace revision is required; reopen the case before applying a patch")
        patch_text = normalize_patch_text(patch_text)
        paths = validate_patch(patch_text)
        actual_hash = patch_sha256(patch_text)
        if expected_patch_hash and expected_patch_hash != actual_hash:
            raise Conflict("The pasted patch does not match the reviewed patch hash")
        with _case_mutation_lock(self._case_dir(case_id)):
            case = self.store.get_case(case_id)
            if not case:
                raise NotFound("Case not found")
            if self.workspace_revision(case_id) != expected_revision:
                raise Conflict("The workspace changed after the patch was reviewed; preview again")
            workspace = self.workspace(case_id)
            attempt_id = _id("attempt")
            now = now_iso()
            patch_file = self._patch_file(case_id, patch_text)
            check = _git(workspace, "apply", "--check", str(patch_file))
            if check.returncode != 0:
                log = f"$ git apply --check\n{check.stderr.strip()}\n\ncheck: failed"
                return self._record_attempt(case_id, attempt_id, "check_failed", patch_text, log, now, applied_at=None)
            applied = _git(workspace, "apply", str(patch_file))
            if applied.returncode != 0:
                log = f"$ git apply\n{applied.stderr.strip()}\n\napply: failed"
                return self._record_attempt(case_id, attempt_id, "apply_failed", patch_text, log, now, applied_at=None)
            try:
                verification = self.runner.run(str(workspace), FIXED_COMMAND)
                status = "verified" if verification.status == "passed" else "red"
                verification_log = verification.log
            except Exception as exc:  # files are already changed; record the real partial state
                status = "error"
                verification_log = (
                    f"$ {FIXED_COMMAND}\nPatch was applied, but verification did not complete: {exc}"
                )
            log = f"$ git apply\napplied files: {', '.join(paths)}\n\n{verification_log}"
            case_status = "verified" if status == "verified" else "red"
            return self._record_attempt(
                case_id,
                attempt_id,
                status,
                patch_text,
                log,
                now,
                applied_at=now,
                case_status=case_status,
            )

    def reset(self, case_id: str) -> None:
        with _case_mutation_lock(self._case_dir(case_id)):
            case = self.store.get_case(case_id)
            if not case:
                raise NotFound("Case not found")
            workspace = self.workspace(case_id)
            result = _git(workspace, "reset", "--hard", "HEAD")
            if result.returncode != 0:
                raise Conflict(f"Could not reset the workspace: {result.stderr.strip()}")
            clean = _git(workspace, "clean", "-fd")
            if clean.returncode != 0:
                raise Conflict(f"Could not clean the workspace: {clean.stderr.strip()}")
            baseline_status = case.get("baseline_status") or "red"
            baseline_log = case.get("initial_log") or "Reset to the baseline. Run tests to confirm."
            self.store.update_case(
                case_id,
                status=baseline_status,
                last_log=baseline_log,
                patch_text="",
                updated_at=now_iso(),
            )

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
            "workspace_revision": self.workspace_revision(case_id),
            "test_command": FIXED_COMMAND,
            "product_version": __version__,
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
            f"- Baseline status: `{case.get('baseline_status', 'red')}`",
            f"- Workspace revision: `{payload['workspace_revision']}`",
            f"- Fixed command: `{FIXED_COMMAND}`",
            f"- Latest summary: {payload['summary']}",
            "",
            "## Initial failure log",
            "",
            "```text",
            case["initial_log"] or "(no initial log)",
            "```",
            "",
            "## Latest verification log",
            "",
            "```text",
            case["last_log"] or "(no verification run)",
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
