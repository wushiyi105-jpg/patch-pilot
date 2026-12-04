"""Command line entry points for local setup, a sample case, and the web bench."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from patch_pilot.adapters.db import Store
from patch_pilot.adapters.runner import PytestRunner
from patch_pilot.app.cases import CaseService
from patch_pilot.paths import db_path, resolve_data_dir


def _build(data_dir: str | None) -> tuple[Path, Store, CaseService]:
    root = resolve_data_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    store = Store(db_path(root))
    store.init()
    return root, store, CaseService(store, root, PytestRunner())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="patch-pilot", description="Patch Pilot local repair bench")
    sub = parser.add_subparsers(dest="command", required=True)

    init_parser = sub.add_parser("init", help="create the database and private data directory")
    init_parser.add_argument("--data-dir", default=None)

    sample_parser = sub.add_parser("sample", help="create the built-in cart case and run its tests")
    sample_parser.add_argument("--data-dir", default=None)
    sample_parser.add_argument("--title", default="Threshold bug in a shipping fee")

    serve_parser = sub.add_parser("serve", help="start the local web workbench")
    serve_parser.add_argument("--data-dir", default=None)
    serve_parser.add_argument("--host", default=os.environ.get("PATCH_PILOT_HOST", "127.0.0.1"))
    serve_parser.add_argument("--port", type=int, default=int(os.environ.get("PATCH_PILOT_PORT", "8765")))

    export_parser = sub.add_parser("export", help="print a case record as Markdown or JSON")
    export_parser.add_argument("case_id")
    export_parser.add_argument("--data-dir", default=None)
    export_parser.add_argument("--format", choices=["markdown", "json"], default="markdown")

    args = parser.parse_args(argv)
    if args.command == "serve":
        import uvicorn

        from patch_pilot.iface.web import create_app

        uvicorn.run(create_app(args.data_dir), host=args.host, port=args.port, log_level="info")
        return 0

    root, store, cases = _build(getattr(args, "data_dir", None))
    if args.command == "init":
        print(json.dumps({"ok": True, "data_dir": str(root), "database": str(db_path(root))}))
        return 0
    if args.command == "sample":
        case = cases.create_sample(args.title)
        print(json.dumps({"ok": True, "case_id": case["id"], "status": case["status"], "url": f"/app/cases/{case['id']}"}))
        return 0
    if args.command == "export":
        payload = cases.export_payload(args.case_id)
        if args.format == "json":
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(cases.export_markdown(args.case_id))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
