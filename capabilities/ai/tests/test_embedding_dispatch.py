# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import os

import pytest
from sqlalchemy import create_engine, text
from test_embedding_readiness import bind_embedding
from test_knowledge_access import publish, register_file, seed_app, seed_file
from test_retrieval import active_chunk

from dxos_ai.database import postgres_url
from dxos_ai.dispatch import publish_pending_jobs
from dxos_ai.knowledge import ingestion


@pytest.fixture
def sends(admin_db, monkeypatch):
    monkeypatch.setenv("AI_BROKER_URL", os.environ["AI_TEST_BROKER_URL"])
    from dxos_ai.worker import app

    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL WHERE purpose='EMBEDDING'"))
        db.execute(text("""
            INSERT INTO cap_ai.processing_settings(singleton)
            VALUES (true) ON CONFLICT (singleton) DO UPDATE
            SET allow_hosted_personal=false, allow_hosted_application=false
        """))
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET next_dispatch_at=now()+interval '1 hour',
                state=CASE WHEN state='READY' THEN 'FAILED' ELSE state END
        """))
    dispatched = []
    monkeypatch.setattr(app, "send_task", lambda name, *, args, retry: dispatched.extend(args))
    return dispatched


def flags(admin_db, personal=False, application=False):
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.processing_settings
            SET allow_hosted_personal=:personal, allow_hosted_application=:application
        """), {"personal": personal, "application": application})


def register_personal(client, admin_db, actors):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    return register_file(
        client, library.owner, seed_file(admin_db, library.app, library.owner),
    )


def job_row(admin_db, doc):
    with admin_db.connect() as db:
        return db.execute(text("SELECT * FROM cap_ai.ingestion_jobs WHERE id=:id"),
                          {"id": doc["job_id"]}).one()


def due(admin_db, doc):
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.ingestion_jobs SET next_dispatch_at=now() WHERE id=:id"),
                   {"id": doc["job_id"]})


def test_missing_model_waits_without_dispatch_or_attempt(
    client, admin_db, actors, sends, monkeypatch,
):
    worker_db = create_engine(postgres_url(os.environ["AI_TEST_WORKER_DATABASE_URL"]))
    monkeypatch.setattr(ingestion, "engine", lambda: worker_db)
    doc = register_personal(client, admin_db, actors)
    assert publish_pending_jobs() == 0
    row = job_row(admin_db, doc)
    assert row.state == "PENDING" and row.error_code == "MODEL_UNAVAILABLE"
    assert row.attempts == row.publish_attempts == 0
    assert ingestion.claim_job(row.id) is None
    assert not sends
    with admin_db.begin() as db:
        _, revision = bind_embedding(db)
    due(admin_db, doc)
    assert publish_pending_jobs() == 1
    assert sends == [doc["job_id"]]
    assert ingestion.claim_job(row.id) is not None
    assert job_row(admin_db, doc).target_embedding_revision == revision
    worker_db.dispose()


def test_policy_wait_and_flag_wakes_job(client, admin_db, actors, sends):
    doc = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        bind_embedding(db, "HOSTED")
    assert publish_pending_jobs() == 0
    assert job_row(admin_db, doc).error_code == "MODEL_PROCESSING_DENIED"
    flags(admin_db, personal=True)
    due(admin_db, doc)
    assert publish_pending_jobs() == 1
    assert publish_pending_jobs() == 0
    assert sends == [doc["job_id"]]


def test_local_embedding_does_not_wait_on_flags(client, admin_db, actors, sends):
    doc = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        bind_embedding(db)
    flags(admin_db, personal=False, application=False)
    due(admin_db, doc)
    assert publish_pending_jobs() == 1
    assert sends == [doc["job_id"]]


def test_application_embedding_needs_application_flag(client, admin_db, actors, sends, monkeypatch):
    app = seed_app(admin_db, actors["user"], actors["other"], mode="ROLE")
    assert publish(client, app.app, monkeypatch).status_code == 204
    with admin_db.begin() as db:
        bind_embedding(db, "HOSTED")
        job = {"job_id": db.scalar(text("""
            SELECT j.id FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.documents d ON d.desired_version=j.version_id WHERE d.app_id=:app
        """), {"app": app.app})}
    flags(admin_db, personal=True, application=False)
    assert publish_pending_jobs() == 0
    assert job_row(admin_db, job).error_code == "MODEL_PROCESSING_DENIED"
    flags(admin_db, personal=False, application=True)
    due(admin_db, job)
    assert publish_pending_jobs() == 1
    assert sends == [str(job["job_id"])]


def test_model_switch_requeues_stale_ready_jobs(client, admin_db, actors, sends):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.ingestion_jobs SET state='READY' WHERE id=:id"),
                   {"id": doc["job_id"]})
        bind_embedding(db)
    assert publish_pending_jobs() == 1
    assert publish_pending_jobs() == 0
    assert sends == [doc["job_id"]]
    with admin_db.connect() as db:
        assert db.execute(text("""
            SELECT status,indexed_embedding_revision,chunk_count FROM cap_ai.document_versions
            WHERE id=:ver
        """), {"ver": doc["version_id"]}).one() == ("PENDING", None, 1)


def test_waiting_job_does_not_starve_eligible_job(client, admin_db, actors, sends, monkeypatch):
    app = seed_app(admin_db, actors["user"], actors["other"], mode="ROLE")
    assert publish(client, app.app, monkeypatch).status_code == 204
    withdrawn = register_personal(client, admin_db, actors)
    eligible = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        waiting = {"job_id": db.scalar(text("""
            SELECT j.id FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.documents d ON d.desired_version=j.version_id
            WHERE d.app_id=:app
        """), {"app": app.app})}
        bind_embedding(db, "HOSTED")
        flags(admin_db, personal=True)
        # Also exercise the existing dispatcher path for a withdrawn source.
        db.execute(text("""
            UPDATE cap_ai.documents SET deleted_at=now(),revision=revision+1 WHERE id=:doc
        """), {"doc": withdrawn["document_id"]})
    assert publish_pending_jobs() == 1
    assert sends == [eligible["job_id"]]
    assert job_row(admin_db, waiting).error_code == "MODEL_PROCESSING_DENIED"
    assert job_row(admin_db, withdrawn).error_code == "SOURCE_UNAVAILABLE"


def test_disable_reenable_same_revision_reuses_index(client, admin_db, actors, sends):
    app = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    with admin_db.begin() as db:
        provider, revision = bind_embedding(db)
    doc = active_chunk(client, admin_db, app.app, app.owner, "maintenance", revision=revision)
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.ingestion_jobs SET state='READY' WHERE id=:id"),
                   {"id": doc["job_id"]})
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=false WHERE id=:id"),
                   {"id": provider})
        assert not db.scalar(text("SELECT cap_ai.embedding_ready(:ver)"),
                             {"ver": doc["version_id"]})
    assert publish_pending_jobs() == 0
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=true WHERE id=:id"),
                   {"id": provider})
        assert db.scalar(text("SELECT cap_ai.embedding_ready(:ver)"),
                         {"ver": doc["version_id"]})
    assert publish_pending_jobs() == 0
    assert not sends and job_row(admin_db, doc).state == "READY"


def test_expired_exhausted_delivery_reports_uncertainty(client, admin_db, actors, sends):
    from hashlib import sha256

    doc = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        _, revision = bind_embedding(db)
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='INDEXING',publish_attempts=8,
                lease_until=now()-interval '1 second',target_embedding_revision=:rev
            WHERE id=:job
        """), {"job": doc["job_id"], "rev": revision})
        key = sha256(f"EMBEDDING:ingest:{doc['job_id']}:embedding:{revision}:0:0".encode())
        db.execute(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES (:key,:rev,'EMBEDDING','SUCCEEDED')
        """), {"key": key.hexdigest(), "rev": revision})
    assert publish_pending_jobs() == 0
    row = job_row(admin_db, doc)
    assert not sends and row.state == "FAILED" and row.error_code == "MODEL_CALL_UNCERTAIN"
