# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from sqlalchemy import text
from test_embedding_dispatch import job_row
from test_embedding_readiness import bind_embedding
from test_knowledge_access import publish, register_file, seed_app, seed_file

PREFIX = "/api/cap/ai"


def retry(client, actor, doc, accept=False):
    return client.post(
        f"{PREFIX}/documents/{doc['document_id']}/retry",
        headers=client.actor_headers(actor) | {"If-Match": f'"{doc["revision"]}"'},
        json={"accept_uncertain": accept},
    )


def failed(db, doc, code):
    db.execute(text("""
        UPDATE cap_ai.ingestion_jobs SET state='FAILED',error_code=:code,attempts=3
        WHERE version_id=:version
    """), {"version": doc["version_id"], "code": code})
    db.execute(text("""
        UPDATE cap_ai.document_versions SET status='FAILED',chunk_count=2 WHERE id=:version
    """), {"version": doc["version_id"]})


def test_owner_retry_preserves_progress(client, admin_db, actors):
    source = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = register_file(
        client, source.owner, seed_file(admin_db, source.app, source.owner),
    )
    with admin_db.begin() as db:
        _, revision = bind_embedding(db)
        failed(db, doc, "MODEL_CALL_UNCERTAIN")
        db.execute(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,embedding,dimension,model_revision
            ) VALUES (:ver,0,'first','{}','[0,1]',2,:rev),(:ver,1,'second','{}',NULL,NULL,NULL)
        """), {"ver": doc["version_id"], "rev": revision})
    assert retry(client, actors["admin"], doc, True).status_code == 404
    assert retry(client, source.owner, doc | {"revision": 2}, True).status_code == 409
    assert retry(client, source.owner, doc).status_code == 409
    headers = client.actor_headers(source.owner)

    def progress():
        return client.get(f"{PREFIX}/documents", headers=headers).json()["documents"][0]

    assert progress()["can_retry"] and progress()["embedded_chunks"] == 1
    assert progress()["total_chunks"] == 2
    assert retry(client, source.owner, doc, True).status_code == 204
    row = job_row(admin_db, doc)
    assert row.state == "PENDING" and row.embedding_attempt == 1 and row.attempts == 0
    assert progress()["embedded_chunks"] == 1 and not progress()["can_retry"]
    assert retry(client, source.owner, doc, True).status_code == 409
    assert job_row(admin_db, doc).embedding_attempt == 1
    with admin_db.begin() as db:
        bind_embedding(db)
    assert progress()["embedded_chunks"] == 0


def test_admin_indexing_failures_exclude_private_and_withdrawn(
    client, admin_db, actors, monkeypatch,
):
    source = seed_app(admin_db, actors["user"], actors["other"], mode="ROLE")
    doc = register_file(client, source.owner, seed_file(admin_db, source.app, source.owner))
    assert publish(client, source.app, monkeypatch).status_code == 204
    with admin_db.begin() as db:
        failed(db, doc, "INGESTION_UNAVAILABLE")
        app_doc = db.execute(text("""
            SELECT id AS document_id,desired_version AS version_id,revision
            FROM cap_ai.documents WHERE app_id=:app AND source_id IS NOT NULL
        """), {"app": source.app}).mappings().one()
        failed(db, app_doc, "INGESTION_UNAVAILABLE")

    def failures(actor):
        return client.get(f"{PREFIX}/app-indexing-failures", headers=client.actor_headers(actor))

    assert failures(source.owner).status_code == 403
    [item] = failures(actors["admin"]).json()["failures"]
    assert item == {
        "app_id": source.app, "source_id": "handbook", "document_id": str(app_doc["document_id"]),
        "revision": app_doc["revision"], "error_code": "INGESTION_UNAVAILABLE",
    }
    assert retry(client, source.owner, app_doc).status_code == 404
    assert retry(client, actors["admin"], app_doc).status_code == 204
    with admin_db.begin() as db:
        failed(db, app_doc, "INGESTION_UNAVAILABLE")
        db.execute(text("UPDATE core.apps SET status='Removed' WHERE app_id=:app"),
                   {"app": source.app})
    assert not failures(actors["admin"]).json()["failures"]


def test_legacy_failed_delivery_requires_uncertain_confirmation(client, admin_db, actors):
    from hashlib import sha256

    source = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = register_file(
        client, source.owner, seed_file(admin_db, source.app, source.owner),
    )
    with admin_db.begin() as db:
        _, revision = bind_embedding(db)
        failed(db, doc, "INGESTION_DELIVERY_UNAVAILABLE")
        db.execute(text("""
            UPDATE cap_ai.document_versions SET chunk_count=NULL WHERE id=:ver
        """), {"ver": doc["version_id"]})
        key = sha256(f"EMBEDDING:ingest:{doc['job_id']}:embedding:0".encode()).hexdigest()
        db.execute(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES (:key,:rev,'EMBEDDING','MAY_HAVE_SENT')
        """), {"key": key, "rev": revision})
    response = client.get(f"{PREFIX}/documents", headers=client.actor_headers(source.owner))
    assert response.json()["documents"][0]["error_code"] == "MODEL_CALL_UNCERTAIN"
    assert retry(client, source.owner, doc).status_code == 409
    assert retry(client, source.owner, doc, True).status_code == 204
