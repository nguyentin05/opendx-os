# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import pytest
from sqlalchemy import text
from test_runtime_knowledge import seed_runtime

from dxos_ai.config import settings
from dxos_ai.security.identity import Actor

PREFIX = "/api/cap/ai"


@pytest.fixture
def runtime(admin_db, actors, client):
    with admin_db.begin() as db:
        args = seed_runtime(db, actors["user"].user_id, actors["other"].user_id)
        db.execute(text("UPDATE cap_ai.documents SET desired_version=NULL WHERE id=:doc"), args)
        db.execute(text("DELETE FROM cap_ai.document_versions WHERE id=:ver"), args)
        db.execute(text("DELETE FROM cap_ai.documents WHERE id=:doc"), args)
    manager = client.actor_headers(Actor(args["actor"], args["manage"], actors["user"].expires_at))
    reader = client.actor_headers(Actor(args["reader"], args["read"], actors["other"].expires_at))
    payload = {"file_id": str(args["file"]), "access": {
        "mode": "RESTRICTED", "allowedRoles": [args["read"]],
    }}
    return args, manager, reader, payload


def test_app_registration_requires_clean_owned_upload_and_manage(client, admin_db, runtime):
    args, manager, reader, payload = runtime
    assert client.post(f"{PREFIX}/documents", headers=reader, json=payload).status_code == 404
    assert client.post(f"{PREFIX}/documents", headers=manager, json={
        "file_id": payload["file_id"],
    }).status_code == 404
    with admin_db.begin() as db:
        db.execute(text("UPDATE core.files SET scan_status='QUARANTINED' WHERE id=:file"), args)
    pending = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert pending.status_code == 422 and pending.json()["error"]["code"] == "FILE_NOT_SCANNED"
    with admin_db.begin() as db:
        db.execute(text("UPDATE core.files SET scan_status='CLEAN' WHERE id=:file"), args)
    invalid = payload | {"access": {"mode": "ROLE", "allowedRoles": ["role_operator"]}}
    assert client.post(f"{PREFIX}/documents", headers=manager, json=invalid).status_code == 422
    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201, created.text
    second = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert second.json() == created.json()
    other_acl = payload | {"access": payload["access"] | {"mode": "ROLE"}}
    assert client.post(f"{PREFIX}/documents", headers=manager, json=other_acl).status_code == 409


def test_empty_app_and_manage_without_read(client, actors, runtime, monkeypatch):
    args, manager, reader, payload = runtime
    route = f"{PREFIX}/app-knowledge?app_id={args['app']}"
    # A manager may upload only while the upload switch is on.
    assert client.get(route, headers=manager).json()["can_upload"] is False
    monkeypatch.setenv("RAG_APP_KNOWLEDGE_UPLOAD_ENABLED", "true")
    settings.cache_clear()
    response = client.get(route, headers=manager)
    assert response.status_code == 200, response.text
    assert response.json()["can_upload"] is True
    assert response.json()["sources"] == []
    assert client.get(route, headers=reader).json()["can_upload"] is False
    assert client.get(route, headers=client.actor_headers(actors["admin"])).status_code == 404
    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201, created.text
    [row] = client.get(route, headers=manager).json()["sources"]
    assert row["manageable"] and row["title"] is None
    assert row["error_code"] is None and not row["can_retry"]
    assert "runtime.md" not in str(row)
    assert client.get(route, headers=reader).json()["sources"] == []


def test_app_acl_grant_revoke_revision(client, runtime):
    args, manager, reader, payload = runtime
    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201, created.text
    doc = f"{PREFIX}/documents/{created.json()['document_id']}"

    def matching(rev):
        return manager | {"If-Match": f'"{rev}"'}

    assert client.post(doc + "/grants", headers=matching(1), json={
        "user_id": str(args["reader"]),
    }).status_code == 204
    orig = doc + "/original"
    assert client.get(orig, headers=reader, follow_redirects=False).status_code == 307
    role = {"access": payload["access"] | {"mode": "ROLE"}}
    assert client.patch(doc + "/access", headers=matching(1), json=role).status_code == 409
    assert client.patch(doc + "/access", headers=matching(2), json=role).status_code == 204
    assert client.patch(doc + "/access", headers=matching(3), json={
        "access": payload["access"],
    }).status_code == 204
    assert client.get(orig, headers=reader, follow_redirects=False).status_code == 404
    assert client.delete(doc, headers=matching(3)).status_code == 409
    assert client.delete(doc, headers=matching(4)).status_code == 204
    assert client.post(f"{PREFIX}/documents", headers=manager, json=payload).status_code == 409


def test_knowledge_read_validation_checks_service_and_current_acl(
    client, actors, runtime, monkeypatch,
):
    from time import time
    from uuid import uuid4

    from dxos_ai.config import settings

    args, manager, reader, payload = runtime
    service = Actor(uuid4(), "role_auditor", time() + 1800)
    monkeypatch.setenv("RAG_FILE_SERVICE_SUBJECT", str(service.user_id))
    settings.cache_clear()
    service_headers = client.actor_headers(service)
    del service_headers["X-Hasura-Role"]

    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201
    doc = created.json()
    route = "/internal/v1/knowledge-file-access/validate"
    body = {"file_id": str(args["file"]), "actor_id": str(args["reader"]), "role": args["read"]}
    admin_headers = client.actor_headers(actors["admin"])
    assert client.post(route, headers=admin_headers, json=body).status_code == 403
    assert client.post(route, headers=service_headers, json=body).status_code == 404
    path = f"{PREFIX}/documents/{doc['document_id']}/grants"
    assert client.post(path, headers=manager | {"If-Match": '"1"'}, json={
        "user_id": str(args["reader"]),
    }).status_code == 204
    access = client.post(route, headers=service_headers, json=body)
    assert access.status_code == 200, access.text
    assert access.json() == {
        "file_id": str(args["file"]), "document_id": doc["document_id"],
        "version_id": doc["version_id"], "app_id": args["app"],
        "read_policy": "APP_KNOWLEDGE", "sha256": args["hash"],
    }
    assert client.delete(
        path + "/" + str(args["reader"]), headers=manager | {"If-Match": '"2"'},
    ).status_code == 204
    assert client.post(route, headers=service_headers, json=body).status_code == 404


def test_application_grant_and_acl_use_one_current_revision(client, runtime):
    from concurrent.futures import ThreadPoolExecutor

    args, manager, _, payload = runtime
    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201
    doc = f"{PREFIX}/documents/{created.json()['document_id']}"
    headers = manager | {"If-Match": '"1"'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        grant = pool.submit(client.post, doc + "/grants", headers=headers, json={
            "user_id": str(args["reader"]),
        })
        patch = pool.submit(client.patch, doc + "/access", headers=headers, json={
            "access": payload["access"] | {"mode": "ROLE"},
        })
        assert sorted([grant.result().status_code, patch.result().status_code]) == [204, 409]
    assert client.get(doc + "/grant-management", headers=manager).json()["revision"] == 2


def test_application_worker_proof_expires_with_the_lease_and_document(
    client, admin_db, runtime, monkeypatch,
):
    from hashlib import sha256
    from time import time
    from uuid import uuid4

    from dxos_ai.config import settings

    args, manager, _, payload = runtime
    created = client.post(f"{PREFIX}/documents", headers=manager, json=payload)
    assert created.status_code == 201
    doc = created.json()
    token = uuid4().hex
    lease, worker = uuid4(), uuid4()
    service = Actor(uuid4(), "role_auditor", time() + 1800)
    monkeypatch.setenv("RAG_FILE_SERVICE_SUBJECT", str(service.user_id))
    monkeypatch.setenv("RAG_WORKER_SERVICE_SUBJECT", str(worker))
    settings.cache_clear()
    headers = client.actor_headers(service)
    del headers["X-Hasura-Role"]
    params = {"job": doc["job_id"], "lease": lease, "digest": sha256(token.encode()).hexdigest()}
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='INDEXING',lease_token=:lease,
                lease_until=clock_timestamp()+interval '1 minute',delegation_hash=:digest
            WHERE id=:job
        """), params)
    route = "/internal/v1/source-delegations/validate"
    body = {"token": token, "worker_id": str(worker), "source_id": payload["file_id"]}
    assert client.post(route, headers=headers, json=body | {
        "worker_id": str(uuid4()),
    }).status_code == 404
    proof = client.post(route, headers=headers, json=body)
    assert proof.status_code == 200, proof.text
    assert proof.json() | {"expires_at": None} == {
        "source_kind": "UPLOAD", "source_id": payload["file_id"], "owner_id": str(args["actor"]),
        "sha256": args["hash"], "app_id": args["app"], "read_policy": "APP_KNOWLEDGE",
        "document_id": doc["document_id"], "version_id": doc["version_id"],
        "job_id": doc["job_id"], "lease_id": str(lease), "worker_id": str(worker),
        "expires_at": None,
    }
    assert client.delete(
        f"{PREFIX}/documents/{doc['document_id']}", headers=manager | {"If-Match": '"1"'},
    ).status_code == 204
    assert client.post(route, headers=headers, json=body).status_code == 404
