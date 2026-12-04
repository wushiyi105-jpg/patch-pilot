from __future__ import annotations

import pytest

from patch_pilot.adapters.model_api import OpenAICompatibleClient
from patch_pilot.domain.errors import ModelFailure
from scripts.synthetic_model_server import start_server


@pytest.fixture
def synthetic_model():
    server, thread, state = start_server()
    port = server.server_address[1]
    try:
        yield f"http://127.0.0.1:{port}", state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_production_http_adapter_returns_the_patch(synthetic_model) -> None:
    base, state = synthetic_model
    client = OpenAICompatibleClient(timeout=5)
    first = client.complete(base + "/v1", "sk-test", "synthetic", [{"role": "user", "content": "repair"}])
    assert '"tool_request"' in first
    second = client.complete(
        base + "/v1", "sk-test", "synthetic", [{"role": "user", "content": "TOOL_OBSERVATION\nread"}]
    )
    assert "subtotal_cents >= 5000" in second
    assert state.requests[-1]["authorization"] == "Bearer sk-test"


@pytest.mark.parametrize("prefix,category", [("auth", "auth"), ("forbidden", "auth")])
def test_auth_errors_are_classified(synthetic_model, prefix: str, category: str) -> None:
    base, _ = synthetic_model
    with pytest.raises(ModelFailure) as caught:
        OpenAICompatibleClient(timeout=5).complete(base + "/" + prefix, "sk-test", "m", [])
    assert caught.value.category == category


def test_timeout_category(synthetic_model) -> None:
    base, _ = synthetic_model
    with pytest.raises(ModelFailure) as caught:
        OpenAICompatibleClient(timeout=1).complete(base + "/timeout", "sk-test", "m", [])
    assert caught.value.category == "timeout"


def test_bad_json_and_empty_content_are_rejected(synthetic_model) -> None:
    base, _ = synthetic_model
    client = OpenAICompatibleClient(timeout=5)
    with pytest.raises(ModelFailure) as bad_json:
        client.complete(base + "/badjson", "sk-test", "m", [])
    assert bad_json.value.category == "schema"
    with pytest.raises(ModelFailure) as empty:
        client.complete(base + "/empty", "sk-test", "m", [])
    assert empty.value.category == "empty"


def test_redirect_is_refused_without_sending_the_key_to_target(synthetic_model) -> None:
    base, state = synthetic_model
    with pytest.raises(ModelFailure) as caught:
        OpenAICompatibleClient(timeout=5).complete(base + "/redirect", "sk-secret", "m", [])
    assert caught.value.category == "redirect"
    assert state.redirect_target_hits == []
