from __future__ import annotations

from pathlib import Path

import pytest

from patch_pilot.domain.errors import ValidationError
from patch_pilot.domain.rules import (
    check_evidence,
    config_fingerprint,
    mask_key,
    resolve_under,
    validate_patch,
)


PATCH = """diff --git a/cart.py b/cart.py
--- a/cart.py
+++ b/cart.py
@@ -4,2 +4,2 @@
-    if subtotal_cents > 5000:
+    if subtotal_cents >= 5000:
"""


def test_patch_paths_are_relative_and_known() -> None:
    assert validate_patch(PATCH) == ["cart.py"]
    with pytest.raises(ValidationError):
        validate_patch("diff --git a/../secret.py b/../secret.py\n--- a/../secret.py\n+++ b/../secret.py\n")


def test_absolute_patch_path_is_rejected() -> None:
    with pytest.raises(ValidationError):
        validate_patch("diff --git a/C:/secret.py b/C:/secret.py\n--- a/C:/secret.py\n+++ b/C:/secret.py\n")


def test_workspace_resolution_stays_inside(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "ok.py").write_text("x = 1\n", encoding="utf-8")
    assert resolve_under(workspace, "ok.py").name == "ok.py"
    with pytest.raises(ValidationError):
        resolve_under(workspace, "../outside.py")


def test_evidence_requires_exact_line(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "cart.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    checked, problems = check_evidence(
        workspace,
        [
            {"path": "cart.py", "line": 2, "quote": "two"},
            {"path": "cart.py", "line": 2, "quote": "missing"},
        ],
    )
    assert checked == [{"path": "cart.py", "line": 2, "quote": "two"}]
    assert problems and "Quote was not found" in problems[0]


def test_evidence_can_cite_a_line_actually_sent_by_a_tool(tmp_path: Path) -> None:
    workspace = tmp_path / "repo"
    workspace.mkdir()
    (workspace / "cart.py").write_text("one\ntwo\nthree\n", encoding="utf-8")
    sent = {"cart.py": {2: "two"}}
    checked, problems = check_evidence(
        workspace,
        [{"path": "cart.py", "line": 2, "quote": "two"}],
        allowed_paths=["cart.py"],
        provided_lines=sent,
    )
    assert checked == [{"path": "cart.py", "line": 2, "quote": "two"}]
    assert problems == []
    checked, problems = check_evidence(
        workspace,
        [{"path": "cart.py", "line": 3, "quote": "three"}],
        allowed_paths=["cart.py"],
        provided_lines=sent,
    )
    assert checked == []
    assert "line was not provided" in problems[0]


def test_config_fingerprint_is_stable_and_versioned() -> None:
    first = config_fingerprint("https://api.example.com", "model", "1234", 1)
    assert first == config_fingerprint("https://api.example.com", "model", "1234", 1)
    assert first != config_fingerprint("https://api.example.com", "model", "1234", 2)
    assert mask_key("sk-12345678") == "sk-…5678"
    assert mask_key("short") == "••••"
