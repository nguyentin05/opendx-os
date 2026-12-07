# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import UUID, uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_knowledge_access import register_application, seed_app
from test_retrieval import active_chunk

from dxos_ai.config import settings
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import select_rerank_indices
from dxos_ai.models import gateway
from dxos_ai.models.gateway import (
    ChatResult,
    EmbeddingResult,
    ModelError,
    ModelGateway,
    ProviderResult,
)
from dxos_ai.models.registry import (
    AssistantSettingsPatch,
    ModelPurpose,
    ProcessingSettingsPatch,
    SlotInput,
    binding,
    select_model,
    update_assistant_settings,
    update_processing_settings,
)
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef, processing_allowed

PREFIX = "/api/cap/ai/admin"
HOSTED = "https://models.test.invalid/v1"


@pytest.fixture(autouse=True)
def registry(admin_db, monkeypatch):
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
        db.execute(text("DELETE FROM cap_ai.model_fallbacks"))
        db.execute(text("""
            INSERT INTO cap_ai.processing_settings(singleton)
            VALUES (true) ON CONFLICT (singleton) DO UPDATE
            SET allow_hosted_personal=false, allow_hosted_application=false
        """))
    monkeypatch.setenv("AI_MODEL_MASTER_KEY", Fernet.generate_key().decode())
    settings.cache_clear()


def flags(admin_db, personal=False, application=False):
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.processing_settings
            SET allow_hosted_personal=:personal, allow_hosted_application=:application
        """), {"personal": personal, "application": application})


def record_probe(purpose, revision):
    with Session(engine()) as session, session.begin():
        session.execute(text("""
            INSERT INTO cap_ai.model_probes (revision, purpose, state)
            VALUES (:revision, :purpose, 'SUCCEEDED')
        """), {"revision": revision, "purpose": purpose})


def register(
    client, auth, purpose, *, endpoint=HOSTED, execution="HOSTED", key=None, bind=True,
):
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
    if bind:
        record_probe(purpose, revision)
        assert client.put(f"{PREFIX}/slots/{purpose}", headers=auth, json={
            "revision": revision,
        }).status_code == 204
    return provider, revision


def context(actor):
    return ProcessingContext(actor, str(uuid4()))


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
def test_local_purpose_allowed_without_flags(client, actors, monkeypatch, purpose):
    register(client, client.actor_headers(actors["admin"]), purpose, execution="LOCAL")
    calls = []

    def confirmed_local(model, payload, before_send):
        before_send()
        calls.append(model.revision)
        if model.purpose == ModelPurpose.EMBEDDING:
            return ProviderResult(gateway.EmbeddingResult(model.revision, 2, [[0.0, 1.0]]), 1, 1)
        if model.purpose == ModelPurpose.RERANKER:
            return ProviderResult([gateway.RankedCandidate(0, None)])
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", confirmed_local)
    if purpose == ModelPurpose.EMBEDDING:
        ModelGateway().embed(["text"], context(actors["user"]))
    else:
        ModelGateway().call(purpose, {}, context(actors["user"]))
    assert calls


def test_destination_change_serves_new_binding_without_policy(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, first = register(client, auth, ModelPurpose.LLM)
    _, second = register(client, auth, ModelPurpose.LLM)
    assert first != second
    monkeypatch.setattr(gateway, "invoke", confirmed)
    assert ModelGateway().generate([], context(actors["user"])).text == "hello"


def test_mixed_source_restrictions(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=False, application=True)
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.LLM)
        classes = {("QUERY", None), ("APPLICATION", "library")}
        assert processing_allowed(session, model, classes)
        assert not processing_allowed(session, model, classes | {("PERSONAL", None)})


@pytest.mark.parametrize("purpose", list(ModelPurpose))
def test_local_admits_every_known_class(client, admin_db, actors, purpose):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, purpose, execution="LOCAL")
    flags(admin_db, personal=False, application=False)
    with Session(engine()) as session:
        model = binding(session, purpose)
        for classes in (
            {("QUERY", None)}, {("PERSONAL", None)}, {("APPLICATION", "library")},
            {("QUERY", None), ("PERSONAL", None), ("APPLICATION", "library")},
        ):
            assert processing_allowed(session, model, classes)


@pytest.mark.parametrize("purpose", list(ModelPurpose))
def test_hosted_query_only_admitted_with_flags_off(client, admin_db, actors, purpose):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, purpose)
    flags(admin_db, personal=False, application=False)
    with Session(engine()) as session:
        model = binding(session, purpose)
        assert processing_allowed(session, model, {("QUERY", None)})


@pytest.mark.parametrize("purpose", list(ModelPurpose))
def test_hosted_classes_require_their_own_flag(client, admin_db, actors, purpose):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, purpose)
    with Session(engine()) as session:
        model = binding(session, purpose)
        flags(admin_db, personal=False, application=False)
        assert not processing_allowed(session, model, {("PERSONAL", None)})
        assert not processing_allowed(session, model, {("APPLICATION", "library")})
        flags(admin_db, personal=True, application=False)
        assert processing_allowed(session, model, {("PERSONAL", None)})
        assert not processing_allowed(session, model, {("APPLICATION", "library")})
        flags(admin_db, personal=False, application=True)
        assert not processing_allowed(session, model, {("PERSONAL", None)})
        assert processing_allowed(session, model, {("APPLICATION", "library")})
        mixed = {("QUERY", None), ("PERSONAL", None), ("APPLICATION", "library")}
        flags(admin_db, personal=True, application=False)
        assert not processing_allowed(session, model, mixed)
        flags(admin_db, personal=True, application=True)
        assert processing_allowed(session, model, mixed)


def test_empty_or_unknown_classes_denied(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=True, application=True)
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.LLM)
        assert not processing_allowed(session, model, set())
        assert not processing_allowed(session, model, {("SECRET", None)})


def test_missing_singleton_denies_hosted_knowledge(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    with admin_db.begin() as db:
        db.execute(text("DELETE FROM cap_ai.processing_settings"))
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.LLM)
        assert not processing_allowed(session, model, {("PERSONAL", None)})
        assert not processing_allowed(session, model, {("APPLICATION", "library")})
        assert processing_allowed(session, model, {("QUERY", None)})


def test_enabled_flags_do_not_bypass_authority(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=True, application=True)
    calls = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: calls.append(args))
    revoked = Actor(actors["user"].user_id, actors["user"].role, actors["user"].expires_at)
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role
        """), {"actor": revoked.user_id, "role": revoked.role})
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], context(revoked))
    assert not calls


def test_source_provenance_blocks_hosted_personal(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=False, application=True)
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.LLM)
        personal = {("QUERY", None), ("PERSONAL", None)}
        assert not processing_allowed(session, model, personal)
        assert processing_allowed(session, model, {("QUERY", None), ("APPLICATION", "a")})


def test_uncertain_call_not_resent(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    calls = []

    def ambiguous(model, payload, before_send):
        before_send()
        calls.append(model.revision)
        raise TimeoutError

    monkeypatch.setattr(gateway, "invoke", ambiguous)
    ctx = context(actors["user"])
    for _ in range(2):
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().generate([], ctx)
    assert len(calls) == 1


def test_slot_switch_and_missing_slot(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    models = ModelGateway()

    def context():
        return ProcessingContext(actors["user"], str(uuid4()))

    with pytest.raises(ModelError, match="MODEL_UNAVAILABLE"):
        models.generate([], context())
    _, first = register(client, auth, ModelPurpose.LLM)
    assert first
    _, second = register(client, auth, ModelPurpose.LLM)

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
    if revision is not None:
        record_probe(purpose, revision)
    assert client.put(f"{PREFIX}/slots/{purpose}", headers=auth, json={
        "revision": revision,
    }).status_code == 204


def confirmed(model, payload, before_send):
    before_send()
    return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)


def test_new_provider_probe_then_bind_without_restart(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    created = client.post(f"{PREFIX}/providers", headers=auth, json=provider_payload(
        str(uuid4()), f"https://probe-{uuid4()}.test.invalid/v1",
    ))
    assert created.status_code == 201, created.text
    revision = add_model(client, auth, created.json()["id"], ModelPurpose.LLM)

    unprobed = client.put(f"{PREFIX}/slots/{ModelPurpose.LLM}", headers=auth, json={
        "revision": revision,
    })
    assert unprobed.status_code == 422
    assert "probe" in unprobed.json()["detail"].lower()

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
    with admin_db.connect() as db:
        audit_actor = db.execute(text("""
            SELECT actor_id FROM cap_ai.model_audit
            WHERE action='PROBE_MODEL' AND target=:revision
            ORDER BY id DESC LIMIT 1
        """), {"revision": revision}).scalar_one()
    assert audit_actor == actors["admin"].user_id

    bind(client, auth, ModelPurpose.LLM, revision)
    context = ProcessingContext(actors["user"], str(uuid4()))
    assert ModelGateway().generate([], context).text == "hello"


def test_fallbacks_are_ordered_probed_and_share_the_primary_execution(client, actors):
    auth = client.actor_headers(actors["admin"])
    provider, primary = register(client, auth, ModelPurpose.LLM)
    secondary = add_model(client, auth, provider, ModelPurpose.LLM)
    third = add_model(client, auth, provider, ModelPurpose.LLM)

    # Unprobed candidates are refused.
    assert client.put(f"{PREFIX}/fallbacks/LLM", headers=auth, json={
        "revisions": [secondary],
    }).status_code == 422

    record_probe(ModelPurpose.LLM, secondary)
    record_probe(ModelPurpose.LLM, third)
    response = client.put(f"{PREFIX}/fallbacks/LLM", headers=auth, json={
        "revisions": [third, secondary],
    })
    assert response.status_code == 204, response.text
    page = client.get(f"{PREFIX}/registry", headers=auth).json()
    assert page["fallbacks"] == [
        {"purpose": "LLM", "position": 0, "revision": third},
        {"purpose": "LLM", "position": 1, "revision": secondary},
    ]

    # The primary is already the first candidate, embeddings never fall back, and a
    # fallback cannot cross the execution boundary the slot enforces.
    assert client.put(f"{PREFIX}/fallbacks/LLM", headers=auth, json={
        "revisions": [primary],
    }).status_code == 422
    assert client.put(f"{PREFIX}/fallbacks/EMBEDDING", headers=auth, json={
        "revisions": [],
    }).status_code == 422
    _, local = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL", bind=False,
    )
    record_probe(ModelPurpose.LLM, local)
    assert client.put(f"{PREFIX}/fallbacks/LLM", headers=auth, json={
        "revisions": [local],
    }).status_code == 422


def test_binding_a_different_execution_with_fallbacks_returns_409(client, actors):
    auth = client.actor_headers(actors["admin"])
    provider, primary = register(client, auth, ModelPurpose.LLM)
    fallback = add_model(client, auth, provider, ModelPurpose.LLM)
    record_probe(ModelPurpose.LLM, fallback)
    bind(client, auth, ModelPurpose.LLM, primary)
    response = client.put(f"{PREFIX}/fallbacks/LLM", headers=auth, json={
        "revisions": [fallback],
    })
    assert response.status_code == 204, response.text

    local_provider = client.post(f"{PREFIX}/providers", headers=auth, json=provider_payload(
        str(uuid4()), "http://127.0.0.1:8000/v1", "LOCAL",
    ))
    assert local_provider.status_code == 201, local_provider.text
    local_model = add_model(
        client, auth, local_provider.json()["id"], ModelPurpose.LLM,
    )
    record_probe(ModelPurpose.LLM, local_model)

    switched = client.put(f"{PREFIX}/slots/LLM", headers=auth, json={
        "revision": local_model,
    })
    assert switched.status_code == 409


def test_hosted_model_switch_serves_updated_binding(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    provider, first = register(client, auth, ModelPurpose.LLM)
    monkeypatch.setattr(gateway, "invoke", confirmed)

    def context():
        return ProcessingContext(actors["user"], str(uuid4()))

    assert ModelGateway().generate([], context()).text == "hello"
    second = add_model(client, auth, provider, ModelPurpose.LLM)
    bind(client, auth, ModelPurpose.LLM, second)
    assert first != second
    assert ModelGateway().generate([], context()).text == "hello"


def test_operation_is_not_replayed(client, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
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
            assert model.rerank("query", ["document"], context()) == [
                gateway.RankedCandidate(0, 1.0)
            ]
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


def test_source_provenance_blocks_hosted_personal_gateway(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=False, application=True)
    calls = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: calls.append(args))
    source = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate(
            [], ProcessingContext(library.owner, str(uuid4()), sources=(source,)),
        )
    assert not calls


def test_source_revocation_blocks_with_both_flags_true(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=True, application=True)
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:user AND role_name=:role
        """), {"user": library.owner.user_id, "role": library.owner.role})
    calls = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: calls.append(args))
    source = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate(
            [], ProcessingContext(library.owner, str(uuid4()), sources=(source,)),
        )
    assert not calls


def test_final_send_fence_rechecks_flags(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    register(client, auth, ModelPurpose.LLM)
    flags(admin_db, personal=True, application=False)
    source = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    context = ProcessingContext(library.owner, str(uuid4()), sources=(source,))
    calls = []

    def revoke_between_admission_and_send(model, payload, before_send):
        calls.append("invoked")
        flags(admin_db, personal=False, application=False)
        before_send()
        raise TimeoutError("transport must not run after revocation")

    monkeypatch.setattr(gateway, "invoke", revoke_between_admission_and_send)
    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        ModelGateway().generate([], context)
    assert calls == ["invoked"]


@pytest.fixture
def small_assistant_budget(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "working_context_limit": 4096,
    })
    assert response.status_code == 200, response.text
    yield
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.assistant_settings SET working_context_limit=16384"))


def recorded_operation(admin_db, context):
    key = sha256(f"LLM:{context.operation_key}".encode()).hexdigest()
    with admin_db.connect() as db:
        return db.execute(text(
            "SELECT revision,state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": key}).one()


@pytest.mark.parametrize(("change", "reason"), [
    ("budget", "MODEL_INPUT_TOO_LARGE"),
    ("binding", "MODEL_PROCESSING_DENIED"),
    ("policy", "MODEL_PROCESSING_DENIED"),
    ("source", "MODEL_PROCESSING_DENIED"),
    ("actor", "MODEL_PROCESSING_DENIED"),
])
def test_assistant_send_rechecks_live_admission(
    client, admin_db, actors, monkeypatch, change, reason,
):
    admin = actors["admin"]
    auth = client.actor_headers(admin)
    provider, revision = register(client, auth, ModelPurpose.LLM)
    next_revision = add_model(client, auth, provider, ModelPurpose.LLM)
    record_probe(ModelPurpose.LLM, next_revision)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    flags(admin_db, personal=True)
    ctx = ProcessingContext(
        library.owner, str(uuid4()),
        sources=(SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"])),),
        expected_model_revision=UUID(revision), assistant=True,
    )
    changed = []
    sent = []

    def transport(request):
        sent.append(request.content)
        return httpx.Response(200)

    def invoke(model, payload, before_send):
        with Session(engine()) as session:
            session.execute(text("SET LOCAL lock_timeout = '500ms'"))
            if change == "budget":
                settings = update_assistant_settings(
                    AssistantSettingsPatch(working_context_limit=4096), admin, session,
                )
                assert settings.working_context_limit == 4096
            elif change == "binding":
                assert select_model(
                    ModelPurpose.LLM, SlotInput(revision=next_revision), admin, session,
                ).status_code == 204
            elif change == "policy":
                assert not update_processing_settings(
                    ProcessingSettingsPatch(allow_hosted_personal=False), admin, session,
                )["allow_hosted_personal"]
        with admin_db.begin() as db:
            if change == "source":
                db.execute(text("UPDATE cap_ai.documents SET active_version=NULL WHERE id=:doc"),
                           {"doc": doc["document_id"]})
            elif change == "actor":
                db.execute(text(
                    "DELETE FROM core.user_roles WHERE user_id=:id AND role_name=:role"
                ), {"id": library.owner.user_id, "role": library.owner.role})
        changed.append(change)
        guard = gateway.destination_guard(model, "192.0.2.1", before_send)
        with httpx.Client(
            event_hooks={"request": [guard]}, transport=httpx.MockTransport(transport),
        ) as http:
            http.post(f"{model.endpoint}/chat/completions", json=payload)
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", invoke)
    try:
        with pytest.raises(ModelError, match=f"^{reason}$"):
            ModelGateway().generate([{"role": "user", "content": "x" * 5000}], ctx)
        assert changed == [change]
        assert sent == []
        assert recorded_operation(admin_db, ctx) == (UUID(revision), "FAILED_UNSENT")
    finally:
        if change == "budget":
            with admin_db.begin() as db:
                db.execute(text("UPDATE cap_ai.assistant_settings SET working_context_limit=16384"))


def test_assistant_oversized_tool_schema_fails_before_invoke(
    client, admin_db, actors, monkeypatch, small_assistant_budget,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(client, auth, ModelPurpose.LLM)
    ctx = ProcessingContext(
        actors["user"], str(uuid4()), expected_model_revision=UUID(revision), assistant=True,
    )
    invoked = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: invoked.append(True))
    tools = [{"type": "function", "function": {"name": "search", "description": "x" * 5000}}]

    with pytest.raises(ModelError, match="MODEL_INPUT_TOO_LARGE"):
        ModelGateway().generate([{"role": "user", "content": "search"}], ctx, tools=tools)

    assert invoked == []
    assert recorded_operation(admin_db, ctx) == (UUID(revision), "FAILED_UNSENT")


def test_assistant_budget_denial_survives_sdk_exception_wrapping(
    client, admin_db, actors, monkeypatch,
):
    admin = actors["admin"]
    auth = client.actor_headers(admin)
    _, revision = register(
        client, auth, ModelPurpose.LLM, endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    ctx = ProcessingContext(
        actors["user"], str(uuid4()), expected_model_revision=UUID(revision), assistant=True,
    )
    sent = []

    def transport(request):
        sent.append(request.content)
        return gateway.httpx2.Response(500)

    class OfflineClient(gateway.httpx2.Client):
        def __init__(self, **kwargs):
            with Session(engine()) as session:
                session.execute(text("SET LOCAL lock_timeout = '500ms'"))
                updated = update_assistant_settings(
                    AssistantSettingsPatch(working_context_limit=4096), admin, session,
                )
                assert updated.working_context_limit == 4096
            super().__init__(transport=gateway.httpx2.MockTransport(transport), **kwargs)

    monkeypatch.setattr(gateway.httpx2, "Client", OfflineClient)
    try:
        with pytest.raises(ModelError, match="^MODEL_INPUT_TOO_LARGE$"):
            ModelGateway().generate([{"role": "user", "content": "x" * 5000}], ctx)
        assert sent == []
        assert recorded_operation(admin_db, ctx) == (UUID(revision), "FAILED_UNSENT")
    finally:
        with admin_db.begin() as db:
            db.execute(text("UPDATE cap_ai.assistant_settings SET working_context_limit=16384"))


def test_assistant_holds_model_lock_during_transport(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(client, auth, ModelPurpose.LLM)
    ctx = ProcessingContext(
        actors["user"], str(uuid4()), expected_model_revision=UUID(revision), assistant=True,
    )

    def invoke(model, payload, before_send):
        before_send()
        with admin_db.begin() as db:
            assert not db.scalar(text(
                "SELECT pg_try_advisory_xact_lock(hashtext('dxos.ai.models'))"
            ))
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    monkeypatch.setattr(gateway, "invoke", invoke)
    assert ModelGateway().generate([{"role": "user", "content": "hello"}], ctx).text == "hello"
    assert recorded_operation(admin_db, ctx) == (UUID(revision), "SUCCEEDED")


def test_application_answer_keeps_model_character_limit(
    client, admin_db, actors, monkeypatch, small_assistant_budget,
):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM, endpoint="http://127.0.0.1:8000/v1", execution="LOCAL")
    register(client, auth, ModelPurpose.EMBEDDING, endpoint="http://127.0.0.1:8000/v1",
             execution="LOCAL")
    app = seed_app(admin_db, actors["user"], actors["other"], mode="ROLE")
    register_application(client, admin_db, app)
    evidence = "maintenance " * 450
    with admin_db.begin() as db:
        document, version = db.execute(text("""
            SELECT id,desired_version FROM cap_ai.documents WHERE app_id=:app
        """), {"app": app.app}).one()
        revision = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
        ))
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=1,
                indexed_embedding_revision=:rev,
                index_profile=cap_ai.current_index_profile() WHERE id=:version
        """), {"rev": revision, "version": version})
        db.execute(text("UPDATE cap_ai.documents SET active_version=:version WHERE id=:doc"),
                   {"version": version, "doc": document})
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,lexical_body,
                embedding,dimension,model_revision
            ) VALUES (:version,0,:body,'{"pages":[],"section_path":[],"element_ids":[]}',
                :body,:body,'[0,1]',2,:rev)
        """), {"version": version, "body": evidence, "rev": revision})

    def invoke(model, payload, before_send):
        if model.purpose == ModelPurpose.EMBEDDING:
            before_send()
            return ProviderResult(EmbeddingResult(model.revision, 2, [[0.0, 1.0]]))
        assert evidence in payload["messages"][-1]["content"]
        return confirmed(model, payload, before_send)

    monkeypatch.setattr(gateway, "invoke", invoke)
    response = client.post("/api/cap/ai/answers", headers=client.actor_headers(app.owner), json={
        "query": "maintenance", "scope": {"kind": "APP", "app_id": app.app},
    })
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "ANSWERED", response.text


@contextmanager
def embedding_endpoint(data):
    """Serves one fake embedding provider response and records request payloads."""
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            payload = json.dumps({
                "object": "list", "model": "fake", "data": data,
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", requests
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_embedding_response_reorders_provider_rows(client, actors):
    auth = client.actor_headers(actors["admin"])
    data = [
        {"index": 2, "embedding": [0.0, 3.0]},
        {"index": 0, "embedding": [1.0, 0.0]},
        {"index": 1, "embedding": [0.0, 2.0]},
    ]
    with embedding_endpoint(data) as (endpoint, requests):
        register(client, auth, ModelPurpose.EMBEDDING, endpoint=endpoint, execution="LOCAL")
        result = ModelGateway().embed(["first", "second", "third"], context(actors["user"]))
        assert result.vectors == [[1.0, 0.0], [0.0, 2.0], [0.0, 3.0]]
        assert result.dimension == 2
        assert len(requests) == 1
        assert requests[0]["input"] == ["first", "second", "third"]


def test_query_embedding_response_requires_exact_indices(client, actors):
    auth = client.actor_headers(actors["admin"])
    with embedding_endpoint([{"index": 1, "embedding": [0.5, 0.5]}]) as (endpoint, requests):
        register(client, auth, ModelPurpose.EMBEDDING, endpoint=endpoint, execution="LOCAL")
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().embed(["query"], context(actors["user"]))
        assert requests[0]["input"] == ["query"]
        assert len(requests) == 1


def rerank_model(client, auth, input_chars):
    response = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": str(uuid4()), "endpoint": HOSTED, "execution": "HOSTED", "protocol": "infinity",
    })
    assert response.status_code == 201, response.text
    response = client.post(f"{PREFIX}/models", headers=auth, json={
        "provider_id": response.json()["id"],
        "purpose": ModelPurpose.RERANKER,
        "name": "fake",
        "input_chars": input_chars,
    })
    assert response.status_code == 201, response.text
    return response.json()["revision"]


def test_rerank_capacity_reports_the_bound_revision_and_limit_without_sending(
    client, admin_db, actors, monkeypatch,
):
    auth = client.actor_headers(actors["admin"])
    revision = rerank_model(client, auth, 1234)
    ctx = context(actors["user"])
    models = ModelGateway()
    invoked = []
    monkeypatch.setattr(gateway, "invoke", lambda *args: invoked.append(True))
    key = sha256(f"RERANKER:{ctx.operation_key}".encode()).hexdigest()

    assert models.rerank_capacity(ctx) is None
    bind(client, auth, ModelPurpose.RERANKER, revision)
    assert models.rerank_capacity(ctx) == (UUID(revision), 1234)
    assert models.rerank_capacity(
        replace(ctx, expected_model_revision=uuid4())
    ) is None
    assert invoked == []
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": key}) is None
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=false WHERE id=("
                        "SELECT provider_id FROM cap_ai.models WHERE revision=:rev)"),
                   {"rev": revision})
    assert models.rerank_capacity(ctx) is None


def test_rerank_selection_stays_within_the_authoritative_payload_bound(client, actors):
    auth = client.actor_headers(actors["admin"])
    revision = rerank_model(client, auth, 200)
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.RERANKER, UUID(revision))
    query = "maintenance"
    documents = ["a" * 60, "b" * 60, "c" * 60]
    selected = select_rerank_indices(query, documents, model.input_chars)
    assert selected == [0, 1]
    gateway.validate_payload(
        model, {"query": query, "documents": [documents[index] for index in selected]},
    )
    with pytest.raises(ModelError, match="MODEL_INPUT_TOO_LARGE"):
        gateway.validate_payload(model, {"query": query, "documents": documents})


def test_payload_size_is_the_single_measure_of_the_input_bound(client, actors):
    auth = client.actor_headers(actors["admin"])
    revision = rerank_model(client, auth, 40)
    with Session(engine()) as session:
        model = binding(session, ModelPurpose.RERANKER, UUID(revision))
    payload = {"query": "é", "documents": ["ü" * 5]}
    size = gateway.payload_size(payload)
    assert size == len(json.dumps(payload, ensure_ascii=False))
    assert size < len(json.dumps(payload))
    exact = payload | {"documents": ["ü" * (5 + model.input_chars - size)]}
    assert gateway.payload_size(exact) == model.input_chars
    gateway.validate_payload(model, exact)
    with pytest.raises(ModelError, match="MODEL_INPUT_TOO_LARGE"):
        gateway.validate_payload(model, {**exact, "documents": exact["documents"] + ["x"]})


def test_malformed_embedding_response_stays_uncertain_without_resend(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    with embedding_endpoint([{"index": 0, "embedding": [0.0, 0.0]}]) as (endpoint, requests):
        _, revision = register(
            client, auth, ModelPurpose.EMBEDDING, endpoint=endpoint, execution="LOCAL",
        )
        ctx = context(actors["user"])
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().embed(["query"], ctx)
        key = sha256(f"EMBEDDING:{ctx.operation_key}".encode()).hexdigest()
        with admin_db.connect() as db:
            assert db.execute(text(
                "SELECT revision,state FROM cap_ai.model_operations WHERE operation_key=:key"
            ), {"key": key}).one() == (UUID(revision), "UNCERTAIN")
        with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
            ModelGateway().embed(["query"], ctx)
        assert len(requests) == 1


@pytest.mark.parametrize("results", [
    [{"index": 0}, {"index": 0}],
    [{"index": -1}],
    [{"index": 2}],
    [{"index": True}],
    [{"index": 0}, {}],
])
def test_rerank_response_requires_unique_in_range_integer_indices(results):
    from dxos_ai.models.gateway import validate_rerank_response

    with pytest.raises(ModelError, match="MODEL_INVALID_RESPONSE"):
        validate_rerank_response(results, count=2)


@pytest.mark.parametrize(
    "score", [float("nan"), float("inf"), float("-inf"), True, "0.5"],
)
def test_rerank_response_rejects_nonfinite_or_non_numeric_scores(score):
    from dxos_ai.models.gateway import validate_rerank_response

    with pytest.raises(ModelError, match="MODEL_INVALID_RESPONSE"):
        validate_rerank_response([{"index": 0, "relevance_score": score}], count=1)


def test_rerank_response_preserves_rank_order_and_missing_scores():
    from dxos_ai.models.gateway import RankedCandidate, validate_rerank_response

    assert validate_rerank_response(
        [{"index": 1, "relevance_score": 0.9}, {"index": 0}], count=2,
    ) == [RankedCandidate(1, 0.9), RankedCandidate(0, None)]
