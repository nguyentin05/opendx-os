# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_knowledge_access import seed_app
from test_model_gateway import flags, register
from test_retrieval import active_chunk

from dxos_ai.database import engine
from dxos_ai.knowledge.access import ingestion_eligibility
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


def test_mixed_deployments_knowledge_available_and_ingestion_eligible(
    client, admin_db, actors,
):
    auth = client.actor_headers(actors["admin"])
    _, revision = register(
        client, auth, ModelPurpose.EMBEDDING,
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
        bound, deployments = bindings(session, ModelPurpose.EMBEDDING)
        assert {d.execution for d in deployments} == {"LOCAL", "HOSTED"}
        assert knowledge_available(session, deployments) is True
        assert ingestion_eligibility(session, UUID(doc["version_id"])) == (
            bound.revision, None,
        )
