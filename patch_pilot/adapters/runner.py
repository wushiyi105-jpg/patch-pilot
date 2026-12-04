"""Run one fixed pytest command inside a copied case workspace."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from patch_pilot.domain.errors import ValidationError
from patch_pilot.domain.rules import truncate
from patch_pilot.ports import RunResult

FIXED_COMMAND = "python -m pytest -q"
MAX_SECONDS = 30


def _build_env(root: Path, tmp: str) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(root),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
        "HOME": tmp,
        "TMPDIR": tmp,
        "TEMP": tmp,
        "TMP": tmp,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }
    # Windows needs these to resolve system DLLs when pytest imports plugins.
    for name in ("SYSTEMROOT", "WINDIR"):
        value = os.environ.get(name)
        if value:
            env[name] = value
    return env


class PytestRunner:
    def run(self, workspace: str, command: str) -> RunResult:
        if command.strip() != FIXED_COMMAND:
            raise ValidationError("Only the fixed verification command is allowed")
        root = Path(workspace).resolve()
        if not root.is_dir():
            raise ValidationError("Case workspace is missing")
        started = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="patch-pilot-run-") as tmp:
            env = _build_env(root, tmp)
            try:
                completed = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    timeout=MAX_SECONDS,
                    env=env,
                    shell=False,
                )
                output = (completed.stdout or "") + (completed.stderr or "")
                status = "passed" if completed.returncode == 0 else "red"
                exit_code = completed.returncode
            except subprocess.TimeoutExpired as exc:
                partial = (exc.stdout or "") + (exc.stderr or "")
                if isinstance(partial, bytes):
                    partial = partial.decode("utf-8", "replace")
                output = partial + f"\nVerification timed out after {MAX_SECONDS} seconds."
                status = "error"
                exit_code = 124
        duration_ms = int((time.monotonic() - started) * 1000)
        log = f"$ {FIXED_COMMAND}\n{truncate(output)}\n\nverification: {status} ({duration_ms} ms)"
        return RunResult(status=status, log=log, exit_code=exit_code, duration_ms=duration_ms)
