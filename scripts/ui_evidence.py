"""Real browser evidence for the complete red-to-green loop.

The app talks to a real local HTTP synthetic model through OpenAICompatibleClient. The
PATCH_PILOT_MOCK_MODEL branch is deliberately not enabled. No third-party request and
no real key are used.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright
from synthetic_model_server import start_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "ui"
DATA = OUT / "data"
PORT = 8777
BASE = f"http://127.0.0.1:{PORT}"


def wait_for_server() -> None:
    for _ in range(80):
        try:
            with urllib.request.urlopen(f"{BASE}/health", timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not become healthy")


def remove_evidence_tree(path: Path) -> None:
    if not path.exists():
        return
    for item in path.rglob("*"):
        try:
            os.chmod(item, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
    shutil.rmtree(path, ignore_errors=True)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    remove_evidence_tree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    model_server, _, model_state = start_server()
    model_port = model_server.server_address[1]
    env = os.environ.copy()
    env.pop("PATCH_PILOT_MOCK_MODEL", None)
    server = subprocess.Popen(
        [sys.executable, "-m", "patch_pilot", "serve", "--data-dir", str(DATA), "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for_server()
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(f"{BASE}/", wait_until="networkidle")
            page.screenshot(path=str(OUT / "01-landing-1280.png"), full_page=True)

            page.get_by_role("link", name="Open a repair case").click()
            page.locator('input[name="title"]').fill("Threshold bug in a shipping fee")
            page.get_by_role("button", name="Copy case and run tests").click()
            page.wait_for_url("**/app/cases/**")
            case_url = page.url.split("?")[0]
            page.get_by_text("Failure log").first.wait_for()
            page.screenshot(path=str(OUT / "02-case-bench-1280.png"), full_page=True)
            page.set_viewport_size({"width": 768, "height": 1024})
            page.screenshot(path=str(OUT / "03-case-bench-768.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(OUT / "04-case-bench-390.png"), full_page=True)

            page.goto(f"{BASE}/app/settings/ai", wait_until="networkidle")
            page.locator('input[name="base_url"]').fill(f"http://127.0.0.1:{model_port}/v1")
            page.locator('input[name="model"]').fill("ci-http-model")
            page.locator('input[name="api_key"]').fill("sk-ci-http-key")
            page.get_by_role("button", name="Save configuration").click()
            page.wait_for_url("**/app/settings/ai")

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.locator("a.case-strip").first.click()
            page.wait_for_url("**/app/cases/**")
            case_url = page.url.split("?")[0]
            page.goto(f"{case_url}/assistant", wait_until="networkidle")
            page.locator('textarea[name="goal"]').fill(
                "Make the boundary test pass without changing the other behaviour."
            )
            page.get_by_role("button", name="Preview task").click()
            page.wait_for_url("**/app/tasks/**")
            task_id = page.url.rstrip("/").split("/")[-1]
            assert model_state.requests == [], "preview must not send a model request"
            before = page.request.get(f"{case_url}/export?format=json").json()
            assert before["case"]["status"] == "red"
            assert "no working-tree changes" in before["diff"]
            page.get_by_role("button", name="Confirm and run").click()
            page.get_by_text("Patch draft ready").wait_for(timeout=45_000)
            assert len(model_state.requests) >= 2
            page.screenshot(path=str(OUT / "05-task-result-1280.png"), full_page=True)
            page.set_viewport_size({"width": 768, "height": 1024})
            page.screenshot(path=str(OUT / "06-task-result-768.png"), full_page=True)
            page.set_viewport_size({"width": 360, "height": 800})
            page.screenshot(path=str(OUT / "07-task-result-360.png"), full_page=True)

            page.set_viewport_size({"width": 1280, "height": 900})
            task_url = page.url
            before_review = page.request.get(f"{case_url}/export?format=json").json()
            calls_before_review = len(model_state.requests)
            focus_checks = []
            page.get_by_role("link", name="Review changes by file").click()
            page.get_by_role("button", name="Check and apply reviewed patch").wait_for()
            assert page.locator(".diff-added").count() >= 1
            for width in (1280, 768, 390, 360):
                page.set_viewport_size({"width": width, "height": 900})
                overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
                focus_checks.append({"page": "review", "width": width, "overflow": overflow})
                assert not overflow
                page.screenshot(path=str(OUT / f"focus-review-{width}.png"), full_page=True)
            after_review = page.request.get(f"{case_url}/export?format=json").json()
            review_read_only = (before_review["case"] == after_review["case"]
                                and before_review["attempts"] == after_review["attempts"]
                                and before_review["diff"] == after_review["diff"]
                                and calls_before_review == len(model_state.requests))
            assert review_read_only
            page.goto(task_url, wait_until="networkidle")
            page.set_viewport_size({"width": 1280, "height": 900})
            page.get_by_role("button", name="Check and apply this patch").click()
            page.wait_for_url("**/app/cases/**")
            page.get_by_text("Verified").first.wait_for(timeout=45_000)
            page.screenshot(path=str(OUT / "08-case-verified-1280.png"), full_page=True)
            page.set_viewport_size({"width": 768, "height": 1024})
            page.screenshot(path=str(OUT / "09-case-verified-768.png"), full_page=True)
            page.set_viewport_size({"width": 360, "height": 800})
            page.screenshot(path=str(OUT / "10-case-verified-360.png"), full_page=True)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(case_url, wait_until="networkidle")
            with page.expect_download() as download_info:
                page.get_by_role("link", name="Export Markdown record →", exact=True).click()
            download_info.value.save_as(str(OUT / "case-record.md"))
            response = page.request.get(f"{case_url}/export?format=json")
            assert response.ok
            record = response.json()
            assert record["case"]["status"] == "verified"
            assert record["case"]["id"] == case_url.rstrip("/").split("/")[-1]
            assert record["attempts"][0]["status"] == "verified"
            assert record["tasks"][0]["id"] == task_id
            assert record["product_version"]
            assert "2 passed" in record["case"]["last_log"]
            assert "subtotal_cents >= 5000" in record["diff"]
            (OUT / "case-record.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            attempt_id = record["attempts"][0]["id"]
            attempt_url = f"{case_url}/attempts/{attempt_id}"
            page.goto(attempt_url, wait_until="networkidle")
            assert "This attempt" in page.content()
            for width in (1280, 768, 390, 360):
                page.set_viewport_size({"width": width, "height": 900})
                overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
                focus_checks.append({"page": "attempt", "width": width, "overflow": overflow})
                assert not overflow
                page.screenshot(path=str(OUT / f"focus-attempt-{width}.png"), full_page=True)
            patch_download = page.request.get(attempt_url + "/patch.diff")
            assert patch_download.ok
            assert patch_download.text() == record["attempts"][0]["patch_text"]
            patch_bytes = patch_download.body()
            (OUT / "attempt.diff").write_bytes(patch_bytes)
            (OUT / "focus-review-summary.json").write_text(json.dumps({
                "case_id": record["case"]["id"], "attempt_id": attempt_id,
                "status": record["attempts"][0]["status"],
                "download_bytes": len(patch_bytes), "download_sha256": hashlib.sha256(patch_bytes).hexdigest(),
                "viewports": focus_checks,
                "review_is_read_only": review_read_only,
            }, indent=2), encoding="utf-8")
            page.goto(case_url, wait_until="networkidle")
            page.set_viewport_size({"width": 1280, "height": 900})

            page.get_by_role("button", name="Reset workspace").click()
            page.wait_for_url("**/app/cases/**")
            page.locator(".badge", has_text="Red").first.wait_for(timeout=15_000)
            page.screenshot(path=str(OUT / "11-case-reset-1280.png"), full_page=True)
            after_reset = page.request.get(f"{case_url}/export?format=json").json()
            assert after_reset["case"]["status"] == "red"
            assert "no working-tree changes" in after_reset["diff"]
            loop_summary = {
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "case_id": record["case"]["id"],
                "attempt_id": record["attempts"][0]["id"],
                "task_id": task_id,
                "patch_hash": record["tasks"][0]["result"]["patch_hash"],
                "model_requests": len(model_state.requests),
                "redirect_target_hits": len(model_state.redirect_target_hits),
                "verification_status": record["attempts"][0]["status"],
                "reset_status": after_reset["case"]["status"],
                "reset_diff_clean": True,
                "product_version": record["product_version"],
                "export_sha256": {
                    "case-record.md": sha256_file(OUT / "case-record.md"),
                    "case-record.json": sha256_file(OUT / "case-record.json"),
                },
            }
            (OUT / "loop-summary.json").write_text(
                json.dumps(loop_summary, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.screenshot(path=str(OUT / "12-queue-1280.png"), full_page=True)
            page.set_viewport_size({"width": 768, "height": 1024})
            page.screenshot(path=str(OUT / "13-queue-768.png"), full_page=True)
            page.set_viewport_size({"width": 360, "height": 800})
            page.screenshot(path=str(OUT / "14-queue-360.png"), full_page=True)
            page.goto(f"{BASE}/", wait_until="networkidle")
            page.screenshot(path=str(OUT / "15-landing-360.png"), full_page=True)
            browser.close()
        assert len(model_state.requests) >= 2, "the app did not use the real HTTP adapter"
        print(f"model_requests={len(model_state.requests)} redirect_target_hits={len(model_state.redirect_target_hits)}")
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        if server.stdout:
            log = server.stdout.read()
            if log:
                print(log[-4000:])
        model_server.shutdown()
        model_server.server_close()


if __name__ == "__main__":
    raise SystemExit(main())
