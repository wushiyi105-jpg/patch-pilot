"""Run one fixed pytest command inside a copied case workspace."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from patch_pilot.domain.errors import ValidationError
from patch_pilot.domain.rules import truncate
from patch_pilot.ports import RunResult

FIXED_COMMAND = "python -m pytest -q"
MAX_SECONDS = 30
MAX_OUTPUT_BYTES = 200_000
MAX_LOG_CHARS = 20_000

# Windows starts this launcher first, assigns it to the job, then releases it with
# one byte on stdin. The launcher only then starts pytest, so the target (and any
# process it spawns) is already inside the job when it gets its first instruction.
_WINDOWS_LAUNCHER = (
    "import subprocess, sys\n"
    "token = sys.stdin.buffer.read(1)\n"
    "if token != b'1':\n"
    "    sys.stdin.close()\n"
    "    raise SystemExit(2)\n"
    "sys.stdin.close()\n"
    "proc = subprocess.Popen([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider'])\n"
    "raise SystemExit(proc.wait())\n"
)

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _WindowsJob:
        """Kill-on-close job object; descendants cannot outlive the verification run."""

        def __init__(self) -> None:
            class IO_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_ulonglong),
                    ("WriteOperationCount", ctypes.c_ulonglong),
                    ("OtherOperationCount", ctypes.c_ulonglong),
                    ("ReadTransferCount", ctypes.c_ulonglong),
                    ("WriteTransferCount", ctypes.c_ulonglong),
                    ("OtherTransferCount", ctypes.c_ulonglong),
                ]

            class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            self._ctypes = ctypes
            self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._kernel32.CreateJobObjectW.restype = wintypes.HANDLE
            self._kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            self._kernel32.SetInformationJobObject.restype = wintypes.BOOL
            self._kernel32.SetInformationJobObject.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            self._kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
            self._kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            self._kernel32.TerminateJobObject.restype = wintypes.BOOL
            self._kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            self._kernel32.CloseHandle.restype = wintypes.BOOL
            self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            self._handle = self._kernel32.CreateJobObjectW(None, None)
            if not self._handle:
                raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
            limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            limits.BasicLimitInformation.LimitFlags = 0x00002000  # KILL_ON_JOB_CLOSE
            if not self._kernel32.SetInformationJobObject(
                self._handle,
                9,  # JobObjectExtendedLimitInformation
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            ):
                error = ctypes.get_last_error()
                self.close()
                raise OSError(error, "SetInformationJobObject failed")

        def assign(self, process: subprocess.Popen) -> None:
            if not self._handle:
                raise OSError("The Windows job object is closed")
            if not self._kernel32.AssignProcessToJobObject(
                self._handle, wintypes.HANDLE(int(process._handle))
            ):
                raise OSError(self._ctypes.get_last_error(), "AssignProcessToJobObject failed")

        def terminate(self) -> None:
            if self._handle:
                self._kernel32.TerminateJobObject(self._handle, 1)

        def close(self) -> None:
            if self._handle:
                self._kernel32.CloseHandle(self._handle)
                self._handle = None

else:
    _WindowsJob = None  # type: ignore[assignment]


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


def _drain(stream, state: dict[str, int | bool], lock: threading.Lock, chunks: list[bytes]) -> None:
    """Read continuously but retain at most MAX_OUTPUT_BYTES on disk/memory."""
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk:
                break
            with lock:
                state["total"] = int(state["total"]) + len(chunk)
                remaining = MAX_OUTPUT_BYTES - int(state["stored"])
                if remaining > 0:
                    kept = chunk[:remaining]
                    chunks.append(kept)
                    state["stored"] = int(state["stored"]) + len(kept)
                if len(chunk) > max(0, remaining):
                    state["truncated"] = True
    finally:
        stream.close()


def _kill_group(pgid: int | None) -> None:
    if pgid is None:
        return
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass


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
        state: dict[str, int | bool] = {"total": 0, "stored": 0, "truncated": False}
        chunks: list[bytes] = []
        lock = threading.Lock()
        with tempfile.TemporaryDirectory(prefix="patch-pilot-run-") as tmp:
            env = _build_env(root, tmp)
            kwargs: dict[str, object] = {}
            if os.name != "nt":
                kwargs["start_new_session"] = True
            launch = (
                [sys.executable, "-c", _WINDOWS_LAUNCHER]
                if os.name == "nt"
                else [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
            )
            process = subprocess.Popen(
                launch,
                cwd=root,
                stdin=subprocess.PIPE if os.name == "nt" else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                shell=False,
                bufsize=0,
                **kwargs,
            )
            job = None
            pgid: int | None = None
            try:
                if os.name == "nt":
                    try:
                        job = _WindowsJob()
                        job.assign(process)
                        if process.stdin is None:
                            raise OSError("The Windows launcher stdin pipe is unavailable")
                        process.stdin.write(b"1")
                        process.stdin.flush()
                        process.stdin.close()
                    except OSError as exc:
                        if process.stdin is not None and not process.stdin.closed:
                            process.stdin.close()
                        process.kill()
                        process.wait(timeout=5)
                        if job is not None:
                            job.close()
                            job = None
                        raise ValidationError(
                            f"Could not contain the verification process with a Windows job object: {exc}"
                        ) from exc
                else:
                    pgid = os.getpgid(process.pid)
                readers = [
                    threading.Thread(
                        target=_drain, args=(process.stdout, state, lock, chunks), daemon=True
                    ),
                    threading.Thread(
                        target=_drain, args=(process.stderr, state, lock, chunks), daemon=True
                    ),
                ]
                for reader in readers:
                    reader.start()
                try:
                    process.wait(timeout=self.timeout)
                    exit_code = int(process.returncode if process.returncode is not None else 1)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    exit_code = 124
                    if job is not None:
                        job.terminate()
                    _kill_group(pgid)
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                finally:
                    # The parent may have exited normally while a child still owns the
                    # workspace. Closing the job (or killing the process group) stops it.
                    if job is not None:
                        job.close()
                    _kill_group(pgid)
                    for reader in readers:
                        reader.join(timeout=5)
            finally:
                if process.stdin is not None and not process.stdin.closed:
                    process.stdin.close()
                if job is not None:
                    job.close()
            output = b"".join(chunks).decode("utf-8", "replace")
            if state["truncated"]:
                output = (
                    f"… output capped at {MAX_OUTPUT_BYTES} bytes "
                    f"({state['total']} bytes observed)\n{output}"
                )
        if timed_out:
            output += f"\nVerification timed out after {self.timeout} seconds; the process tree was stopped."
            status = "error"
        elif exit_code == 0:
            status = "passed"
        else:
            status = "red"
        duration_ms = int((time.monotonic() - started) * 1000)
        log = f"$ {FIXED_COMMAND}\n{truncate(output, MAX_LOG_CHARS)}\n\nverification: {status} ({duration_ms} ms)"
        return RunResult(status=status, log=log, exit_code=exit_code, duration_ms=duration_ms)
