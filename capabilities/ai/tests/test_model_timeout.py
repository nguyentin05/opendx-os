# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import socket
from uuid import uuid4

import httpx
import httpx2
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from dxos_ai.config import Settings
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelGateway, ProviderResult
from dxos_ai.models.registry import ModelBinding, ModelPurpose
from dxos_ai.security.processing import ProcessingContext

DSN = "postgresql://user@localhost/timeouts_test"
ENDPOINT = "http://models.internal.example:8000/v1"
PREFIX = "/api/cap/ai/admin"
INTERACTIVE, BACKGROUND = 7.0, 99.0


@pytest.fixture
def limits(monkeypatch):
    configured = Settings(
        database_url=DSN, ai_model_timeout_seconds=INTERACTIVE,
        ai_model_background_timeout_seconds=BACKGROUND,
    )
    monkeypatch.setattr(gateway, "settings", lambda: configured)


def test_defaults_are_unchanged(monkeypatch):
    monkeypatch.delenv("AI_MODEL_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("AI_MODEL_BACKGROUND_TIMEOUT_SECONDS", raising=False)
    defaults = Settings(database_url=DSN)
    assert defaults.ai_model_timeout_seconds == 18.0
    assert defaults.ai_model_background_timeout_seconds == 120.0


def test_environment_sets_both_limits(monkeypatch):
    monkeypatch.setenv("AI_MODEL_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("AI_MODEL_BACKGROUND_TIMEOUT_SECONDS", "150")
    configured = Settings(database_url=DSN)
    assert configured.ai_model_timeout_seconds == 60.0
    assert configured.ai_model_background_timeout_seconds == 150.0


@pytest.mark.parametrize("name, value", [
    *[("AI_MODEL_TIMEOUT_SECONDS", v) for v in ("", "0", "-1", "abc", "nan", "inf", "121")],
    *[("AI_MODEL_BACKGROUND_TIMEOUT_SECONDS", v) for v in ("", "0", "-5", "nan", "181")],
])
def test_invalid_limits_are_refused(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(database_url=DSN)


def wire_response(request):
    if request.url.path.endswith("/rerank"):
        return httpx.Response(200, json={
            "id": "test", "results": [{"index": 0, "relevance_score": 0.9}],
        })
    if request.url.path.endswith("/embeddings"):
        return httpx2.Response(200, json={
            "object": "list", "model": "fake",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.1, 0.2]}],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        })
    return httpx2.Response(200, json={
        "id": "test", "model": "fake",
        "choices": [{
            "index": 0, "finish_reason": "stop",
            "message": {"role": "assistant", "content": "hello"},
        }],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
    })


@pytest.mark.parametrize("purpose, payload", [
    (ModelPurpose.LLM, {"messages": [{"role": "user", "content": "hello"}]}),
    (ModelPurpose.VLM, {"messages": [{"role": "user", "content": "hello"}]}),
    (ModelPurpose.EMBEDDING, {"input": ["hello"]}),
    (ModelPurpose.RERANKER, {"query": "fruit", "documents": ["apple"]}),
])
@pytest.mark.parametrize("background, expected", [(False, INTERACTIVE), (True, BACKGROUND)])
def test_configured_limit_reaches_the_http_request(
    monkeypatch, limits, purpose, payload, background, expected,
):
    sent = []

    def handler(request):
        sent.append(request.extensions["timeout"])
        return wire_response(request)

    class Http2Client(httpx2.Client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx2.MockTransport(handler), **kwargs)

    class HttpClient(httpx.Client):
        def __init__(self, **kwargs):
            super().__init__(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(gateway.httpx2, "Client", Http2Client)
    monkeypatch.setattr(gateway.httpx, "Client", HttpClient)
    monkeypatch.setattr(gateway.socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", 8000)),
    ])
    model = ModelBinding(
        revision=uuid4(), purpose=purpose,
        dimension=2 if purpose == ModelPurpose.EMBEDDING else None, name="fake",
        input_chars=24000, output_tokens=16, endpoint=ENDPOINT, execution="LOCAL",
        protocol="infinity" if purpose == ModelPurpose.RERANKER else "openai",
        api_key_ciphertext=None,
    )
    token = gateway.background_call.set(background)
    try:
        gateway.invoke(model, payload, lambda: None)
    finally:
        gateway.background_call.reset(token)
    assert sent == [{"connect": expected, "read": expected, "write": expected, "pool": expected}]


def add_model(client, auth, purpose):
    provider = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": str(uuid4()), "endpoint": f"https://timeout-{uuid4()}.test.invalid/v1",
        "execution": "HOSTED",
        "protocol": "infinity" if purpose == ModelPurpose.RERANKER else "openai",
    })
    assert provider.status_code == 201, provider.text
    model = client.post(f"{PREFIX}/models", headers=auth, json={
        "provider_id": provider.json()["id"], "purpose": purpose, "name": "fake",
        "dimension": 2 if purpose == ModelPurpose.EMBEDDING else None,
    })
    assert model.status_code == 201, model.text
    return model.json()["revision"]


def recording_invoke(seen):
    def invoke(model, payload, before_send):
        before_send()
        seen.append(gateway.model_timeout())
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)
    return invoke


@pytest.mark.parametrize("purpose, expected", [
    (ModelPurpose.LLM, INTERACTIVE),
    (ModelPurpose.RERANKER, INTERACTIVE),
    (ModelPurpose.EMBEDDING, BACKGROUND),
    (ModelPurpose.VLM, BACKGROUND),
])
def test_probe_uses_the_limit_of_its_purpose(
    client, actors, monkeypatch, limits, purpose, expected,
):
    auth = client.actor_headers(actors["admin"])
    revision = add_model(client, auth, purpose)
    seen = []
    monkeypatch.setattr(gateway, "invoke", recording_invoke(seen))
    response = client.post(f"{PREFIX}/models/{purpose}/{revision}/probe", headers=auth)
    assert response.json() == {"state": "SUCCEEDED"}
    assert seen == [expected]
    assert gateway.model_timeout() == INTERACTIVE


@pytest.fixture
def llm_slot(admin_db):
    with admin_db.begin() as db:
        previous = db.scalar(text("SELECT revision FROM cap_ai.model_slots WHERE purpose='LLM'"))
    yield
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='LLM'"), {
            "rev": previous,
        })


def test_worker_calls_use_the_background_limit(client, actors, monkeypatch, limits, llm_slot):
    auth = client.actor_headers(actors["admin"])
    revision = add_model(client, auth, ModelPurpose.LLM)
    monkeypatch.setattr(gateway, "invoke", recording_invoke([]))
    assert client.post(f"{PREFIX}/models/LLM/{revision}/probe", headers=auth).json() == {
        "state": "SUCCEEDED",
    }
    assert client.put(f"{PREFIX}/slots/LLM", headers=auth, json={
        "revision": revision,
    }).status_code == 204
    seen = []
    monkeypatch.setattr(gateway, "invoke", recording_invoke(seen))
    monkeypatch.setattr(gateway, "may_process", lambda *args: True)

    ModelGateway().generate([], ProcessingContext(actors["user"], str(uuid4())))
    ModelGateway().generate([], ProcessingContext(
        None, str(uuid4()), query=False, ingestion_job_id=uuid4(),
    ))
    assert seen == [INTERACTIVE, BACKGROUND]
    assert gateway.model_timeout() == INTERACTIVE
