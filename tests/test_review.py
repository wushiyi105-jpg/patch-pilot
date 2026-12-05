from __future__ import annotations

from fastapi.testclient import TestClient

from patch_pilot.adapters.model_api import FakeModelClient
from patch_pilot.domain.review import review_patch
from patch_pilot.domain.rules import patch_sha256
from patch_pilot.iface.web import create_app
from tests.conftest import StaticRunner
from tests.test_web import PATCH, create_web_case


def test_line_review_preserves_numbers_counts_and_patch_identity():
    result = review_patch(PATCH.replace("\n", "\r\n"))
    assert result["sha256"] == patch_sha256(PATCH)
    assert result["added"] == result["removed"] == 1
    assert len(result["files"]) == 1 and not result["warnings"]
    lines = result["files"][0]["hunks"][0]["lines"]
    assert lines[0]["old"] == lines[0]["new"] == 4
    assert lines[1]["kind"] == "removed" and lines[1]["old"] == 5 and lines[1]["new"] is None
    assert lines[2]["kind"] == "added" and lines[2]["new"] == 5 and lines[2]["old"] is None


def test_new_deleted_and_multiple_files_are_not_confused_with_metadata():
    text = ("diff --git a/new.py b/new.py\nnew file mode 100644\n--- /dev/null\n+++ b/new.py\n"
            "@@ -0,0 +1,2 @@\n+print('one')\n+print('two')\n"
            "diff --git a/old.py b/old.py\n--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-old\n"
            "\\ No newline at end of file\n")
    result = review_patch(text)
    assert len(result["files"]) == 2 and result["added"] == 2 and result["removed"] == 1
    assert not result["warnings"]
    assert result["files"][1]["hunks"][0]["lines"][-1]["kind"] == "note"


def test_malformed_and_binary_diffs_remain_explicitly_unvalidated():
    result = review_patch(PATCH.replace("@@ -4,4 +4,4 @@", "@@ -4,9 +4,9 @@"))
    assert any("counts do not match" in item for item in result["warnings"])
    binary = review_patch("diff --git a/a.png b/a.png\nBinary files a/a.png and b/a.png differ\n")
    assert any("Binary" in item for item in binary["warnings"])
    assert review_patch("")["has_patch"] is False


def make_client(tmp_path):
    runner = StaticRunner("passed", "2 passed")
    app = create_app(tmp_path, runner=runner, model_client=FakeModelClient(), start_workers=False)
    return TestClient(app), runner


def test_review_is_read_only_and_keeps_original_revision_for_apply(tmp_path):
    client, runner = make_client(tmp_path)
    case_id = create_web_case(client)
    cases = client.app.state.cases
    revision = cases.workspace_revision(case_id)
    calls = len(runner.calls)
    preview = client.post(f"/app/cases/{case_id}/review", data={"patch": PATCH, "base_revision": revision})
    assert preview.status_code == 200 and "Check and apply reviewed patch" in preview.text
    assert patch_sha256(PATCH) in preview.text and revision in preview.text
    assert cases.workspace_revision(case_id) == revision and len(runner.calls) == calls
    (cases.workspace(case_id) / "README.md").write_text("# changed\n", encoding="utf-8")
    stale = client.post(f"/app/cases/{case_id}/review", data={"patch": PATCH, "base_revision": revision})
    assert "Workspace changed" in stale.text and "Check and apply reviewed patch" not in stale.text
    assert revision != cases.workspace_revision(case_id)
    assert not client.app.state.store.list_attempts(case_id)


def test_review_escapes_source_and_refuses_oversized_input(tmp_path):
    client, _ = make_client(tmp_path)
    case_id = create_web_case(client)
    malicious = PATCH.replace("return 499", "return '<script>alert(1)</script>'")
    page = client.post(f"/app/cases/{case_id}/review", data={"patch": malicious})
    assert '<script>alert(1)</script>' not in page.text and "&lt;script&gt;" in page.text
    assert client.post(f"/app/cases/{case_id}/review", data={"patch": "x" * 60_001}).status_code == 422


def test_attempt_record_and_patch_download_survive_reset_and_check_case_ownership(tmp_path):
    client, runner = make_client(tmp_path)
    case_id = create_web_case(client)
    cases = client.app.state.cases
    response = client.post(f"/app/cases/{case_id}/apply", data={
        "patch": PATCH, "base_revision": cases.workspace_revision(case_id)}, follow_redirects=False)
    assert response.status_code == 303
    attempt = client.app.state.store.list_attempts(case_id)[0]
    path = f"/app/cases/{case_id}/attempts/{attempt['id']}"
    calls = len(runner.calls)
    assert "This attempt" in client.get(path).text
    download = client.get(path + "/patch.diff")
    assert download.status_code == 200 and "attachment" in download.headers["content-disposition"]
    assert download.text == attempt["patch_text"]
    assert patch_sha256(download.text) in client.get(path).text
    assert len(runner.calls) == calls
    client.post(f"/app/cases/{case_id}/reset")
    assert "Verified" in client.get(path).text
    other_id = create_web_case(client)
    assert client.get(f"/app/cases/{other_id}/attempts/{attempt['id']}").status_code == 404
    assert client.get(f"/app/cases/{other_id}/attempts/{attempt['id']}/patch.diff").status_code == 404
    assert client.get("/app/cases/missing/review").status_code == 404


def test_task_review_cannot_borrow_a_draft_from_another_case(tmp_path):
    client, _ = make_client(tmp_path)
    first_id = create_web_case(client)
    second_id = create_web_case(client)
    client.post("/app/settings/ai", data={"base_url": "https://api.example.com/v1",
                "model": "fake-model", "api_key": "synthetic-key"})
    preview = client.post(f"/app/cases/{first_id}/assistant/preview", data={
        "goal": "Fix the boundary", "files": ["cart.py", "test_cart.py"]}, follow_redirects=False)
    task_id = preview.headers["location"].rsplit("/", 1)[-1]
    assert client.get(f"/app/cases/{second_id}/review", params={"task_id": task_id}).status_code == 404
