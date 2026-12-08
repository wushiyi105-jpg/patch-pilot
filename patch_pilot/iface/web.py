"""FastAPI workbench for Patch Pilot."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from patch_pilot.adapters.crypto import SecretBox
from patch_pilot.adapters.db import Store
from patch_pilot.adapters.model_api import FakeModelClient, OpenAICompatibleClient
from patch_pilot.adapters.runner import FIXED_COMMAND, PytestRunner
from patch_pilot.app.assistant import AssistantService
from patch_pilot.app.cases import CaseService
from patch_pilot.domain.errors import PatchPilotError, ValidationError
from patch_pilot.domain.rules import host_of, list_text_files, now_iso, summarize_pytest
from patch_pilot.domain.review import review_patch
from patch_pilot.paths import STATIC_DIR, TEMPLATES_DIR, db_path, resolve_data_dir, secret_key_path

STATUS_LABELS = {
    "red": "Red",
    "verified": "Verified",
    "ready": "Ready",
    "awaiting_confirmation": "Awaiting confirmation",
    "queued": "Queued",
    "running": "Running",
    "succeeded": "Succeeded",
    "partial": "Partial result",
    "failed": "Failed",
    "cancelled": "Cancelled",
    "interrupted": "Interrupted",
    "check_failed": "Patch check failed",
    "apply_failed": "Apply failed",
}


def _status_label(value: str | None) -> str:
    return STATUS_LABELS.get(value or "", (value or "Unknown").replace("_", " ").title())


def _short_dt(value: str | None) -> str:
    if not value:
        return "—"
    return value.replace("T", " ")[:16]


def _status_class(value: str | None) -> str:
    return {
        "verified": "ok",
        "succeeded": "ok",
        "red": "bad",
        "failed": "bad",
        "check_failed": "warn",
        "apply_failed": "warn",
        "partial": "warn",
        "running": "live",
        "queued": "live",
        "awaiting_confirmation": "warn",
        "cancelled": "muted",
        "interrupted": "warn",
    }.get(value or "", "muted")


def create_app(
    data_dir: str | Path | None = None,
    *,
    model_client: Any | None = None,
    runner: Any | None = None,
    start_workers: bool = True,
) -> FastAPI:
    root = resolve_data_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / "cases").mkdir(parents=True, exist_ok=True)
    store = Store(db_path(root))
    store.init()
    secrets = SecretBox(secret_key_path(root))
    cases = CaseService(store, root, runner or PytestRunner())
    if model_client is None:
        model_client = FakeModelClient() if os.environ.get("PATCH_PILOT_MOCK_MODEL") == "1" else OpenAICompatibleClient()
    assistant = AssistantService(store, cases, secrets, model_client, start_workers=start_workers)

    app = FastAPI(title="Patch Pilot", version="0.2.1")
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["status_label"] = _status_label
    templates.env.filters["status_class"] = _status_class
    templates.env.filters["short_dt"] = _short_dt
    templates.env.filters["pytest_summary"] = summarize_pytest
    app.state.store = store
    app.state.cases = cases
    app.state.assistant = assistant
    app.state.data_dir = root
    app.state.secrets = secrets

    def context(request: Request, **values: Any) -> dict[str, Any]:
        settings = store.get_settings()
        config = store.get_ai_config()
        return {
            "request": request,
            "settings": settings,
            "stats": store.stats(),
            "cases": store.list_cases(limit=12),
            "ai_config": config,
            "ai_ready": bool(config),
            "test_command": FIXED_COMMAND,
            **values,
        }

    def render(request: Request, name: str, status_code: int = 200, **values: Any) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request, name=name, context=context(request, **values), status_code=status_code
        )

    @app.get("/health")
    def health() -> JSONResponse:
        return JSONResponse({"status": "ok", "cases": store.stats()["cases"], "version": "0.2.1"})

    @app.get("/", response_class=HTMLResponse)
    def landing(request: Request):
        latest = store.list_cases(limit=1)
        return render(request, "landing.html", latest=latest[0] if latest else None)

    @app.get("/app", response_class=HTMLResponse)
    def dashboard(request: Request):
        if not store.list_cases(limit=1):
            return RedirectResponse("/app/cases/new", status_code=303)
        return render(request, "app.html")

    @app.get("/app/cases/new", response_class=HTMLResponse)
    def new_case(request: Request, error: str = ""):
        return render(request, "new_case.html", error=error, mode="sample")

    @app.post("/app/cases/new", response_class=HTMLResponse)
    async def create_case(request: Request):
        form = await request.form()
        mode = str(form.get("mode", "sample"))
        title = str(form.get("title", ""))
        source_path = str(form.get("source_path", ""))
        try:
            if mode == "folder":
                if str(form.get("confirm_copy", "")) != "yes":
                    raise ValidationError("Confirm that the folder will be copied into the private workspace")
                case = cases.import_folder(source_path, title)
            else:
                case = cases.create_sample(title)
        except PatchPilotError as exc:
            return render(request, "new_case.html", status_code=400, error=str(exc), mode=mode, title=title, source_path=source_path)
        store.save_settings({"last_case_id": case["id"]}, now_iso())
        return RedirectResponse(f"/app/cases/{case['id']}", status_code=303)

    @app.get("/app/cases/{case_id}", response_class=HTMLResponse)
    def case_detail(request: Request, case_id: str):
        case = store.get_case(case_id)
        if not case:
            return render(request, "not_found.html", status_code=404, message="Case not found")
        return render(
            request,
            "case_detail.html",
            case=case,
            diff=cases.diff(case_id),
            attempts=store.list_attempts(case_id),
            tasks=store.list_tasks(case_id),
            active_task=store.active_task(case_id),
            files=list_text_files(cases.workspace(case_id)),
            file_count=cases.file_count(case_id),
            workspace_revision=cases.workspace_revision(case_id),
        )

    def patch_review_page(request: Request, case: dict, patch: str, base_revision: str = ""):
        stale = bool(base_revision and base_revision != cases.workspace_revision(case["id"]))
        return render(request, "review.html", case=case, patch=patch, review=review_patch(patch),
                      base_revision=base_revision, stale=stale, can_apply=bool(base_revision and patch.strip() and not stale))

    @app.get("/app/cases/{case_id}/review", response_class=HTMLResponse)
    def review_page(request: Request, case_id: str, task_id: str = ""):
        case = store.get_case(case_id)
        if not case:
            return render(request, "not_found.html", status_code=404, message="Case not found")
        if task_id:
            task = store.get_task(task_id)
            if not task or task["case_id"] != case_id:
                return render(request, "not_found.html", status_code=404, message="Task not found in this case")
            result = task.get("result") or {}
            return patch_review_page(request, case, result.get("patch", ""), result.get("base_revision", ""))
        return patch_review_page(request, case, case.get("patch_text", ""))

    @app.post("/app/cases/{case_id}/review", response_class=HTMLResponse)
    async def preview_patch_review(request: Request, case_id: str):
        case = store.get_case(case_id)
        if not case:
            return render(request, "not_found.html", status_code=404, message="Case not found")
        form = await request.form()
        patch = str(form.get("patch", ""))
        if len(patch.encode("utf-8")) > 60_000:
            return render(request, "not_found.html", status_code=422, message="Patch exceeds the 60 KB review budget")
        return patch_review_page(request, case, patch, str(form.get("base_revision", "")))

    @app.get("/app/cases/{case_id}/attempts/{attempt_id}", response_class=HTMLResponse)
    def attempt_page(request: Request, case_id: str, attempt_id: str):
        case = store.get_case(case_id)
        attempt = store.get_attempt(attempt_id)
        if not case or not attempt or attempt["case_id"] != case_id:
            return render(request, "not_found.html", status_code=404, message="Attempt not found in this case")
        return render(request, "attempt.html", case=case, attempt=attempt, review=review_patch(attempt["patch_text"]))

    @app.get("/app/cases/{case_id}/attempts/{attempt_id}/patch.diff")
    def attempt_patch(case_id: str, attempt_id: str):
        attempt = store.get_attempt(attempt_id)
        if not store.get_case(case_id) or not attempt or attempt["case_id"] != case_id:
            return Response("Attempt not found in this case", status_code=404)
        return Response(attempt["patch_text"], media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="patch-{attempt_id}.diff"'})

    @app.post("/app/cases/{case_id}/run")
    def run_case(case_id: str):
        try:
            cases.run(case_id)
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/cases/{case_id}?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/cases/{case_id}", status_code=303)

    @app.post("/app/cases/{case_id}/apply")
    async def apply_patch(request: Request, case_id: str):
        form = await request.form()
        patch_text = str(form.get("patch", ""))
        base_revision = str(form.get("base_revision", "")).strip() or ""
        patch_hash = str(form.get("patch_hash", "")).strip() or None
        try:
            attempt = cases.apply_patch(
                case_id,
                patch_text,
                expected_revision=base_revision,
                expected_patch_hash=patch_hash,
            )
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/cases/{case_id}?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/cases/{case_id}?attempt={attempt['id']}", status_code=303)

    @app.post("/app/cases/{case_id}/reset")
    def reset_case(case_id: str):
        try:
            cases.reset(case_id)
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/cases/{case_id}?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/cases/{case_id}", status_code=303)

    @app.get("/app/cases/{case_id}/export")
    def export_case(case_id: str, format: str | None = None):
        case = store.get_case(case_id)
        if not case:
            return Response("Case not found", status_code=404)
        chosen = (format or store.get_settings().get("export_format", "markdown")).lower()
        if chosen == "json":
            return Response(
                json.dumps(cases.export_payload(case_id), ensure_ascii=False, indent=2),
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{cases.export_filename(case_id, "json")}"'},
            )
        return Response(
            cases.export_markdown(case_id),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{cases.export_filename(case_id, "md")}"'},
        )

    @app.get("/app/cases/{case_id}/assistant", response_class=HTMLResponse)
    def assistant_page(request: Request, case_id: str, continued_from: str = ""):
        case = store.get_case(case_id)
        if not case:
            return render(request, "not_found.html", status_code=404, message="Case not found")
        return render(
            request,
            "assistant.html",
            case=case,
            files=list_text_files(cases.workspace(case_id)),
            default_files=[file for file in list_text_files(cases.workspace(case_id)) if file.endswith(".py")][:4],
            tasks=store.list_tasks(case_id),
            active_task=store.active_task(case_id),
            continued_from=continued_from[:80],
        )

    @app.post("/app/cases/{case_id}/assistant/preview")
    async def assistant_preview(request: Request, case_id: str):
        form = await request.form()
        goal = str(form.get("goal", ""))
        files = [str(item) for item in form.getlist("files")]
        continued_from = str(form.get("continued_from", ""))
        try:
            task = assistant.preview(case_id, goal, files, continued_from=continued_from)
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/cases/{case_id}/assistant?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/tasks/{task['id']}", status_code=303)

    @app.get("/app/tasks/{task_id}", response_class=HTMLResponse)
    def task_page(request: Request, task_id: str):
        task = store.get_task(task_id)
        if not task:
            return render(request, "not_found.html", status_code=404, message="Task not found")
        return render(request, "task.html", task=task, case=store.get_case(task["case_id"]))

    @app.get("/api/tasks/{task_id}")
    def task_json(task_id: str):
        task = store.get_task(task_id)
        if not task:
            return JSONResponse({"error": "not found"}, status_code=404)
        return JSONResponse(task)

    @app.post("/app/tasks/{task_id}/confirm")
    def confirm_task(task_id: str):
        try:
            assistant.confirm(task_id)
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/tasks/{task_id}?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/tasks/{task_id}", status_code=303)

    @app.post("/app/tasks/{task_id}/cancel")
    def cancel_task(task_id: str):
        try:
            assistant.cancel(task_id)
        except PatchPilotError as exc:
            return RedirectResponse(f"/app/tasks/{task_id}?error={str(exc)}", status_code=303)
        return RedirectResponse(f"/app/tasks/{task_id}", status_code=303)

    @app.get("/app/me", response_class=HTMLResponse)
    def me(request: Request):
        return render(request, "me.html", recent=store.list_cases(limit=6))

    @app.post("/app/me")
    async def save_me(request: Request):
        form = await request.form()
        store.save_settings(
            {"display_name": str(form.get("display_name", ""))[:80], "role": str(form.get("role", ""))[:80]},
            now_iso(),
        )
        return RedirectResponse("/app/me", status_code=303)

    @app.get("/app/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        return render(
            request,
            "settings.html",
            data_dir=str(app.state.data_dir),
            db_size=(db_path(app.state.data_dir).stat().st_size if db_path(app.state.data_dir).exists() else 0),
        )

    @app.post("/app/settings")
    async def save_settings(request: Request):
        form = await request.form()
        export_format = str(form.get("export_format", "markdown"))
        if export_format not in {"markdown", "json"}:
            export_format = "markdown"
        store.save_settings({"export_format": export_format}, now_iso())
        return RedirectResponse("/app/settings", status_code=303)

    @app.get("/app/settings/ai", response_class=HTMLResponse)
    def ai_settings(request: Request, error: str = ""):
        return render(request, "ai_settings.html", error=error)

    @app.post("/app/settings/ai")
    async def save_ai_settings(request: Request):
        form = await request.form()
        base_url = str(form.get("base_url", "")).strip()
        model = str(form.get("model", "")).strip()
        api_key = str(form.get("api_key", "")).strip()
        try:
            host_of(base_url)
            if not model:
                raise ValidationError("Model name is required")
            existing = store.get_ai_config(with_secret=True)
            version = int(store.get_settings().get("ai_config_version", "0")) + 1
            if api_key:
                ciphertext = secrets.encrypt(api_key)
                last4 = api_key[-4:]
            elif existing:
                ciphertext = str(existing["key_ciphertext"])
                last4 = str(existing["key_last4"])
            else:
                raise ValidationError("API key is required for the first save")
            store.save_ai_config(
                base_url=base_url.rstrip("/"),
                model=model,
                key_ciphertext=ciphertext,
                key_last4=last4,
                version=version,
                now=now_iso(),
            )
            store.save_settings({"ai_config_version": str(version)}, now_iso())
        except PatchPilotError as exc:
            return render(request, "ai_settings.html", status_code=400, error=str(exc))
        return RedirectResponse("/app/settings/ai", status_code=303)

    @app.post("/app/settings/ai/delete")
    def delete_ai_settings():
        store.delete_ai_config()
        return RedirectResponse("/app/settings/ai", status_code=303)

    @app.post("/app/settings/ai/test")
    def test_ai_settings():
        config = store.get_ai_config(with_secret=True)
        if not config:
            return RedirectResponse("/app/settings/ai?error=Save%20a%20configuration%20first", status_code=303)
        try:
            key = secrets.decrypt(str(config["key_ciphertext"]))
            reply = (model_client).complete(
                config["base_url"],
                key,
                config["model"],
                [{"role": "user", "content": "Reply with the single word OK."}],
            )
            if not reply.strip():
                raise ValidationError("The endpoint returned an empty reply")
        except Exception as exc:
            return RedirectResponse(
                f"/app/settings/ai?error={str(exc)[:300]}", status_code=303
            )
        return RedirectResponse("/app/settings/ai?verified=1", status_code=303)

    @app.get("/help", response_class=HTMLResponse)
    def help_page(request: Request):
        return render(request, "help.html")

    return app


def main() -> None:
    import uvicorn

    host = os.environ.get("PATCH_PILOT_HOST", "127.0.0.1")
    port = int(os.environ.get("PATCH_PILOT_PORT", "8765"))
    uvicorn.run(create_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()

