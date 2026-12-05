from __future__ import annotations

from pathlib import Path

import pytest

from patch_pilot.adapters.runner import RunResult
from patch_pilot.app.cases import CaseService
from patch_pilot.domain.errors import Conflict, ValidationError

PATCH = """diff --git a/cart.py b/cart.py
--- a/cart.py
+++ b/cart.py
@@ -4,4 +4,4 @@
 def shipping_fee(subtotal_cents: int) -> int:
-    if subtotal_cents > 5000:
+    if subtotal_cents >= 5000:
         return 0
     return 499
"""


def test_sample_case_has_a_failed_run(service: CaseService) -> None:
    case = service.create_sample("Sample")
    assert case["status"] == "red"
    assert "1 passed, 1 failed" in case["initial_log"]
    assert service.file_count(case["id"]) == 3


def test_apply_patch_checks_then_verifies(service: CaseService) -> None:
    case = service.create_sample("Sample")
    service.runner.status = "passed"
    attempt = service.apply_patch(
        case["id"], PATCH, expected_revision=service.workspace_revision(case["id"])
    )
    assert attempt["status"] == "verified"
    assert "applied files: cart.py" in attempt["log"]
    assert ">=" in (service.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")
    assert service.store.get_case(case["id"])["status"] == "verified"


def test_bad_patch_does_not_change_workspace(service: CaseService) -> None:
    case = service.create_sample("Sample")
    bad = PATCH.replace("     return 499", "     return 498")
    attempt = service.apply_patch(
        case["id"], bad, expected_revision=service.workspace_revision(case["id"])
    )
    assert attempt["status"] == "check_failed"
    assert "if subtotal_cents > 5000" in (service.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")
    assert service.store.get_case(case["id"])["status"] == "red"


def test_reset_returns_to_baseline_and_keeps_baseline_log(service: CaseService) -> None:
    case = service.create_sample("Sample")
    service.apply_patch(case["id"], PATCH, expected_revision=service.workspace_revision(case["id"]))
    service.reset(case["id"])
    restored = service.store.get_case(case["id"])
    assert "if subtotal_cents > 5000" in (service.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")
    assert restored["status"] == "red"
    assert "1 passed, 1 failed" in restored["last_log"]
    assert service.store.list_attempts(case["id"])


def test_green_baseline_resets_verified_without_faking_red(tmp_path: Path, store) -> None:
    class GreenRunner:
        def run(self, workspace: str, command: str) -> RunResult:
            return RunResult(status="passed", log="2 passed", exit_code=0, duration_ms=1)

    cases = CaseService(store, tmp_path, GreenRunner())
    case = cases.create_sample("Green baseline")
    assert case["baseline_status"] == "verified"
    cases.reset(case["id"])
    restored = store.get_case(case["id"])
    assert restored["status"] == "verified"
    assert "2 passed" in restored["last_log"]


def test_stale_revision_blocks_apply(service: CaseService) -> None:
    case = service.create_sample("Sample")
    with pytest.raises(Conflict, match="changed after the patch was reviewed"):
        service.apply_patch(case["id"], PATCH, expected_revision="sha256:stale")
    with pytest.raises(Conflict, match="revision is required"):
        service.apply_patch(case["id"], PATCH, expected_revision="")
    assert "if subtotal_cents > 5000" in (service.workspace(case["id"]) / "cart.py").read_text(encoding="utf-8")


def test_diff_and_export_include_untracked_new_file(service: CaseService) -> None:
    case = service.create_sample("New file")
    (service.workspace(case["id"]) / "extra.py").write_text("VALUE = 1\n", encoding="utf-8")
    diff = service.diff(case["id"])
    assert "diff --git a/extra.py b/extra.py" in diff
    assert "+VALUE = 1" in diff
    markdown = service.export_markdown(case["id"])
    assert "Initial failure log" in markdown
    assert "Latest verification log" in markdown
    assert "extra.py" in markdown


def test_import_copies_source_and_keeps_it_untouched(tmp_path: Path, service: CaseService) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (source / "test_calc.py").write_text("from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n", encoding="utf-8")
    before = (source / "calc.py").read_bytes()
    case = service.import_folder(str(source), "Imported")
    assert case["source_kind"] == "folder"
    assert (source / "calc.py").read_bytes() == before
    assert (service.workspace(case["id"]) / "calc.py").read_text(encoding="utf-8").startswith("def add")


def test_import_rejects_missing_tests(tmp_path: Path, service: CaseService) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "calc.py").write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(ValidationError, match="pytest-style"):
        service.import_folder(str(source), "No tests")


def test_export_contains_failure_and_patch(service: CaseService) -> None:
    case = service.create_sample("Export case")
    service.apply_patch(case["id"], PATCH, expected_revision=service.workspace_revision(case["id"]))
    markdown = service.export_markdown(case["id"])
    assert "Patch Pilot record" in markdown
    assert "Initial failure log" in markdown
    assert "Latest verification log" in markdown
    assert "subtotal_cents >= 5000" in markdown
    assert service.export_filename(case["id"], "md").endswith(".md")
