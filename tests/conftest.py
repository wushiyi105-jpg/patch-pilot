from __future__ import annotations

from pathlib import Path

import pytest

from patch_pilot.adapters.db import Store
from patch_pilot.adapters.runner import RunResult
from patch_pilot.app.cases import CaseService


class StaticRunner:
    def __init__(self, status: str = "red", log: str = "1 passed, 1 failed") -> None:
        self.status = status
        self.log = log
        self.calls: list[str] = []

    def run(self, workspace: str, command: str) -> RunResult:
        self.calls.append(command)
        return RunResult(status=self.status, log=self.log, exit_code=0 if self.status == "passed" else 1, duration_ms=1)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    value = Store(tmp_path / "test.sqlite3")
    value.init()
    return value


@pytest.fixture
def service(tmp_path: Path, store: Store) -> CaseService:
    return CaseService(store, tmp_path, StaticRunner("red"))
