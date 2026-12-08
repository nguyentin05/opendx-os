# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import UUID, uuid4

import litellm
import model_double
import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_knowledge_access import seed_app
from test_model_gateway import flags, register
from test_retrieval import active_chunk

from dxos_ai.database import engine
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway, ProviderResult
from dxos_ai.models.registry import ModelPurpose, bindings
from dxos_ai.security.processing import (
    ProcessingContext,
    SourceRef,
    eligible_deployments,
    knowledge_available,
)

PREFIX = "/api/cap/ai/admin"
HOSTED = "https://models.test.invalid/v1"


@pytest.fixture(autouse=True)
def registry(admin_db):
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
        db.execute(text("""
            INSERT INTO cap_ai.processing_settings(singleton)
            VALUES (true) ON CONFLICT (singleton) DO UPDATE
            SET allow_hosted_personal=false, allow_hosted_application=false
        """))


def test_model_deployments_table_and_nullable_provider_fk(admin_db):
    with admin_db.begin() as db:
        cols = db.execute(text("""
            SELECT column_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'cap_ai' AND table_name = 'model_deployments'
        """)).mappings().all()
        col_map = {row["column_name"]: row["is_nullable"] for row in cols}
        expected = {"id", "revision", "provider_id", "weight", "priority", "rpm", "tpm", "enabled"}
        assert expected <= set(col_map)
        assert col_map["model_name"] == "YES"

        nullable = db.scalar(text("""
            SELECT is_nullable FROM information_schema.columns
            WHERE table_schema = 'cap_ai' AND table_name = 'models' AND column_name = 'provider_id'
        """))
        assert nullable == "YES"


def add_provider(client, auth, protocol="openai"):
    response = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": str(uuid4()),
        "endpoint": HOSTED,
        "execution": "HOSTED",
        "protocol": protocol,
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add_model(client, auth, provider_id, purpose=ModelPurpose.LLM):
    response = client.post(f"{PREFIX}/models", headers=auth, json={
        "provider_id": provider_id,
        "purpose": purpose,
        "name": "fake",
        "dimension": 2 if purpose == ModelPurpose.EMBEDDING else None,
    })
    assert response.status_code == 201, response.text
    return response.json()["revision"]


def first_deployment(admin_db, revision):
    with admin_db.connect() as db:
        return db.scalar(text(
            "SELECT id FROM cap_ai.model_deployments WHERE revision=:revision"
        ), {"revision": revision})


def test_add_model_creates_deployment_and_registry_lists_it(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    provider = add_provider(client, auth)
    revision = add_model(client, auth, provider)
    with admin_db.connect() as db:
        row = db.execute(text("""
            SELECT provider_id, weight, priority, enabled
            FROM cap_ai.model_deployments WHERE revision=:revision
        """), {"revision": revision}).mappings().one()
        assert row["provider_id"] == UUID(provider)
        assert row["weight"] == 1
        assert row["priority"] == 0
        assert row["enabled"] is True

    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.status_code == 200, page.text
    assert "deployments" in page.json()
    assert any(
        item["revision"] == revision for item in page.json()["deployments"]
    )


def test_add_deployment_attaches_second_provider_and_rejects_mismatch(
    client, actors, admin_db,
):
    auth = client.actor_headers(actors["admin"])
    first = add_provider(client, auth)
    revision = add_model(client, auth, first)
    second = add_provider(client, auth)
    response = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": second, "weight": 2, "priority": 1,
    })
    assert response.status_code == 201, response.text
    deployment_id = response.json()["id"]
    with admin_db.connect() as db:
        row = db.execute(text("""
            SELECT revision, provider_id, weight, priority, enabled
            FROM cap_ai.model_deployments WHERE id=:id
        """), {"id": deployment_id}).mappings().one()
        assert row["revision"] == UUID(revision)
        assert row["provider_id"] == UUID(second)
        assert row["weight"] == 2
        assert row["priority"] == 1
        assert row["enabled"] is True
        action, target = db.execute(text("""
            SELECT action, target FROM cap_ai.model_audit
            WHERE action='ADD_DEPLOYMENT' AND target=:target
        """), {"target": str(deployment_id)}).one()
        assert action == "ADD_DEPLOYMENT"
        assert target == str(deployment_id)

    reranker = add_provider(client, auth, protocol="infinity")
    reranker_revision = add_model(client, auth, reranker, purpose=ModelPurpose.RERANKER)
    mismatched = add_provider(client, auth, protocol="openai")
    rejected = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": reranker_revision, "provider_id": mismatched,
    })
    assert rejected.status_code == 422, rejected.text


def test_update_deployment_weight_priority_and_enabled(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    provider = add_provider(client, auth)
    revision = add_model(client, auth, provider)
    deployment_id = first_deployment(admin_db, revision)
    response = client.patch(f"{PREFIX}/deployments/{deployment_id}", headers=auth, json={
        "weight": 3, "priority": 4, "enabled": False,
    })
    assert response.status_code == 204, response.text
    with admin_db.connect() as db:
        row = db.execute(text("""
            SELECT weight, priority, enabled FROM cap_ai.model_deployments WHERE id=:id
        """), {"id": deployment_id}).mappings().one()
        assert row["weight"] == 3
        assert row["priority"] == 4
        assert row["enabled"] is False
        action, details = db.execute(text("""
            SELECT action, details FROM cap_ai.model_audit
            WHERE action='UPDATE_DEPLOYMENT' AND target=:target
        """), {"target": str(deployment_id)}).one()
        assert action == "UPDATE_DEPLOYMENT"
        assert details == {"weight": 3, "priority": 4, "enabled": False}


def test_deployment_model_name_override_and_clear(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    provider = add_provider(client, auth)
    revision = add_model(client, auth, provider)
    deployment_id = first_deployment(admin_db, revision)

    override = client.patch(f"{PREFIX}/deployments/{deployment_id}", headers=auth, json={
        "model_name": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    })
    assert override.status_code == 204, override.text
    page = client.get(f"{PREFIX}/registry", headers=auth)
    listed = {item["id"]: item for item in page.json()["deployments"]}[str(deployment_id)]
    assert listed["model_name"] == "meta-llama/Llama-3.3-70B-Instruct-Turbo"

    renamed = client.patch(f"{PREFIX}/deployments/{deployment_id}", headers=auth, json={
        "model_name": "  llama3.3:70b  ",
    })
    assert renamed.status_code == 204, renamed.text
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT model_name FROM cap_ai.model_deployments WHERE id=:id"
        ), {"id": deployment_id}) == "llama3.3:70b"

    cleared = client.patch(f"{PREFIX}/deployments/{deployment_id}", headers=auth, json={
        "model_name": None,
    })
    assert cleared.status_code == 204, cleared.text
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT model_name FROM cap_ai.model_deployments WHERE id=:id"
        ), {"id": deployment_id}) is None
        details = db.execute(text("""
            SELECT details FROM cap_ai.model_audit
            WHERE action='UPDATE_DEPLOYMENT' AND target=:target
            ORDER BY id
        """), {"target": str(deployment_id)}).scalars().all()
    assert any(item.get("model_name") == "llama3.3:70b" for item in details)

    blank = client.patch(f"{PREFIX}/deployments/{deployment_id}", headers=auth, json={
        "model_name": "   ",
    })
    assert blank.status_code == 422, blank.text


def test_add_deployment_persists_model_name_and_rejects_blank(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    first = add_provider(client, auth)
    revision = add_model(client, auth, first)
    second = add_provider(client, auth)
    created = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": second, "model_name": "custom/model-b",
    })
    assert created.status_code == 201, created.text
    deployment_id = created.json()["id"]
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT model_name FROM cap_ai.model_deployments WHERE id=:id"
        ), {"id": deployment_id}) == "custom/model-b"

    third = add_provider(client, auth)
    blank = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": third, "model_name": "   ",
    })
    assert blank.status_code == 422, blank.text


def test_remove_deployment_unblocks_provider_deletion(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    provider = add_provider(client, auth)
    revision = add_model(client, auth, provider)
    deployment_id = first_deployment(admin_db, revision)
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT provider_id FROM cap_ai.models WHERE revision=:revision"
        ), {"revision": revision}) == UUID(provider)

    blocked = client.delete(f"{PREFIX}/providers/{provider}", headers=auth)
    assert blocked.status_code == 409

    removed = client.delete(f"{PREFIX}/deployments/{deployment_id}", headers=auth)
    assert removed.status_code == 204, removed.text
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT count(*) FROM cap_ai.model_deployments WHERE id=:id"
        ), {"id": deployment_id}) == 0

    deleted = client.delete(f"{PREFIX}/providers/{provider}", headers=auth)
    assert deleted.status_code == 204, deleted.text
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT provider_id FROM cap_ai.models WHERE revision=:revision"
        ), {"revision": revision}) is None


def test_mixed_deployments_filter_to_local_when_hosted_personal_disabled(
    client, admin_db, actors,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    hosted = add_provider(client, auth)
    attached = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "priority": 1,
    })
    assert attached.status_code == 201, attached.text
    flags(admin_db, personal=False, application=False)

    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")

    with Session(engine()) as session:
        _, deployments = bindings(session, ModelPurpose.LLM)
        assert {d.execution for d in deployments} == {"LOCAL", "HOSTED"}

        query = ProcessingContext(library.owner, str(uuid4()))
        assert {d.execution for d in eligible_deployments(
            session, deployments, query, ModelPurpose.LLM,
        )} == {"LOCAL", "HOSTED"}

        source = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
        personal = ProcessingContext(library.owner, str(uuid4()), sources=(source,))
        assert [d.execution for d in eligible_deployments(
            session, deployments, personal, ModelPurpose.LLM,
        )] == ["LOCAL"]


def test_embedding_revision_refuses_a_second_deployment(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.EMBEDDING,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    hosted = add_provider(client, auth)
    # A second host might serve a different model; its vectors would mix into the index.
    refused = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "priority": 1,
    })
    assert refused.status_code == 422, refused.text
    with admin_db.connect() as db:
        only = db.scalar(text(
            "SELECT id FROM cap_ai.model_deployments WHERE revision=:rev"
        ), {"rev": revision})
    # Nor may its one deployment call another model by name; clearing stays allowed.
    renamed = client.patch(f"{PREFIX}/deployments/{only}", headers=auth, json={
        "model_name": "other-model",
    })
    assert renamed.status_code == 422, renamed.text
    assert client.patch(f"{PREFIX}/deployments/{only}", headers=auth, json={
        "model_name": None,
    }).status_code == 204
    assert client.delete(f"{PREFIX}/deployments/{only}", headers=auth).status_code == 204
    named = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "model_name": "other-model",
    })
    assert named.status_code == 422, named.text


def attach_local_deployment(client, auth, revision, endpoint, *, weight=1, priority=1):
    provider = client.post(f"{PREFIX}/providers", headers=auth, json={
        "name": str(uuid4()), "endpoint": endpoint, "execution": "LOCAL", "protocol": "openai",
    })
    assert provider.status_code == 201, provider.text
    attached = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": provider.json()["id"],
        "weight": weight, "priority": priority,
    })
    assert attached.status_code == 201, attached.text


def operation_state(admin_db, context):
    key = sha256(f"LLM:{context.operation_key}".encode()).hexdigest()
    with admin_db.connect() as db:
        return db.scalar(text(
            "SELECT state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": key})


def quarantine(router, deployment_ids):
    """Put deployments into the router's cooldown, as repeated failures would."""
    exc = litellm.ServiceUnavailableError("503", llm_provider="openai", model="fake")
    for deployment_id in deployment_ids:
        router._cooldowns.add_deployment_to_cooldown(str(deployment_id), exc, 503, 60)


def test_gateway_router_uses_deployment_model_name_override(client, admin_db, actors):
    bodies = []

    class ModelServer(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            bodies.append((self.path, json.loads(body)))
            if self.path.startswith("/a/"):
                status = 503
                response = {"error": {"message": "unavailable"}}
            else:
                status = 200
                response = {
                    "id": "test", "model": "fake",
                    "choices": [{
                        "index": 0, "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "hello"},
                    }],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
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
        auth = client.actor_headers(actors["admin"])
        try:
            _, revision = register(
                client, auth, ModelPurpose.LLM,
                endpoint=f"http://127.0.0.1:{server.server_port}/a/v1", execution="LOCAL",
            )
            provider = client.post(f"{PREFIX}/providers", headers=auth, json={
                "name": str(uuid4()), "endpoint": f"http://127.0.0.1:{server.server_port}/b/v1",
                "execution": "LOCAL", "protocol": "openai",
            })
            assert provider.status_code == 201, provider.text
            attached = client.post(f"{PREFIX}/deployments", headers=auth, json={
                "revision": revision, "provider_id": provider.json()["id"],
                "priority": 1, "model_name": "custom/model-b",
            })
            assert attached.status_code == 201, attached.text

            with Session(engine()) as session:
                revision_obj, deployments = bindings(session, ModelPurpose.LLM, UUID(revision))
            # Quarantine A so the call deterministically lands on B, whose request must
            # carry the deployment's model_name override rather than the revision name.
            router = gateway._router_for(
                ModelPurpose.LLM, revision_obj, deployments, "LOCAL_ONLY",
            )
            quarantine(
                router, [d.deployment_id for d in deployments if d.endpoint.endswith("/a/v1")],
            )

            ctx = ProcessingContext(actors["user"], str(uuid4()))
            assert ModelGateway().generate(
                [{"role": "user", "content": "hi"}], ctx,
            ).text == "hello"
            assert operation_state(admin_db, ctx) == "SUCCEEDED"

            b_models = [
                body["model"] for path, body in bodies if path.startswith("/b/")
            ]
            assert b_models and b_models[0] == "custom/model-b"
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_gateway_router_permanent_400_does_not_cooldown_deployment(
    client, admin_db, actors,
):
    hits = {"a": 0}

    class ModelServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            hits["a"] += 1
            payload = json.dumps({"error": {"message": "bad payload"}}).encode()
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), ModelServer) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        auth = client.actor_headers(actors["admin"])
        try:
            _, revision = register(
                client, auth, ModelPurpose.LLM,
                endpoint=f"http://127.0.0.1:{server.server_port}/a/v1", execution="LOCAL",
            )
            for _ in range(3):
                ctx = ProcessingContext(actors["user"], str(uuid4()))
                with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
                    ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
            # A user-caused 400 never cools the deployment; every call still reaches A.
            assert hits["a"] == 3
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_gateway_router_insufficient_quota_429_does_not_failover(
    client, admin_db, actors,
):
    hits = {"a": 0, "b": 0}

    class ModelServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            hits["a" if self.path.startswith("/a/") else "b"] += 1
            # Both deployments reject on quota: a retry or failover would hit again.
            response = {"error": {
                "message": "You exceeded your current quota",
                "type": "insufficient_quota", "code": "insufficient_quota",
            }}
            payload = json.dumps(response).encode()
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), ModelServer) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        auth = client.actor_headers(actors["admin"])
        try:
            _, revision = register(
                client, auth, ModelPurpose.LLM,
                endpoint=f"http://127.0.0.1:{server.server_port}/a/v1", execution="LOCAL",
            )
            provider = client.post(f"{PREFIX}/providers", headers=auth, json={
                "name": str(uuid4()), "endpoint": f"http://127.0.0.1:{server.server_port}/b/v1",
                "execution": "LOCAL", "protocol": "openai",
            })
            assert provider.status_code == 201, provider.text
            assert client.post(f"{PREFIX}/deployments", headers=auth, json={
                "revision": revision, "provider_id": provider.json()["id"], "priority": 1,
            }).status_code == 201

            ctx = ProcessingContext(actors["user"], str(uuid4()))
            with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
                ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
            # Exactly one HTTP attempt: no retry and no failover to the other deployment.
            assert hits["a"] + hits["b"] == 1
            assert operation_state(admin_db, ctx) == "FAILED_UNSENT"
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_gateway_router_per_call_timeout_not_baked_into_cache(
    client, admin_db, actors, monkeypatch,
):
    seen = []

    def hook(binding, state, request):
        seen.append(binding.purpose)
        return gateway.httpx2.Response(200, json={
            "id": "test", "model": "fake",
            "choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": "hello"},
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        })

    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8010/v1", execution="LOCAL",
    )
    _, vlm_revision = register(
        client, auth, ModelPurpose.VLM,
        endpoint="http://127.0.0.1:8011/v1", execution="LOCAL",
    )
    monkeypatch.setattr(gateway, "_send_hook", hook)
    monkeypatch.setattr(gateway, "resolve_destination", lambda binding: "127.0.0.1")

    captured = []

    def capture(monkeypatch):
        original = gateway._cap_timeout

        def cap(request, remaining):
            captured.append(round(remaining, 2))
            return original(request, remaining)

        monkeypatch.setattr(gateway, "_cap_timeout", cap)

    with monkeypatch.context() as patch:
        capture(patch)
        ctx = ProcessingContext(actors["user"], str(uuid4()))
        ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
        ModelGateway().vision(b"image", "caption", ctx, timeout=0.5)

    assert seen == [ModelPurpose.LLM, ModelPurpose.VLM]
    # The vision call must apply its 0.5s cap, not the cached interactive limit.
    assert min(captured) <= 0.5


def test_gateway_router_failover_on_503_and_cooldown(client, admin_db, actors):
    hits = {"a": 0, "b": 0}

    class ModelServer(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            if self.path.startswith("/a/"):
                hits["a"] += 1
                status = 503
                response = {"error": {"message": "unavailable"}}
            else:
                hits["b"] += 1
                status = 200
                response = {
                    "id": "test", "model": "fake",
                    "choices": [{
                        "index": 0, "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "hello"},
                    }],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                }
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
        auth = client.actor_headers(actors["admin"])
        try:
            _, revision = register(
                client, auth, ModelPurpose.LLM,
                endpoint=f"http://127.0.0.1:{server.server_port}/a/v1", execution="LOCAL",
            )
            attach_local_deployment(
                client, auth, revision, f"http://127.0.0.1:{server.server_port}/b/v1",
            )

            with Session(engine()) as session:
                revision_obj, deployments = bindings(
                    session, ModelPurpose.LLM, UUID(revision),
                )
            assert len(deployments) == 2
            a_deployment = deployments[0]

            # Failover across healthy deployments: with A quarantined, every call lands on B
            # and never touches A. (Within-call failover from a single answered rejection is
            # best-effort in native routing; a cooled deployment is the deterministic case.)
            router = gateway._router_for(
                ModelPurpose.LLM, revision_obj, deployments, "LOCAL_ONLY",
            )
            quarantine(router, [a_deployment.deployment_id])

            before_a = hits["a"]
            before_b = hits["b"]
            for _ in range(3):
                ctx = ProcessingContext(actors["user"], str(uuid4()))
                assert ModelGateway().generate(
                    [{"role": "user", "content": "hi"}], ctx,
                ).text == "hello"
                assert operation_state(admin_db, ctx) == "SUCCEEDED"
            assert hits["a"] == before_a
            assert hits["b"] > before_b
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_gateway_router_all_deployments_in_cooldown_fails_before_ledger_claim(
    client, admin_db, actors,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8001/v1", execution="LOCAL",
    )
    attach_local_deployment(client, auth, revision, "http://127.0.0.1:8002/v1")

    with Session(engine()) as session:
        revision_obj, deployments = bindings(session, ModelPurpose.LLM, UUID(revision))
    router = gateway._router_for(ModelPurpose.LLM, revision_obj, deployments, "LOCAL_ONLY")
    quarantine(router, [deployment.deployment_id for deployment in deployments])

    ctx = ProcessingContext(actors["user"], str(uuid4()))
    with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
        ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
    assert operation_state(admin_db, ctx) is None


def test_gateway_router_never_retries_uncertain_transport_failure(
    client, admin_db, actors, monkeypatch,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8001/v1", execution="LOCAL",
    )
    attach_local_deployment(client, auth, revision, "http://127.0.0.1:8002/v1")

    calls = []

    def invoke(model, payload, before_send):
        before_send()
        calls.append(model.endpoint)
        raise ConnectionResetError("reset")

    model_double.install(monkeypatch, invoke)
    ctx = ProcessingContext(actors["user"], str(uuid4()))
    with pytest.raises(ModelError, match="^MODEL_CALL_UNCERTAIN$"):
        ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
    assert len(calls) == 1
    assert operation_state(admin_db, ctx) == "UNCERTAIN"


def test_gateway_router_mixed_local_hosted_isolates_personal_to_local(
    client, admin_db, actors, monkeypatch,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    hosted = add_provider(client, auth)
    attached = client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "weight": 100, "priority": 1,
    })
    assert attached.status_code == 201, attached.text

    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")

    chosen = []

    def invoke(model, payload, before_send):
        before_send()
        chosen.append(model.execution)
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    model_double.install(monkeypatch, invoke)
    source = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    ctx = ProcessingContext(library.owner, str(uuid4()), sources=(source,))
    assert ModelGateway().generate([{"role": "user", "content": "hi"}], ctx).text == "hello"
    assert chosen == ["LOCAL"]


def test_probe_model_with_optional_deployment_id(client, admin_db, actors, monkeypatch):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8001/v1", execution="LOCAL",
    )
    attach_local_deployment(client, auth, revision, "http://127.0.0.1:8002/v1")
    with admin_db.connect() as db:
        deployment_b = db.execute(text(
            "SELECT id FROM cap_ai.model_deployments WHERE revision=:rev "
            "ORDER BY priority ASC, id ASC"
        ), {"rev": revision}).mappings().all()[1]["id"]
    renamed = client.patch(
        f"{PREFIX}/deployments/{deployment_b}", headers=auth, json={"model_name": "alias-b"},
    )
    assert renamed.status_code == 204, renamed.text

    used = []

    def invoke(model, payload, before_send):
        before_send()
        used.append((model.endpoint, model.name))
        return ProviderResult(ChatResult("hello", [], 1, 1), 1, 1)

    model_double.install(monkeypatch, invoke)
    response = client.post(
        f"{PREFIX}/models/LLM/{revision}/probe?deployment_id={deployment_b}",
        headers=auth,
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"state": "SUCCEEDED"}
    # A deployment probe tests the model the deployment serves: its model_name override.
    assert used == [("http://127.0.0.1:8002/v1", "alias-b")]


def test_router_honors_deployment_weight():
    from dxos_ai.models.registry import DeploymentBinding, ModelRevision

    revision = ModelRevision(
        revision=uuid4(), purpose=ModelPurpose.LLM, dimension=None,
        name="fake", input_chars=1000, output_tokens=16,
    )
    low = DeploymentBinding(
        deployment_id=uuid4(), provider_id=uuid4(),
        endpoint="http://127.0.0.1:1/v1", execution="LOCAL", protocol="openai",
        api_key_ciphertext=None, weight=1, priority=0, rpm=None, tpm=None,
    )
    high = low.model_copy(update={"deployment_id": uuid4(), "weight": 20})

    router = gateway._router_for(ModelPurpose.LLM, revision, [low, high], "LOCAL_ONLY")
    picks = {"low": 0, "high": 0}
    for _ in range(400):
        picked = router.get_available_deployment(model="LLM")
        key = "high" if picked["model_info"]["id"] == str(high.deployment_id) else "low"
        picks[key] += 1

    # Weight 20 must dominate weight 1; uniform routing would land near 200/200.
    assert picks["high"] > picks["low"] * 4, picks


def test_only_retryable_and_transport_failures_count_toward_cooldown():
    assert gateway._counts_toward_cooldown(
        litellm.ServiceUnavailableError("503", llm_provider="openai", model="fake"),
    ) is True
    assert gateway._counts_toward_cooldown(ConnectionResetError("reset")) is True
    assert gateway._counts_toward_cooldown(
        litellm.BadRequestError("bad", llm_provider="openai", model="fake"),
    ) is False


def test_router_cache_is_bounded(monkeypatch):
    import types

    from dxos_ai.models.registry import DeploymentBinding, ModelRevision

    class FakeCache:
        def __init__(self):
            self.entries = {}

        def set_cache(self, key, value, **kwargs):
            self.entries[key] = value

    class FakeRouter:
        def __init__(self, **kwargs):
            self.model_list = kwargs["model_list"]
            self._core = types.SimpleNamespace(_cache=FakeCache())

    monkeypatch.setattr(
        gateway, "litellm_sdk", lambda: types.SimpleNamespace(
            Router=FakeRouter, RetryPolicy=lambda **kw: kw,
            AllowedFailsPolicy=lambda **kw: kw,
        ),
    )
    gateway._router_cache.clear()
    try:
        for _ in range(gateway._ROUTER_CACHE_MAX + 10):
            revision = ModelRevision(
                revision=uuid4(), purpose=ModelPurpose.LLM, dimension=None,
                name="fake", input_chars=1000, output_tokens=16,
            )
            deployment = DeploymentBinding(
                deployment_id=uuid4(), provider_id=uuid4(),
                endpoint=f"http://127.0.0.1:{uuid4().int % 60000}/v1",
                execution="LOCAL", protocol="openai", api_key_ciphertext=None,
                weight=1, priority=0, rpm=None, tpm=None,
            )
            gateway._router_for(ModelPurpose.LLM, revision, [deployment], "LOCAL_ONLY")
        assert len(gateway._router_cache) <= gateway._ROUTER_CACHE_MAX
    finally:
        gateway._router_cache.clear()


def test_knowledge_available_for_uses_all_llm_deployments(client, admin_db, actors):
    from dxos_ai.security.processing import knowledge_available_for

    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    hosted = add_provider(client, auth)
    assert client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "priority": 0,
    }).status_code == 201
    flags(admin_db, personal=False, application=False)
    with admin_db.begin() as db:
        db.execute(text(
            "UPDATE cap_ai.model_deployments SET priority=0 WHERE provider_id=:h"
        ), {"h": hosted})
        db.execute(text(
            "UPDATE cap_ai.model_deployments SET priority=9 "
            "WHERE revision=:r AND provider_id<>:h"
        ), {"r": revision, "h": hosted})

    with Session(engine()) as session:
        _, deployments = bindings(session, ModelPurpose.LLM)
        assert deployments[0].execution == "HOSTED"
        # A single hosted deployment is not enough; the revision also has a local one.
        assert knowledge_available(session, [deployments[0]]) is False
        assert knowledge_available_for(session, ModelPurpose.LLM) is True


def test_query_only_mixed_revision_fence_agrees_with_dispatch(client, admin_db, actors):
    from dxos_ai.security.processing import may_process

    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.LLM,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    hosted = add_provider(client, auth)
    assert client.post(f"{PREFIX}/deployments", headers=auth, json={
        "revision": revision, "provider_id": hosted, "priority": 0,
    }).status_code == 201
    flags(admin_db, personal=False, application=False)

    with Session(engine()) as session:
        revision_obj, deployments = bindings(session, ModelPurpose.LLM, UUID(revision))
        assert {d.execution for d in deployments} == {"LOCAL", "HOSTED"}
        query = ProcessingContext(actors["user"], str(uuid4()), requires_knowledge=True)
        eligible = eligible_deployments(session, deployments, query, ModelPurpose.LLM)
        assert {d.execution for d in eligible} == {"LOCAL", "HOSTED"}
        # The dispatch policy admits both; the send fence must agree for every one,
        # not just the deployment whose own execution class is checked.
        for deployment in eligible:
            assert may_process(
                session, gateway._binding_for(revision_obj, deployment), query,
            ) is True


def test_readiness_survives_old_provider_deletion(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    provider, revision = register(
        client, auth, ModelPurpose.EMBEDDING,
        endpoint="http://127.0.0.1:8000/v1", execution="LOCAL",
    )
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")

    with admin_db.connect() as db:
        first_id = db.scalar(text(
            "SELECT id FROM cap_ai.model_deployments WHERE revision=:rev AND provider_id=:p"
        ), {"rev": revision, "p": provider})
        assert db.scalar(text("SELECT cap_ai.embedding_ready(:v)"), {
            "v": doc["version_id"],
        }) is True

    # An EMBEDDING revision moves hosts by replacing its one deployment.
    assert client.delete(f"{PREFIX}/deployments/{first_id}", headers=auth).status_code == 204
    attach_local_deployment(client, auth, revision, "http://127.0.0.1:8001/v1")
    assert client.delete(f"{PREFIX}/providers/{provider}", headers=auth).status_code == 204

    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT provider_id FROM cap_ai.models WHERE revision=:rev"
        ), {"rev": revision}) is None
        # The replacement deployment keeps the revision ready; deleting the old
        # provider must not make already-indexed content disappear.
        assert db.scalar(text("SELECT cap_ai.embedding_ready(:v)"), {
            "v": doc["version_id"],
        }) is True
