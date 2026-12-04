"""Run one fixed pytest command inside a copied case workspace."""

from __future__ import annotations

import os
import signal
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
MAX_OUTPUT_BYTES = 200_000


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


def _decode_part(value: bytes | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _combine_output(stdout: bytes | str | None, stderr: bytes | str | None) -> str:
    """Decode each stream independently; one stream may be bytes and the other None."""
    return _decode_part(stdout) + _decode_part(stderr)


def _read_capped(path: Path) -> str:
    size = path.stat().st_size
    with path.open("rb") as handle:
        data = handle.read(MAX_OUTPUT_BYTES)
    text = data.decode("utf-8", "replace")
    if size > MAX_OUTPUT_BYTES:
        text += f"\n… output truncated after {MAX_OUTPUT_BYTES} bytes ({size} total)"
    return text


def _terminate_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            text=True,
            shell=False,
            timeout=10,
        )
    else:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            process.kill()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


class PytestRunner:
    def __init__(self, timeout: int = MAX_SECONDS) -> None:
        self.timeout = timeout

    def run(self, workspace: str, command: str) -> RunResult:
        if command.strip() != FIXED_COMMAND:
            raise ValidationError("Only the fixed verification command is allowed")
        root = Path(workspace).resolve()
        if not root.is_dir():
            raise ValidationError("Case workspace is missing")
        started = time.monotonic()
        timed_out = False
        exit_code = 1
        with tempfile.TemporaryDirectory(prefix="patch-pilot-run-") as tmp:
            env = _build_env(root, tmp)
            stdout_path = Path(tmp) / "stdout.log"
            stderr_path = Path(tmp) / "stderr.log"
            with stdout_path.open("wb") as stdout_file, stderr_path.open("wb") as stderr_file:
                kwargs: dict[str, object] = {}
                if os.name != "nt":
                    kwargs["start_new_session"] = True
                process = subprocess.Popen(
                    [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                    cwd=root,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    env=env,
                    shell=False,
                    **kwargs,
                )
                try:
                    process.wait(timeout=self.timeout)
                    exit_code = int(process.returncode if process.returncode is not None else 1)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    exit_code = 124
                    _terminate_tree(process)
            output = _read_capped(stdout_path) + _read_capped(stderr_path)
        if timed_out:
            output += f"\nVerification timed out after {self.timeout} seconds; the process tree was stopped."
            status = "error"
        elif exit_code == 0:
            status = "passed"
        else:
            status = "red"
        duration_ms = int((time.monotonic() - started) * 1000)
        log = f"$ {FIXED_COMMAND}\n{truncate(output)}\n\nverification: {status} ({duration_ms} ms)"
        return RunResult(status=status, log=log, exit_code=exit_code, duration_ms=duration_ms)
