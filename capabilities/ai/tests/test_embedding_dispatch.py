# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import os

import pytest
from sqlalchemy import create_engine, text
from test_embedding_readiness import bind_embedding
from test_knowledge_access import register_file, seed_app, seed_file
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
            UPDATE cap_ai.ingestion_jobs SET next_dispatch_at=now()+interval '1 hour',
                state=CASE WHEN state='READY' THEN 'FAILED' ELSE state END
        """))
    dispatched = []
    monkeypatch.setattr(app, "send_task", lambda name, *, args, retry: dispatched.extend(args))
    return dispatched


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


def test_policy_wait_and_approval_wake_job(client, admin_db, actors, sends):
    doc = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        _, revision = bind_embedding(db, "HOSTED")
    assert publish_pending_jobs() == 0
    assert job_row(admin_db, doc).error_code == "MODEL_PROCESSING_DENIED"
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.processing_policies(data_class,purpose,revision,decision)
            VALUES ('PERSONAL','EMBEDDING',:rev,'ALLOW')
        """), {"rev": revision})
    due(admin_db, doc)
    assert publish_pending_jobs() == 1
    assert publish_pending_jobs() == 0
    assert sends == [doc["job_id"]]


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
