from __future__ import annotations

from pathlib import Path

from patch_pilot.adapters.runner import PytestRunner, _build_env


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
