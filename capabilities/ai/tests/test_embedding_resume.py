# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from hashlib import sha256
from uuid import UUID

import pytest
from sqlalchemy import create_engine, text
from test_embedding_dispatch import due, job_row, register_personal
from test_embedding_readiness import bind_embedding

from dxos_ai.database import postgres_url
from dxos_ai.knowledge import ingestion, parser
from dxos_ai.models import gateway
from dxos_ai.models.gateway import EmbeddingResult, ProviderResult


@pytest.fixture
def indexing(client, admin_db, actors, monkeypatch):
    import os

    doc = register_personal(client, admin_db, actors)
    with admin_db.begin() as db:
        _, revision = bind_embedding(db)
    worker_db = create_engine(postgres_url(os.environ["AI_TEST_WORKER_DATABASE_URL"]))
    monkeypatch.setattr(ingestion, "engine", lambda: worker_db)
    monkeypatch.setattr(gateway, "engine", lambda: worker_db)
    chunks = [parser.Chunk(f"chunk {i}", (), (), ()) for i in range(9)]
    parses = []

    def parse(*args, **kwargs):
        parses.append(True)
        return parser.ParsedDocument(chunks, None)

    monkeypatch.setattr(ingestion, "read_original", lambda claim: None)
    monkeypatch.setattr(parser, "parse_document", parse)
    yield doc, revision, parses
    worker_db.dispose()


def call(doc):
    ingestion.process_ingestion(UUID(doc["job_id"]))


def counts(admin_db, doc):
    with admin_db.connect() as db:
        return db.execute(text("""
            SELECT count(*),count(embedding) FROM cap_ai.document_chunks WHERE version_id=:ver
        """), {"ver": doc["version_id"]}).one()


def response(model, payload):
    return ProviderResult(EmbeddingResult(
        model.revision, 2, [[0.0, 1.0] for _ in payload["input"]],
    ))


def test_resume_skips_committed_batches(admin_db, indexing, monkeypatch):
    doc, _, parses = indexing
    batches = []
    clock = iter([0, 0, 46, 50, 50, 50, 50])
    monkeypatch.setattr(ingestion, "time", type("Clock", (), {"monotonic": lambda: next(clock)}))

    def invoke(model, payload, before_send):
        before_send()
        assert counts(admin_db, doc)[0] == 9
        batches.append(payload["input"])
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    call(doc)
    assert counts(admin_db, doc) == (9, 8)
    row = job_row(admin_db, doc)
    assert row.state == "PENDING" and row.attempts == 0
    due(admin_db, doc)
    call(doc)
    assert counts(admin_db, doc) == (9, 9)
    assert [len(batch) for batch in batches] == [8, 1]
    assert job_row(admin_db, doc).state == "READY"
    assert len(parses) == 1


def test_crash_after_success_before_save_blocks_replay(admin_db, indexing, monkeypatch):
    doc, _, parses = indexing
    sends = []

    def invoke(model, payload, before_send):
        before_send()
        sends.append(True)
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    with monkeypatch.context() as patch:
        def crash(*args):
            raise SystemExit

        patch.setattr(ingestion, "persist_embedding_batch", crash, raising=False)
        with pytest.raises(SystemExit):
            call(doc)
    assert counts(admin_db, doc) == (9, 0)
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.ingestion_jobs SET lease_until=now() WHERE id=:job"),
                   {"job": doc["job_id"]})
    call(doc)
    assert job_row(admin_db, doc).error_code == "MODEL_CALL_UNCERTAIN"
    assert job_row(admin_db, doc).state == "FAILED"
    assert len(sends) == len(parses) == 1


def test_known_unsent_retry_new_key(admin_db, indexing, monkeypatch):
    doc, _, parses = indexing
    calls = []

    def invoke(model, payload, before_send):
        calls.append(payload["input"])
        if len(calls) == 1:
            raise ConnectionError
        before_send()
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    call(doc)
    row = job_row(admin_db, doc)
    assert row.state == "PENDING" and row.embedding_attempt == row.attempts == 1
    due(admin_db, doc)
    call(doc)
    assert job_row(admin_db, doc).state == "READY"
    assert len(calls) == 3 and len(parses) == 1


def test_late_worker_cannot_publish_after_model_switch(admin_db, indexing, monkeypatch):
    doc, first, parses = indexing
    targets = []

    def embed(self, texts, context):
        target = context.expected_model_revision
        targets.append(target)
        if target == first:
            with admin_db.begin() as db:
                bind_embedding(db)
        return EmbeddingResult(target, 2, [[0.0, 1.0] for _ in texts])

    monkeypatch.setattr(ingestion.ModelGateway, "embed", embed)
    call(doc)
    assert job_row(admin_db, doc).state == "PENDING"
    assert counts(admin_db, doc) == (9, 0)
    due(admin_db, doc)
    call(doc)
    assert job_row(admin_db, doc).state == "READY"
    assert len(parses) == 1 and len(targets) == 3 and targets[1] == targets[2] != first


def test_stage_failure_atomic(admin_db, indexing):
    doc, _, _ = indexing
    claim = ingestion.claim_job(UUID(doc["job_id"]))
    assert claim is not None
    chunks = [parser.Chunk("first", (), (), ()), parser.Chunk("invalid\x00", (), (), ())]
    from sqlalchemy.exc import DataError

    with pytest.raises(DataError):
        ingestion.stage_chunks(claim, chunks)
    assert counts(admin_db, doc) == (0, 0)
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT chunk_count FROM cap_ai.document_versions WHERE id=:ver"),
                         {"ver": doc["version_id"]}) is None


def uncertain(admin_db, doc):
    with admin_db.connect() as db:
        return db.scalar(text("SELECT cap_ai.embedding_attempt_uncertain(:job)"),
                         {"job": doc["job_id"]})


def record_operation(admin_db, claim, offset, state="UNCERTAIN"):
    operation = ingestion.embedding_key(
        claim.job_id, claim.target_revision, claim.embedding_attempt, offset,
    )
    key = sha256(f"EMBEDDING:{operation}".encode()).hexdigest()
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.model_operations(operation_key,revision,purpose,state)
            VALUES (:key,:rev,'EMBEDDING',:state)
            ON CONFLICT (operation_key) DO UPDATE SET state=:state
        """), {"key": key, "rev": claim.target_revision, "state": state})
    return key


@pytest.mark.parametrize(("first_complete_chunks", "missing_offset"), [(0, 0), (8, 8)])
def test_batch_identity_identifies_the_missing_batch(
    admin_db, indexing, first_complete_chunks, missing_offset,
):
    doc, _, _ = indexing
    claim = ingestion.claim_job(UUID(doc["job_id"]))
    assert claim is not None
    ingestion.stage_chunks(claim, [parser.Chunk(f"chunk {i}", (), (), ()) for i in range(9)])
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.document_chunks SET embedding=CAST('[0.5,0.5]' AS public.vector),
                model_revision=:rev,dimension=2
            WHERE version_id=:ver AND ordinal<:ord
        """), {"ver": doc["version_id"], "rev": claim.target_revision,
               "ord": first_complete_chunks})
    assert uncertain(admin_db, doc) is False
    other = 8 if missing_offset == 0 else 0
    record_operation(admin_db, claim, other)
    assert uncertain(admin_db, doc) is False
    record_operation(admin_db, claim, missing_offset)
    assert uncertain(admin_db, doc) is True
    record_operation(admin_db, claim, other, "FAILED_UNSENT")
    assert uncertain(admin_db, doc) is True
    record_operation(admin_db, claim, missing_offset, "FAILED_UNSENT")
    assert uncertain(admin_db, doc) is False


def test_uncertain_second_batch_maps_to_offset_eight(admin_db, indexing, monkeypatch):
    doc, _, _ = indexing

    def invoke(model, payload, before_send):
        before_send()
        if len(payload["input"]) == 1:
            raise TimeoutError
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    call(doc)
    assert counts(admin_db, doc) == (9, 8)
    job = job_row(admin_db, doc)
    assert job.error_code == "MODEL_CALL_UNCERTAIN"
    assert uncertain(admin_db, doc) is True
    key = sha256(
        f"EMBEDDING:ingest:{job.id}:embedding:{job.target_embedding_revision}"
        f":{job.embedding_attempt}:8".encode()
    ).hexdigest()
    with admin_db.connect() as db:
        assert db.scalar(text(
            "SELECT state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": key}) == "UNCERTAIN"


def test_optional_vision_uncertainty_survives_indexing(admin_db, indexing, monkeypatch):
    doc, _, _ = indexing
    with admin_db.begin() as db:
        vision = db.scalar(text("""
            INSERT INTO cap_ai.models(provider_id,purpose,name,input_chars,output_tokens)
            SELECT provider_id,'VLM','test vision',20000,32 FROM cap_ai.models
            WHERE revision=(SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING')
            RETURNING revision
        """))
        db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='VLM'"),
                   {"rev": vision})
    monkeypatch.setattr(parser, "parse_document", lambda *args, **kwargs: parser.ParsedDocument(
        [parser.Chunk("plain text", (), (), ())], b"test image",
    ))

    def invoke(model, payload, before_send):
        before_send()
        if model.purpose == "VLM":
            raise TimeoutError
        return response(model, payload)

    monkeypatch.setattr(gateway, "invoke", invoke)
    call(doc)
    row = job_row(admin_db, doc)
    assert row.state == "READY" and row.error_code == "MODEL_CALL_UNCERTAIN"
