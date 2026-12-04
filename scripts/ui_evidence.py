"""Real-browser smoke evidence for the workbench. CI-only fake model, no third-party call."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "ui"
DATA = OUT / "data"
PORT = 8777
BASE = f"http://127.0.0.1:{PORT}"


def wait_for_server() -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{BASE}/health", timeout=1) as response:
                if response.status == 200:
                    return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("server did not become healthy")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PATCH_PILOT_MOCK_MODEL"] = "1"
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
            page.get_by_text("Failure log").first.wait_for()
            page.screenshot(path=str(OUT / "02-case-bench-1280.png"), full_page=True)

            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(OUT / "03-case-bench-390.png"), full_page=True)

            page.goto(f"{BASE}/app/settings/ai", wait_until="networkidle")
            page.locator('input[name="base_url"]').fill("https://api.example.com/v1")
            page.locator('input[name="model"]').fill("ci-fake-model")
            page.locator('input[name="api_key"]').fill("sk-ci-fake-key")
            page.get_by_role("button", name="Save configuration").click()
            page.wait_for_url("**/app/settings/ai")

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.screenshot(path=str(OUT / "06-queue-1280.png"), full_page=True)
            page.set_viewport_size({"width": 768, "height": 1024})
            page.screenshot(path=str(OUT / "06-queue-768.png"), full_page=True)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.locator("a.case-strip").first.click()
            page.wait_for_url("**/app/cases/**")
            case_url = page.url
            page.goto(f"{case_url}/assistant", wait_until="networkidle")
            page.locator('textarea[name="goal"]').fill("Make the boundary test pass without changing the other behaviour.")
            page.get_by_role("button", name="Preview task").click()
            page.wait_for_url("**/app/tasks/**")
            page.get_by_role("button", name="Confirm and run").click()
            page.get_by_text("Patch draft ready").wait_for(timeout=30_000)
            page.screenshot(path=str(OUT / "04-task-result-1280.png"), full_page=True)

            page.set_viewport_size({"width": 360, "height": 800})
            page.screenshot(path=str(OUT / "05-task-result-360.png"), full_page=True)

            page.set_viewport_size({"width": 360, "height": 800})
            page.goto(f"{BASE}/", wait_until="networkidle")
            page.screenshot(path=str(OUT / "07-landing-360.png"), full_page=True)
            browser.close()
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


if __name__ == "__main__":
    raise SystemExit(main())
