# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import os
import re
import sys
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from subprocess import Popen
from threading import Thread
from uuid import UUID

import pytest
from pdf_fixtures import scanned_table_pdf
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import text
from test_embedding_dispatch import job_row
from test_embedding_readiness import bind_embedding
from test_embedding_resume import call, counts, indexing  # noqa: F401 - fixture
from test_knowledge_access import PACKAGE, register_application, seed_app

from dxos_ai.dispatch import publish_pending_jobs
from dxos_ai.models import gateway
from dxos_ai.models.gateway import EmbeddingResult, ModelGateway

WORKER = """
from dxos_ai.models import gateway
from dxos_ai.worker import app
from model_double import to_response

def invoke(model, payload, before_send):
    before_send()
    vectors = [[0.0, 1.0] for _ in payload["input"]]
    return gateway.ProviderResult(gateway.EmbeddingResult(model.revision, 2, vectors))

# EMBEDDING dispatches through litellm.Router, whose guarded transport asks _send_hook.
def send(binding, state, request):
    return to_response(binding, invoke(binding, state.payload, lambda: None))

gateway.invoke = invoke
gateway._send_hook = send
app.worker_main(["worker", "--loglevel=INFO", "--pool=solo", "--without-gossip",
                 "--without-mingle",
                 "--without-heartbeat"])
"""

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def worker(admin_db, tmp_path_factory):
    broker = os.environ.get("AI_TEST_BROKER_URL")
    dsn = os.environ.get("AI_TEST_WORKER_DATABASE_URL")
    artifacts = os.environ.get("AI_PARSER_ARTIFACTS")
    if not broker or not dsn or not artifacts:
        pytest.skip("requires the disposable PGMQ, worker URL and Docling assets")
    root = tmp_path_factory.mktemp("uploaded-files")
    class FileService(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                file = UUID(self.path.removeprefix("/internal/v1/files/"))
                if (self.headers.get("Authorization") != "Bearer test-worker"
                        or not self.headers.get("X-Source-Delegation")):
                    self.send_error(403)
                    return
                data = (root / str(file)).read_bytes()
            except (ValueError, FileNotFoundError):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), FileService)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    log = root / "celery.log"
    with log.open("w", encoding="utf-8") as file:
        process = Popen([
            sys.executable, "-c", WORKER,
        ], env={
            **os.environ, "AI_BROKER_URL": broker, "DATABASE_URL": dsn,
            "PYTHONPATH": os.pathsep.join(filter(None, (
                str(Path(__file__).parent), os.environ.get("PYTHONPATH"),
            ))),
            "RAG_INTERNAL_FILE_URL": f"http://127.0.0.1:{server.server_port}",
            "RAG_WORKER_BEARER_TOKEN": "test-worker", "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1", "HAYSTACK_TELEMETRY_ENABLED": "false",
        }, stdout=file, stderr=file)
    try:
        for _ in range(450):
            if " ready." in log.read_text():
                break
            assert process.poll() is None, log.read_text()
            time.sleep(0.1)
        else:
            pytest.fail("Celery readiness timeout. " + log.read_text())
        yield root, log
    finally:
        process.terminate()
        process.wait(timeout=15)
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.fixture
def broker(client, worker, admin_db, monkeypatch):
    monkeypatch.setenv("AI_BROKER_URL", os.environ["AI_TEST_BROKER_URL"])
    from dxos_ai.worker import app

    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET next_dispatch_at = now() + interval '1 hour',
                state=CASE WHEN state='READY' THEN 'FAILED' ELSE state END
        """))
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
        bind_embedding(db)
    return app


def source_job(client, admin_db, actors, root, data, mime_type):
    source = seed_app(admin_db, actors["user"], actors["other"], mode="ROLE")
    job = register_application(client, admin_db, source, data, mime_type)
    (root / str(job["file_id"])).write_bytes(data)
    return job["job_id"]


def wait_for_job(admin_db, job, log):
    deadline = time.monotonic() + 185
    while time.monotonic() < deadline:
        with admin_db.connect() as db:
            row = db.execute(text("""
                SELECT state,error_code,attempts,version_id FROM cap_ai.ingestion_jobs WHERE id=:id
            """), {"id": job}).one()
        if row.state == "READY":
            return row
        assert row.state != "FAILED", (row.error_code, log.read_text()[-7000:])
        time.sleep(0.25)
    pytest.fail(log.read_text()[-7000:])


def test_ingest_pdf_and_markdown(client, admin_db, actors, monkeypatch, worker, broker):
    root, log = worker
    pdf = (FIXTURES / "text.pdf").read_bytes()
    pdf_job = source_job(client, admin_db, actors, root, pdf, "application/pdf")
    md_job = source_job(client, admin_db, actors, root, PACKAGE, "text/markdown")
    assert publish_pending_jobs() == 2
    with admin_db.connect() as db:
        for job in (pdf_job, md_job):
            row = wait_for_job(admin_db, job, log)
            positions = db.scalars(text("""
                SELECT provenance->'pages' FROM cap_ai.document_chunks WHERE version_id=:version
            """), {"version": row.version_id}).all()
            assert positions
            if job == pdf_job:
                assert any(1 in pages for pages in positions)


def test_scanned_pdf_smoke(client, admin_db, actors, monkeypatch, worker, broker):
    root, log = worker
    image = Image.new("RGB", (1300, 640), "white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (75, 150), "MAINTENANCE CHECKLIST", font=ImageFont.load_default(size=65), fill="black",
    )
    draw.text(
        (75, 275), "Inspect the safety valve.", font=ImageFont.load_default(size=58), fill="black",
    )
    raw = BytesIO()
    image.save(raw, format="PDF", resolution=160)
    job = source_job(
        client, admin_db, actors, root, raw.getvalue(), "application/pdf",
    )
    assert publish_pending_jobs() == 1
    row = wait_for_job(admin_db, job, log)
    with admin_db.connect() as db:
        bodies = db.scalars(text(
            "SELECT body FROM cap_ai.document_chunks WHERE version_id=:version"
        ), {"version": row.version_id}).all()
        assert "maintenance" in " ".join(bodies).lower()


def test_vietnamese_table_pdf_ingests_values(
    client, admin_db, actors, monkeypatch, worker, broker,
):
    root, log = worker
    pdf = scanned_table_pdf(
        ["Máy móc", "Điện áp", "Nhiệt độ"],
        [["Máy nén khí", "220V", "45 °C"], ["Bơm nước", "380 V", "60 °C"]],
        title="BẢO TRÌ THIẾT BỊ",
        caption="Bảo trì thiết bị: máy nén khí và bơm nước.",
        font_size=38,
    )
    job = source_job(client, admin_db, actors, root, pdf, "application/pdf")
    assert publish_pending_jobs() == 1
    row = wait_for_job(admin_db, job, log)
    with admin_db.connect() as db:
        chunks = db.execute(text("""
            SELECT body,provenance->'pages' AS pages
            FROM cap_ai.document_chunks WHERE version_id=:version
        """), {"version": row.version_id}).all()
    body = " ".join(chunk.body for chunk in chunks)
    # Tesseract 5.3 and 5.5 disagree on this header ("Điện áp" vs "Dién ap"); keep
    # the narrow tolerant form and assert the stable cells and values exactly.
    assert re.search(r"Đ?i[ệeé]n\s*[aá]p", body) and "Nhiệt độ" in body
    assert "Máy nén khí" in body and "Bơm nước" in body
    assert "220" in body and "45" in body and "380" in body and "60" in body
    assert any(1 in pages for pages in (chunk.pages for chunk in chunks))


def test_publish_failure_recovers(client, admin_db, actors, monkeypatch, worker, broker):
    root, log = worker
    job = source_job(client, admin_db, actors, root, PACKAGE, "text/markdown")
    sends = broker.send_task
    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise ConnectionError

        patch.setattr(broker, "send_task", unavailable)
        assert publish_pending_jobs() == 0
    assert broker.send_task == sends
    with admin_db.begin() as db:
        assert db.scalar(text(
            "SELECT dispatched_at IS NULL FROM cap_ai.ingestion_jobs WHERE id=:job"
        ), {"job": job})
        db.execute(text(
            "UPDATE cap_ai.ingestion_jobs SET next_dispatch_at=now() WHERE id=:job"
        ), {"job": job})
    assert publish_pending_jobs() == 1
    wait_for_job(admin_db, job, log)


def test_redelivery_or_interruption_is_idempotent(
    client, admin_db, actors, monkeypatch, worker, broker,
):
    root, log = worker
    job = source_job(client, admin_db, actors, root, PACKAGE, "text/markdown")
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.ingestion_jobs SET state='INDEXING', attempts=1,
                lease_token=gen_random_uuid(), lease_until=now()-interval '1 second' WHERE id=:job
        """), {"job": job})
    assert publish_pending_jobs() == 1
    broker.send_task("knowledge.ingest", args=[str(job)], retry=False)
    row = wait_for_job(admin_db, job, log)
    assert row.attempts == 1
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT count(*) FROM cap_ai.documents WHERE active_version=:version
        """), {"version": row.version_id}) == 1


def test_embedding_wait_and_revision_switch_end_to_end(
    client, admin_db, actors, monkeypatch, worker, broker,
):
    root, log = worker
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
    job = source_job(client, admin_db, actors, root, PACKAGE, "text/markdown")
    assert publish_pending_jobs() == 0
    with admin_db.begin() as db:
        row = db.execute(text("""
            SELECT j.state,j.error_code,j.attempts,j.publish_attempts,d.app_id,d.file_id
            FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.document_versions v ON v.id=j.version_id
            JOIN cap_ai.documents d ON d.id=v.document_id WHERE j.id=:job
        """), {"job": job}).one()
        assert row[:4] == ("PENDING", "MODEL_UNAVAILABLE", 0, 0)
        app_id, file_id = row.app_id, row.file_id
        assert db.scalar(text("SELECT status FROM core.apps WHERE app_id=:app"),
                         {"app": app_id}) == "Ready"
        _, revision = bind_embedding(db, "HOSTED")

    def due():
        with admin_db.begin() as db:
            db.execute(text(
                "UPDATE cap_ai.ingestion_jobs SET next_dispatch_at=now() WHERE id=:job"
            ), {"job": job})

    due()
    assert publish_pending_jobs() == 0
    with admin_db.begin() as db:
        assert db.scalar(text("SELECT error_code FROM cap_ai.ingestion_jobs WHERE id=:job"),
                         {"job": job}) == "MODEL_PROCESSING_DENIED"
        db.execute(text("""
            UPDATE cap_ai.processing_settings SET allow_hosted_application=true
        """))
    due()
    assert publish_pending_jobs() == 1
    row = wait_for_job(admin_db, job, log)
    actor = replace(actors["user"], role=f"role_reader_{app_id}")
    headers = client.actor_headers(actor)
    scope = {"kind": "APP", "app_id": app_id}

    def search(query="maintenance", retrieval="LEXICAL"):
        response = client.post("/api/cap/ai/search", headers=headers, json={
            "query": query, "scope": scope, "retrieval": retrieval,
        })
        assert response.status_code == 200
        return response.json()["results"]

    def ready():
        with admin_db.connect() as db:
            return db.scalar(text("SELECT cap_ai.embedding_ready(:ver)"), {"ver": row.version_id})

    assert ready()
    chunk_ids = {hit["chunk_id"] for hit in search()}
    assert chunk_ids
    monkeypatch.setattr(ModelGateway, "embed", lambda self, texts, context: EmbeddingResult(
        UUID(str(revision)), 2, [[0.0, 1.0]],
    ))
    assert search("no lexical match", "HYBRID")
    answer = client.post("/api/cap/ai/answers", headers=headers, json={
        "query": "maintenance", "scope": scope,
    })
    assert answer.json()["status"] == "SEARCH_ONLY"

    (root / str(file_id)).unlink()
    with admin_db.begin() as db:
        bind_embedding(db)
    assert not ready() and search() == []
    assert publish_pending_jobs() == 1
    assert wait_for_job(admin_db, job, log).version_id == row.version_id
    assert ready() and {hit["chunk_id"] for hit in search()} == chunk_ids


@pytest.fixture
def tiny_budget_embedding(admin_db):
    """Bind a 10-character embedding model and restore the previous slot unconditionally."""
    with admin_db.connect() as db:
        original = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
        ))
    with admin_db.begin() as db:
        tiny = db.scalar(text("""
            INSERT INTO cap_ai.models(provider_id,purpose,name,dimension,input_chars,output_tokens)
            SELECT provider_id,'EMBEDDING','tiny-budget',2,10,1 FROM cap_ai.models
            WHERE revision=(SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING')
            RETURNING revision
        """))
        assert tiny is not None
        db.execute(text("""
            INSERT INTO cap_ai.model_deployments(revision, provider_id)
            SELECT :tiny, provider_id FROM cap_ai.models
            WHERE revision=(SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING')
        """), {"tiny": tiny})
        db.execute(text(
            "UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"
        ), {"rev": tiny})
    try:
        yield tiny
    finally:
        with admin_db.begin() as db:
            db.execute(text(
                "UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"
            ), {"rev": original})


def test_embeddings_fail_before_send_when_the_batch_exceeds_the_model(
    admin_db, indexing, tiny_budget_embedding, monkeypatch,  # noqa: F811 - fixture
):
    """A pinned revision that cannot accept a batch is terminal and never sent."""
    doc, _, _ = indexing
    tiny = tiny_budget_embedding
    sent = []

    def invoke(model, payload, before_send):
        sent.append(payload)
        raise AssertionError("an oversized embedding batch must never be sent")

    monkeypatch.setattr(gateway, "invoke", invoke)
    monkeypatch.setattr(gateway, "_send_hook", lambda binding, state, request: invoke(
        binding, state.payload, lambda: None))

    call(doc)

    row = job_row(admin_db, doc)
    assert sent == []
    assert (row.state, row.error_code) == ("FAILED", "EMBEDDING_INPUT_TOO_LARGE")
    assert counts(admin_db, doc) == (9, 0)
    with admin_db.connect() as db:
        # No operation was started, so the ledger has nothing to reconcile.
        assert db.scalar(text(
            "SELECT count(*) FROM cap_ai.model_operations WHERE revision=:rev"
        ), {"rev": tiny}) == 0
