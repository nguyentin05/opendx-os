# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.config import settings
from dxos_ai.database import engine
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway, ProviderResult
from dxos_ai.models.registry import ModelPurpose, binding
from dxos_ai.security.processing import ProcessingContext, processing_allowed

PREFIX = "/api/cap/ai/admin"
HOSTED = "https://models.test.invalid/v1"


@pytest.fixture(autouse=True)
def registry(admin_db, monkeypatch):
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
        db.execute(text("DELETE FROM cap_ai.processing_policies"))
    monkeypatch.setenv("AI_MODEL_MASTER_KEY", Fernet.generate_key().decode())
    settings.cache_clear()


def register(client, auth, purpose, *, endpoint=HOSTED, execution="HOSTED", key=None):
    response = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": str(uuid4()),
        "endpoint": endpoint,
        "execution": execution,
        "protocol": "infinity" if purpose == ModelPurpose.RERANKER else "openai",
        "api_key": key,
    })
    assert response.status_code == 201, response.text
    provider = response.json()["id"]
    response = client.post(f"{PREFIX}/models", headers=auth, json={
        "provider_id": provider,
        "purpose": purpose,
        "name": "fake",
        "dimension": 2 if purpose == ModelPurpose.EMBEDDING else None,
    })
    assert response.status_code == 201, response.text
    revision = response.json()["revision"]
    assert client.put(f"{PREFIX}/slots/{purpose}", headers=auth, json={
        "revision": revision,
    }).status_code == 204
    return provider, revision


def policy(client, auth, purpose, revision, data_class="QUERY", decision="ALLOW"):
    result = client.put(f"{PREFIX}/policy", headers=auth, json={
        "revision": revision, "data_class": data_class, "purpose": purpose, "decision": decision,
    })
    assert result.status_code == 200, result.text


def provider_payload(name, endpoint, execution="HOSTED"):
    return {
        "name": name, "endpoint": endpoint, "execution": execution, "protocol": "openai",
    }


def test_provider_registration_without_endpoint_env(client, actors, monkeypatch):
    for name in ("AI_HOSTED_MODEL_ENDPOINTS", "AI_LOCAL_MODEL_ENDPOINTS"):
        monkeypatch.delenv(name, raising=False)
    settings.cache_clear()
    auth = client.actor_headers(actors["admin"])
    endpoints = {
        "HOSTED": "https://new-hosted.test.invalid/v1",
        "LOCAL": "http://new-local.test.invalid:8000/v1",
    }
    providers = {}
    for execution, endpoint in endpoints.items():
        response = client.post(
            f"{PREFIX}/providers", headers=auth,
            json=provider_payload(f"new-{execution.lower()}-{uuid4()}", endpoint, execution),
        )
        assert response.status_code == 201, response.text
        providers[execution] = response.json()["id"]
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.status_code == 200
    registered = {item["id"]: item for item in page.json()["providers"]}
    for execution, endpoint in endpoints.items():
        assert registered[providers[execution]]["endpoint"] == endpoint
    renamed = client.patch(f"{PREFIX}/providers/{providers['HOSTED']}", headers=auth, json={
        "name": "renamed", "enabled": True, "endpoint": "https://changed.test.invalid/v1",
    })
    assert renamed.status_code == 422
    assert registered[providers["HOSTED"]]["endpoint"] == endpoints["HOSTED"]


def test_legacy_endpoint_env_is_ignored(client, actors, monkeypatch):
    monkeypatch.setenv(
        "AI_HOSTED_MODEL_ENDPOINTS", json.dumps(["https://legacy.test.invalid/v1"]),
    )
    monkeypatch.setenv("AI_LOCAL_MODEL_ENDPOINTS", json.dumps({
        "http://legacy-local.test.invalid/v1": ["10.0.0.0/8"],
    }))
    settings.cache_clear()
    auth = client.actor_headers(actors["admin"])
    for name, endpoint, execution in (
        (f"current-hosted-{uuid4()}", "https://current.test.invalid/v1", "HOSTED"),
        (f"current-local-{uuid4()}", "http://current-local.test.invalid/v1", "LOCAL"),
    ):
        response = client.post(
            f"{PREFIX}/providers", headers=auth,
            json=provider_payload(name, endpoint, execution),
        )
        assert response.status_code == 201, response.text


@pytest.mark.parametrize(("endpoint", "execution"), [
    ("http://hosted.test.invalid/v1", "HOSTED"),
    ("ftp://hosted.test.invalid/v1", "HOSTED"),
    ("https://hosted.test.invalid/v1/", "HOSTED"),
    ("https://user@hosted.test.invalid/v1", "HOSTED"),
    ("https://hosted.test.invalid/v1?key=value", "HOSTED"),
    ("https://hosted.test.invalid/v1#fragment", "HOSTED"),
    ("https://hosted.test.invalid:70000/v1", "HOSTED"),
    ("https://hosted.test.invalid/v1/../admin", "HOSTED"),
    ("https://hosted.test.invalid/%2e%2e/v1", "HOSTED"),
    ("https://-hosted.test.invalid/v1", "HOSTED"),
    ("https://hosted..test.invalid/v1", "HOSTED"),
    ("https://10.0.0.5/v1", "HOSTED"),
    ("https://127.0.0.1/v1", "HOSTED"),
    ("https://[::ffff:10.0.0.5]/v1", "HOSTED"),
    ("http://8.8.8.8/v1", "LOCAL"),
    ("http://169.254.169.254", "LOCAL"),
    ("http://[fd20:ce::254]/v1", "LOCAL"),
    ("http://metadata.google.internal/v1", "LOCAL"),
    ("http://metadata.google.internal./v1", "LOCAL"),
    ("http://metadata./v1", "LOCAL"),
    ("http://[::1]/v1", "HOSTED"),
])
def test_invalid_provider_url_rejected(client, actors, endpoint, execution):
    auth = client.actor_headers(actors["admin"])
    response = client.post(
        f"{PREFIX}/providers", headers=auth,
        json=provider_payload(str(uuid4()), endpoint, execution),
    )
    assert response.status_code == 422, response.text
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert all(item["endpoint"] != endpoint for item in page.json()["providers"])


def test_local_internal_hostnames_register(client, actors):
    auth = client.actor_headers(actors["admin"])
    for endpoint in ("http://model_server:8000/v1", "http://münchen.example/v1"):
        response = client.post(
            f"{PREFIX}/providers", headers=auth,
            json=provider_payload(str(uuid4()), endpoint, "LOCAL"),
        )
        assert response.status_code == 201, response.text


def test_revoked_or_spoofed_admin_cannot_register(client, admin_db, actors):
    endpoint = "https://blocked.test.invalid/v1"

    def attempt(headers):
        return client.post(
            f"{PREFIX}/providers", headers=headers,
            json=provider_payload(str(uuid4()), endpoint),
        )

    user = client.actor_headers(actors["user"])
    assert attempt(user).status_code == 403
    assert attempt(user | {"X-Hasura-Role": "role_operator"}).status_code == 403
    admin = client.actor_headers(actors["admin"])
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role
        """), {"actor": actors["admin"].user_id, "role": actors["admin"].role})
    assert attempt(admin).status_code == 403


def test_admin_only_and_write_only_secret(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    regular = client.actor_headers(actors["user"])
    assert client.get(f"{PREFIX}/registry", headers=regular).status_code == 403
    assert client.get(f"{PREFIX}/registry", headers=regular | {
        "X-Hasura-Role": "role_operator",
    }).status_code == 403
    provider, _ = register(client, auth, ModelPurpose.LLM, key="private-test-credential")
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.status_code == 200
    assert "private-test-credential" not in page.text and "ciphertext" not in page.text
    assert next(item for item in page.json()["providers"] if item["id"] == provider)["has_api_key"]
    with admin_db.connect() as db:
        secret = db.scalar(text(
            "SELECT api_key_ciphertext FROM cap_ai.model_providers WHERE id=:id"
        ), {"id": provider})
        assert b"private-test-credential" not in secret
    bad_endpoint = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": "metadata", "endpoint": "http://169.254.169.254",
        "protocol": "openai", "execution": "LOCAL",
    })
    assert bad_endpoint.status_code == 422


@pytest.mark.parametrize("purpose", list(ModelPurpose))
def test_policy_denies_before_dispatch(client, actors, monkeypatch, purpose):
    register(client, client.actor_headers(actors["admin"]), purpose)
    calls = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: calls.append(args))
    context = ProcessingContext(actors["user"], str(uuid4()))
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().call(purpose, {}, context)
    assert not calls


def test_destination_change_requires_review(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, first = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, first)
    endpoint = "https://alternate.test.invalid/v1"
    register(client, auth, ModelPurpose.LLM, endpoint=endpoint)
    calls = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: calls.append(args))
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], ProcessingContext(actors["user"], str(uuid4())))
    assert not calls


def test_mixed_source_restrictions(client, actors):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, revision)
    policy(client, auth, ModelPurpose.LLM, revision, "APPLICATION")
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.LLM)
        classes = {("QUERY", None), ("APPLICATION", "library")}
        assert processing_allowed(session, model, classes)
        assert not processing_allowed(session, model, classes | {("PERSONAL", None)})


def test_uncertain_call_not_resent(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, revision)
    calls = []

    def ambiguous(model, payload, before_send):
        before_send()
        calls.append(model.revision)
        raise TimeoutError

    monkeypatch.setattr(gateway, "invoke", ambiguous)
    context = ProcessingContext(actors["user"], str(uuid4()))
    for _ in range(2):
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().generate([], context)
    assert len(calls) == 1


def test_slot_switch_and_missing_slot(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    models = ModelGateway()

    def context():
        return ProcessingContext(actors["user"], str(uuid4()))

    with pytest.raises(ModelError, match="MODEL_UNAVAILABLE"):
        models.generate([], context())
    _, first = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, first)
    _, second = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, second)

    def confirmed(model, payload, before_send):
        before_send()
        return ProviderResult(ChatResult(str(model.revision), [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", confirmed)
    assert models.generate([], context()).text == second


def add_model(client, auth, provider, purpose):
    response = client.post(f"{PREFIX}/models", headers=auth, json={
        "provider_id": provider,
        "purpose": purpose,
        "name": "fake",
        "dimension": 2 if purpose == ModelPurpose.EMBEDDING else None,
    })
    assert response.status_code == 201, response.text
    return response.json()["revision"]


def bind(client, auth, purpose, revision):
    assert client.put(f"{PREFIX}/slots/{purpose}", headers=auth, json={
        "revision": revision,
    }).status_code == 204


def confirmed(model, payload, before_send):
    before_send()
    return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)


def test_new_provider_probe_then_bind_without_restart(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    created = client.post(f"{PREFIX}/providers", headers=auth, json=provider_payload(
        str(uuid4()), f"https://probe-{uuid4()}.test.invalid/v1",
    ))
    assert created.status_code == 201, created.text
    revision = add_model(client, auth, created.json()["id"], ModelPurpose.LLM)

    probed = []

    def probe_stub(model, payload, before_send):
        before_send()
        probed.append((model.revision, payload))
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", probe_stub)
    response = client.post(f"{PREFIX}/models/LLM/{revision}/probe", headers=auth)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "SUCCEEDED"
    assert str(probed[0][0]) == revision
    assert probed[0][1] == {"messages": [{"role": "user", "content": "Say hello."}]}

    bind(client, auth, ModelPurpose.LLM, revision)
    context = ProcessingContext(actors["user"], str(uuid4()))
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], context)
    policy(client, auth, ModelPurpose.LLM, revision)
    assert ModelGateway().generate([], context).text == "hello"


def test_new_provider_requires_new_revision_approval(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    provider, first = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, first)
    monkeypatch.setattr(gateway, "invoke", confirmed)

    def context():
        return ProcessingContext(actors["user"], str(uuid4()))

    assert ModelGateway().generate([], context()).text == "hello"
    second = add_model(client, auth, provider, ModelPurpose.LLM)
    bind(client, auth, ModelPurpose.LLM, second)
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], context())
    policy(client, auth, ModelPurpose.LLM, second)
    assert ModelGateway().generate([], context()).text == "hello"
    policy(client, auth, ModelPurpose.LLM, None, decision="DENY")
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], context())


def test_operation_is_not_replayed(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(client, auth, ModelPurpose.LLM)
    policy(client, auth, ModelPurpose.LLM, revision)
    calls = []

    def confirmed_once(model, payload, before_send):
        before_send()
        calls.append(model.revision)
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", confirmed_once)
    context = ProcessingContext(actors["user"], str(uuid4()))
    assert ModelGateway().generate([], context).text == "hello"
    for _ in range(2):
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().generate([], context)
    assert len(calls) == 1


def test_four_slots_through_sdk(client, actors, caplog):
    paths = []

    class ModelServer(BaseHTTPRequestHandler):
        def do_POST(self):
            paths.append(self.path)
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status = 200
            if request.get("messages") == [{"role": "user", "content": "Say hello."}]:
                status = 429
                response = {"error": {"message": "private upstream details"}}
            elif self.path == "/v1/embeddings":
                response = {"object": "list", "data": [{"index": 0, "embedding": [0.3, 0.5]}]}
            elif self.path == "/v1/rerank":
                response = {"results": [{"index": 0, "relevance_score": 1.0}]}
            else:
                response = {"id": "test", "choices": [{
                    "index": 0, "message": {"role": "assistant", "content": "hello"},
                    "finish_reason": "stop",
                }]}
            response["model"] = "fake"
            response["usage"] = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
            payload = json.dumps(response).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), ModelServer) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        endpoint = f"http://127.0.0.1:{server.server_port}/v1"
        auth = client.actor_headers(actors["admin"])
        try:
            revisions = {}
            for purpose in ModelPurpose:
                _, revisions[purpose] = register(
                    client, auth, purpose, endpoint=endpoint, execution="LOCAL",
                )

            def context():
                return ProcessingContext(actors["user"], str(uuid4()))

            model = ModelGateway()
            assert model.generate([{"role": "user", "content": "hello"}], context()).text
            assert model.embed(["document"], context()).vectors == [[0.3, 0.5]]
            assert model.vision(b"opaque test image", "caption", context()).text
            assert model.rerank("query", ["document"], context()) == [0]
            probe = client.post(f"{PREFIX}/models/LLM/{revisions[ModelPurpose.LLM]}/probe",
                                headers=auth)
            assert probe.json() == {"state": "UNCERTAIN"}
            assert "provider_http_status=429" in caplog.text
            assert "private upstream details" not in caplog.text
            assert paths == [
                "/v1/chat/completions", "/v1/embeddings", "/v1/chat/completions", "/v1/rerank",
                "/v1/chat/completions",
            ]
        finally:
            server.shutdown()
            thread.join(timeout=3)
