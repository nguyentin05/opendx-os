# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import pytest
from sqlalchemy import text
from test_runtime_knowledge import seed_runtime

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


def test_empty_app_and_manage_without_read(client, actors, runtime):
    args, manager, reader, payload = runtime
    route = f"{PREFIX}/app-knowledge?app_id={args['app']}"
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
