"""Deterministic synthetic model endpoint used by CI tests and Playwright evidence.

This is a real HTTP server. The product talks to it through OpenAICompatibleClient; no
in-process fake-model branch is enabled in the browser evidence run.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

PATCH = (
    "diff --git a/cart.py b/cart.py\n"
    "--- a/cart.py\n"
    "+++ b/cart.py\n"
    "@@ -4,4 +4,4 @@\n"
    " def shipping_fee(subtotal_cents: int) -> int:\n"
    "-    if subtotal_cents > 5000:\n"
    "+    if subtotal_cents >= 5000:\n"
    "         return 0\n"
    "     return 499\n"
)


def response_for(messages: list[dict[str, Any]]) -> dict[str, Any]:
    joined = "\n".join(str(item.get("content", "")) for item in messages)
    if "Reply with the single word OK." in joined:
        return {"choices": [{"message": {"content": "OK"}}]}
    if "TOOL_OBSERVATION" not in joined:
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "judgment": {
                                    "root_cause": "The threshold comparison skips the exact boundary.",
                                    "severity": "medium",
                                    "confidence": 0.93,
                                    "evidence": [
                                        {"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}
                                    ],
                                },
                                "explanation": "The free-shipping branch starts above the threshold instead of at it.",
                                "patch": "",
                                "tool_request": {"name": "read_file", "arguments": {"path": "test_cart.py"}},
                                "next_action": "Read the boundary test before writing the diff.",
                            }
                        )
                    }
                }
            ]
        }
    return {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "judgment": {
                                "root_cause": "The threshold comparison skips the exact boundary.",
                                "severity": "medium",
                                "confidence": 0.95,
                                "evidence": [
                                    {"path": "cart.py", "line": 5, "quote": "if subtotal_cents > 5000:"}
                                ],
                            },
                            "explanation": "Change the comparison so the free-shipping threshold includes 5000 cents.",
                            "patch": PATCH,
                            "tool_request": None,
                            "next_action": "The diff is ready for review.",
                        }
                    )
                }
            }
        ]
    }


class State:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.redirect_target_hits: list[str] = []


class Handler(BaseHTTPRequestHandler):
    state: State

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        self.state.requests.append(
            {
                "path": path,
                "authorization": self.headers.get("Authorization", ""),
                "body": raw.decode("utf-8", "replace"),
            }
        )
        if path.startswith("/redirect/"):
            self.send_response(302)
            self.send_header("Location", f"http://{self.headers.get('Host')}/target")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/target":
            self.state.redirect_target_hits.append(self.headers.get("Authorization", ""))
            self._send(200, json.dumps({"choices": [{"message": {"content": "redirected"}}]}).encode())
            return
        if path.startswith("/auth/"):
            self._send(401, b'{"error":"unauthorized"}')
            return
        if path.startswith("/forbidden/"):
            self._send(403, b'{"error":"forbidden"}')
            return
        if path.startswith("/timeout/"):
            time.sleep(2)
            self._send(200, json.dumps({"choices": [{"message": {"content": "late"}}]}).encode())
            return
        if path.startswith("/badjson/"):
            self._send(200, b"not-json")
            return
        if path.startswith("/empty/"):
            self._send(200, json.dumps({"choices": [{"message": {"content": ""}}]}).encode())
            return
        try:
            payload = json.loads(raw.decode("utf-8"))
            messages = payload.get("messages", [])
            if not isinstance(messages, list):
                raise ValueError("messages")
        except (ValueError, UnicodeDecodeError):
            self._send(400, b'{"error":"bad request"}')
            return
        self._send(200, json.dumps(response_for(messages), ensure_ascii=False).encode("utf-8"))


def start_server(port: int = 0) -> tuple[ThreadingHTTPServer, threading.Thread, State]:
    state = State()

    class BoundHandler(Handler):
        pass

    BoundHandler.state = state
    server = ThreadingHTTPServer(("127.0.0.1", port), BoundHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, state


def main() -> int:
    server, _, _ = start_server(8780)
    try:
        print("synthetic model on http://127.0.0.1:8780/v1", flush=True)
        while True:
            time.sleep(3600)
    finally:
        server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
