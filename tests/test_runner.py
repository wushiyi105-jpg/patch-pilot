from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from patch_pilot.adapters import runner as runner_module
from patch_pilot.adapters.runner import PytestRunner, _build_env, _combine_output
from patch_pilot.domain.errors import ValidationError


def test_combine_output_accepts_bytes_and_none_on_either_stream() -> None:
    assert _combine_output(b"out", None) == "out"
    assert _combine_output(None, b"err") == "err"
    assert _combine_output("out", None) == "out"


def test_build_env_keeps_windows_system_root_and_drops_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("SYSTEMROOT", r"C:\Windows")
    monkeypatch.setenv("WINDIR", r"C:\Windows")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    env = _build_env(tmp_path, str(tmp_path))
    assert env["SYSTEMROOT"] == r"C:\Windows"
    assert env["WINDIR"] == r"C:\Windows"
    assert "OPENAI_API_KEY" not in env


def test_runner_reports_red_then_green(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_sample.py").write_text("def test_ok():\n    assert 1 == 2\n", encoding="utf-8")
    runner = PytestRunner()
    red = runner.run(str(repo), "python -m pytest -q")
    assert red.status == "red"
    assert "1 failed" in red.log
    (repo / "test_sample.py").write_text("def test_ok():\n    assert 1 == 1\n", encoding="utf-8")
    green = runner.run(str(repo), "python -m pytest -q")
    assert green.status == "passed"
    assert "1 passed" in green.log


def test_runner_refuses_other_commands(tmp_path: Path) -> None:
    runner = PytestRunner()
    try:
        runner.run(str(tmp_path), "rm -rf /")
    except Exception as exc:
        assert "fixed verification command" in str(exc)
    else:
        raise AssertionError("unsafe command was accepted")


def test_runner_timeout_returns_error_and_stops_process(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_slow.py").write_text(
        "import time\n\n\ndef test_slow():\n    time.sleep(5)\n", encoding="utf-8"
    )
    result = PytestRunner(timeout=1).run(str(repo), "python -m pytest -q")
    assert result.status == "error"
    assert result.exit_code == 124
    assert "timed out" in result.log


def test_runner_stops_descendant_after_normal_parent_exit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    child = (
        "import pathlib, time\n"
        "time.sleep(3)\n"
        "pathlib.Path('escaped-after-parent.txt').write_text('still running')\n"
    )
    (repo / "test_spawn.py").write_text(
        "import subprocess, sys\n\n"
        "def test_spawns_background_child():\n"
        f"    subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "    assert True\n",
        encoding="utf-8",
    )
    result = PytestRunner(timeout=15).run(str(repo), "python -m pytest -q")
    assert result.status == "passed"
    time.sleep(4)
    assert not (repo / "escaped-after-parent.txt").exists()


def test_runner_timeout_stops_descendant(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    child = (
        "import pathlib, time\n"
        "time.sleep(4)\n"
        "pathlib.Path('escaped-after-timeout.txt').write_text('still running')\n"
    )
    (repo / "test_timeout_tree.py").write_text(
        "import subprocess, sys, time\n\n"
        "def test_times_out_with_child():\n"
        f"    subprocess.Popen([sys.executable, '-c', {child!r}])\n"
        "    time.sleep(30)\n",
        encoding="utf-8",
    )
    result = PytestRunner(timeout=1).run(str(repo), "python -m pytest -q")
    assert result.status == "error"
    time.sleep(5)
    assert not (repo / "escaped-after-timeout.txt").exists()


def test_runner_caps_collected_output(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(runner_module, "MAX_OUTPUT_BYTES", 10)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_noise.py").write_text(
        "def test_noise():\n"
        "    print('x' * 300)\n"
        "    assert False\n",
        encoding="utf-8",
    )
    result = PytestRunner(timeout=15).run(str(repo), "python -m pytest -q")
    assert result.status == "red"
    assert "output capped at 10 bytes" in result.log


@pytest.mark.skipif(os.name != "nt", reason="Windows launcher only")
def test_windows_launcher_requires_exact_token(tmp_path: Path) -> None:
    repo = tmp_path / "launcher"
    repo.mkdir()
    marker = repo / "launcher-target-started.txt"
    (repo / "test_marker.py").write_text(
        "import pathlib\n\n"
        "def test_marker():\n"
        "    pathlib.Path('launcher-target-started.txt').write_text('started')\n",
        encoding="utf-8",
    )
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    env = _build_env(repo, str(tmp))
    for token, should_start in ((b"1", True), (b"0", False), (b"", False)):
        marker.unlink(missing_ok=True)
        process = subprocess.Popen(
            [sys.executable, "-c", runner_module._WINDOWS_LAUNCHER],
            cwd=repo,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            shell=False,
        )
        stdout, stderr = process.communicate(token, timeout=20)
        assert process.returncode == (0 if should_start else 2), (stdout, stderr)
        assert marker.exists() is should_start


@pytest.mark.skipif(os.name != "nt", reason="Windows job object only")
def test_windows_containment_failure_does_not_start_target(tmp_path: Path, monkeypatch) -> None:
    class FailingJob:
        def assign(self, process) -> None:
            raise OSError("assign failed")

        def terminate(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(runner_module, "_WindowsJob", FailingJob)
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "test_marker.py").write_text(
        "import pathlib\n\n"
        "def test_marker():\n"
        "    pathlib.Path('started-without-containment.txt').write_text('bad')\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError, match="Could not contain"):
        PytestRunner(timeout=5).run(str(repo), "python -m pytest -q")
    time.sleep(0.5)
    assert not (repo / "started-without-containment.txt").exists()
