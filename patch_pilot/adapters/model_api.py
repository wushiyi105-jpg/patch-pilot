"""OpenAI-compatible chat completions over the standard-library HTTP stack."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request

from patch_pilot.domain.errors import ModelFailure

MAX_RESPONSE = 2_000_000


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects so a bearer token cannot be replayed to an unconfirmed host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


class OpenAICompatibleClient:
    def __init__(self, timeout: int = 45) -> None:
        self.timeout = timeout
        self.opener = urllib.request.build_opener(_NoRedirect())

    @staticmethod
    def endpoint(base_url: str) -> str:
        base = base_url.rstrip("/")
        return f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"

    def complete(self, base_url: str, api_key: str, model: str, messages: list[dict]) -> str:
        body = json.dumps(
            {"model": model, "messages": messages, "temperature": 0},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint(base_url),
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE + 1)
        except urllib.error.HTTPError as exc:
            detail = exc.read(600).decode("utf-8", "replace").strip()
            category = (
                "auth"
                if exc.code in (401, 403)
                else "rate_limit"
                if exc.code == 429
                else "redirect"
                if 300 <= exc.code < 400
                else "http"
            )
            raise ModelFailure(f"Model endpoint returned HTTP {exc.code}: {detail or exc.reason}", category=category) from exc
        except urllib.error.URLError as exc:
            raise ModelFailure(f"Cannot reach the model endpoint: {exc.reason}", category="network") from exc
        except (TimeoutError, socket.timeout) as exc:
            raise ModelFailure("Model request timed out", category="timeout") from exc
        if len(raw) > MAX_RESPONSE:
            raise ModelFailure("Model response exceeded 2 MB", category="too_large")
        try:
            payload = json.loads(raw.decode("utf-8"))
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelFailure("Model response is not OpenAI-compatible chat/completions JSON", category="schema") from exc
        if not isinstance(content, str) or not content.strip():
            raise ModelFailure("Model returned an empty message", category="empty")
        return content


class FakeModelClient:
    """Deterministic CI client with two observable branches."""

    def __init__(self) -> None:
        self.calls: list[list[dict]] = []

    def complete(self, base_url: str, api_key: str, model: str, messages: list[dict]) -> str:
        self.calls.append(messages)
        joined = "\n".join(str(m.get("content", "")) for m in messages)
        if "TOOL_OBSERVATION" not in joined:
            return json.dumps(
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
        if "MISSING_FILE" in joined:
            return json.dumps(
                {
                    "judgment": {
                        "root_cause": "The requested evidence file is absent.",
                        "severity": "low",
                        "confidence": 0.4,
                        "evidence": [],
                    },
                    "explanation": "The workspace does not contain the requested file, so the draft is withheld.",
                    "patch": "",
                    "tool_request": None,
                    "next_action": "Ask the user to import the missing test file.",
                    "needs_review": True,
                }
            )
        return json.dumps(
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
                "patch": (
                    "diff --git a/cart.py b/cart.py\n"
                    "index 1111111..2222222 100644\n"
                    "--- a/cart.py\n"
                    "+++ b/cart.py\n"
                    "@@ -4,4 +4,4 @@\n"
                    " def shipping_fee(subtotal_cents: int) -> int:\n"
                    "-    if subtotal_cents > 5000:\n"
                    "+    if subtotal_cents >= 5000:\n"
                    "         return 0\n"
                    "     return 499\n"
                ),
                "tool_request": None,
                "next_action": "The diff is ready for local check and user review.",
            }
        )
