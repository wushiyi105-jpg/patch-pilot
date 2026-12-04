"""Pure domain records. They carry no database, web, or model-library imports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    source_kind: str
    source_ref: str
    workspace: str
    status: str
    initial_log: str
    last_log: str
    patch_text: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class Attempt:
    id: str
    case_id: str
    status: str
    patch_text: str
    log: str
    created_at: str
    applied_at: str | None


@dataclass(frozen=True)
class Task:
    id: str
    case_id: str
    status: str
    config_version: int
    config_fingerprint: str
    scope: dict[str, Any]
    result: dict[str, Any] | None
    checkpoint: dict[str, Any] = field(default_factory=dict)
    budget_calls: int = 4
    calls_used: int = 0
    attempts: int = 0
    max_attempts: int = 2
    lease_owner: str | None = None
    lease_expires: str | None = None
    cancel_requested: bool = False
    error: str | None = None
    created_at: str = ""
    updated_at: str = ""
