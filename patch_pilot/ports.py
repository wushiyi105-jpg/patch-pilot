"""Contracts used by the application layer; implementations live in adapters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class RunResult:
    status: str
    log: str
    exit_code: int
    duration_ms: int


class RunnerPort(Protocol):
    def run(self, workspace: str, command: str) -> RunResult:
        ...


class ModelPort(Protocol):
    def complete(self, base_url: str, api_key: str, model: str, messages: list[dict]) -> str:
        ...
