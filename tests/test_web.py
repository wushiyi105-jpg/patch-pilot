from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from patch_pilot.adapters.model_api import FakeModelClient
from patch_pilot.iface.web import create_app
from tests.conftest import StaticRunner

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


def make_client(tmp_path: Path) -> TestClient:
    app = create_app(tmp_path, runner=StaticRunner("passed", "2 passed"), model_client=FakeModelClient(), start_workers=False)
    return TestClient(app)


def create_web_case(client: TestClient) -> str:
    response = client.post(
        "/app/cases/new",
        data={"mode": "sample", "title": "Web case"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return response.headers["location"].split("/")[-1]


def test_landing_and_empty_queue(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/health").json()["status"] == "ok"
    landing = client.get("/")
    assert landing.status_code == 200
    assert "See the failure" in landing.text
    queue = client.get("/app", follow_redirects=False)
    assert queue.status_code == 303
    assert queue.headers["location"] == "/app/cases/new"


def test_case_bench_and_export(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    case_id = create_web_case(client)
    bench = client.get(f"/app/cases/{case_id}")
    assert bench.status_code == 200
    assert "Failure log" in bench.text
    assert "Working-tree diff" in bench.text
    run = client.post(f"/app/cases/{case_id}/run", follow_redirects=False)
    assert run.status_code == 303
    base_revision = client.app.state.cases.workspace_revision(case_id)
    applied = client.post(
        f"/app/cases/{case_id}/apply",
        data={"patch": PATCH, "base_revision": base_revision},
        follow_redirects=False,
    )
    assert applied.status_code == 303
    after = client.get(f"/app/cases/{case_id}")
    assert "Verified" in after.text
    exported = client.get(f"/app/cases/{case_id}/export?format=markdown")
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith("text/markdown")
    assert "Patch Pilot record" in exported.text
    exported_json = client.get(f"/app/cases/{case_id}/export?format=json")
    assert exported_json.status_code == 200
    assert exported_json.json()["case"]["id"] == case_id


def test_manual_apply_requires_current_revision(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    case_id = create_web_case(client)
    original_revision = client.app.state.cases.workspace_revision(case_id)
    missing = client.post(
        f"/app/cases/{case_id}/apply",
        data={"patch": PATCH},
        follow_redirects=False,
    )
    assert missing.status_code == 303
    assert "error=" in missing.headers["location"]
    assert "revision" in missing.headers["location"].lower()

    workspace = client.app.state.cases.workspace(case_id)
    (workspace / "README.md").write_text("# changed in another tab\n", encoding="utf-8")
    stale = client.post(
        f"/app/cases/{case_id}/apply",
        data={"patch": PATCH, "base_revision": original_revision},
        follow_redirects=False,
    )
    assert stale.status_code == 303
    assert "error=" in stale.headers["location"]
    assert "if subtotal_cents > 5000" in (workspace / "cart.py").read_text(encoding="utf-8")


def test_ai_preview_confirm_and_task_page(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    case_id = create_web_case(client)
    save = client.post(
        "/app/settings/ai",
        data={"base_url": "https://api.example.com/v1", "model": "fake-model", "api_key": "sk-test-1234"},
        follow_redirects=False,
    )
    assert save.status_code == 303
    page = client.get(f"/app/cases/{case_id}/assistant")
    assert "Draft a patch" in page.text
    assert "fake-model" in page.text
    preview = client.post(
        f"/app/cases/{case_id}/assistant/preview",
        data=[("goal", "Make the boundary test pass."), ("files", "cart.py"), ("files", "test_cart.py")],
        follow_redirects=False,
    )
    assert preview.status_code == 303
    location = preview.headers["location"]
    task_id = location.split("/")[-1]
    task_page = client.get(location)
    assert "Confirm and run" in task_page.text
    confirm = client.post(f"/app/tasks/{task_id}/confirm", follow_redirects=False)
    assert confirm.status_code == 303
    client.app.state.assistant.run_sync(task_id)
    finished = client.get(location)
    assert "Patch draft ready" in finished.text
    api = client.get(f"/api/tasks/{task_id}")
    assert api.json()["status"] == "succeeded"
    assert "subtotal_cents >= 5000" in api.json()["result"]["patch"]


def test_profile_settings_and_help(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/app/me").status_code == 200
    assert client.post("/app/me", data={"display_name": "Pilot One", "role": "Maintainer"}).status_code == 200
    assert client.get("/app/settings").status_code == 200
    assert client.post("/app/settings", data={"export_format": "json"}).status_code == 200
    assert client.get("/help").status_code == 200


def test_unknown_case_is_404(tmp_path: Path) -> None:
    client = make_client(tmp_path)
    assert client.get("/app/cases/case_missing").status_code == 404
    assert client.get("/app/tasks/task_missing").status_code == 404
