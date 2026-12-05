# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Tests for bounded, policy-checked catalog metadata.

The offline cases fake the session and model gateway; the Postgres cases run
only with the disposable AI Compose deployment.
"""

import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_knowledge_access import seed_app, seed_file
from test_retrieval import ready_chunk

from dxos_ai.database import engine
from dxos_ai.knowledge import metadata
from dxos_ai.knowledge.catalog import build_knowledge_catalog
from dxos_ai.knowledge.metadata import (
    MAX_EXCERPT_CHARS,
    SourceMetadata,
    build_excerpt,
    generate_document_metadata,
    parse_metadata,
    sanitize_summary,
    sanitize_topics,
    store_metadata,
)
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.processing import SourceRef

PREFIX = "/api/cap/ai"


class DummySession:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def source_metadata(
    *, document_id=None, version_id=None, revision=None, uploader=None, status="READY",
):
    return SourceMetadata(
        document_id or uuid4(), version_id or uuid4(), "Handbook", status,
        revision or uuid4(), uploader if uploader is not None else uuid4(),
    )


def excerpt_rows():
    return [{"body": "First body", "provenance": {"section_path": ["Safety", "Valves"]}}]


@pytest.fixture
def harness(monkeypatch):
    state = SimpleNamespace(
        revision=uuid4(), document_id=uuid4(), version_id=uuid4(), uploader=uuid4(),
        record=[], calls=[],
    )
    monkeypatch.setattr(metadata, "Session", lambda bind: DummySession())
    monkeypatch.setattr(metadata, "engine", lambda: None)
    monkeypatch.setattr(
        metadata, "load_source",
        lambda session, doc, ver: source_metadata(
            document_id=doc, version_id=ver, revision=state.revision,
            uploader=state.uploader,
        ),
    )
    monkeypatch.setattr(metadata, "load_excerpt_rows", lambda session, ver: excerpt_rows())
    monkeypatch.setattr(metadata, "binding", lambda session, purpose: SimpleNamespace())

    def record(doc, ver, rev, status, summary=None, topics=()):
        state.record.append((doc, ver, rev, status, summary, topics))
        return status

    monkeypatch.setattr(metadata, "_record", record)
    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda self, messages, context: (
            state.calls.append((messages, context)) or ChatResult(
                json.dumps({
                    "summary": "Payroll policy.",
                    "topics": ["Payroll", "HR", "payroll"],
                }), [], None, None,
            )
        ),
    )
    return state


def test_parse_metadata_sanitizes_summary_topics_and_tolerates_noise():
    parsed = parse_metadata(json.dumps({
        "summary": "  Handles\x00 payroll.\n",
        "topics": ["Payroll", " payroll ", "HR", 7, "\x07Finance"],
    }))

    assert parsed is not None
    assert parsed.summary == "Handles payroll."
    assert parsed.topics == ("payroll", "hr", "finance")


def test_parse_metadata_caps_summary_topics_and_rejects_bad_shapes():
    parsed = parse_metadata(json.dumps({
        "summary": "x" * 400,
        "topics": [f"Topic {index}" for index in range(10)],
    }))
    assert parsed is not None and len(parsed.summary) == 300
    assert len(parsed.topics) == 6 and parsed.topics[0] == "topic 0"

    for raw in (None, "", "not json", "[]", '{"answer": "x"}',
                '{"summary": 3, "topics": "policy"}', '{"topics": []}'):
        assert parse_metadata(raw) is None


def test_parse_metadata_ignores_extra_keys_and_strips_a_json_fence():
    parsed = parse_metadata(
        '```json\n{"summary": "Payroll policy.", "topics": ["Payroll"], "extra": 1}\n```'
    )

    assert parsed is not None
    assert parsed.summary == "Payroll policy." and parsed.topics == ("payroll",)


def test_sanitizers_remove_control_characters_and_bound_lengths():
    assert sanitize_summary("a\x00b\nc") == "a b c"
    assert len(sanitize_summary("x" * 500)) == 300
    assert sanitize_topics(["  MiXeD  ", "mixed", "", 3]) == ("mixed",)
    assert len(sanitize_topics(["y" * 80])[0]) == 40


def test_build_excerpt_keeps_headings_and_bounds_text():
    rows = [
        {"body": "a" * 2000, "provenance": {"section_path": ["Safety", "Valves"]}},
        {"body": "b" * 2000, "provenance": {"section_path": ["Valves", "Pumps"]}},
    ]

    excerpt = build_excerpt("Pump handbook", rows)

    assert "Title: Pump handbook" in excerpt
    assert "Safety" in excerpt and "Pumps" in excerpt
    text = excerpt.split("Text:\n", 1)[1]
    assert len(text.replace("\n", "")) == MAX_EXCERPT_CHARS


def test_generate_propagates_the_document_source_and_policy(harness):
    status = generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    )

    assert status == "READY"
    [messages, context] = harness.calls[0]
    assert messages[0]["role"] == "system"
    assert "3 to 4 concise keyword topics" in messages[0]["content"]
    assert "First body" in messages[1]["content"]
    assert context.sources == (SourceRef(harness.document_id, harness.version_id),)
    assert context.assistant is False and context.requires_knowledge is True
    assert context.background is True
    assert context.actor is not None and context.actor.user_id == harness.uploader
    [(_, _, revision, recorded, summary, topics)] = harness.record
    assert (revision, recorded) == (harness.revision, "READY")
    assert summary == "Payroll policy." and topics == ("payroll", "hr")


@pytest.mark.parametrize(
    ("error", "status"),
    [("MODEL_PROCESSING_DENIED", "SKIPPED"), ("MODEL_UNAVAILABLE", "FAILED")],
)
def test_generate_never_raises_and_records_a_nonblocking_fallback(
    monkeypatch, harness, error, status,
):
    def generate(self, messages, context):
        raise ModelError(error)

    monkeypatch.setattr(ModelGateway, "generate", generate)

    assert generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    ) == status
    assert harness.record[-1][3] == status


def test_generate_records_invalid_json_as_failed(monkeypatch, harness):
    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda self, messages, context: ChatResult("not json", [], None, None),
    )

    assert generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    ) == "FAILED"
    assert harness.record[-1][3] == "FAILED"


def test_generate_is_a_noop_when_the_version_is_not_ready(monkeypatch, harness):
    monkeypatch.setattr(
        metadata, "load_source",
        lambda session, doc, ver: source_metadata(
            document_id=doc, version_id=ver, revision=harness.revision,
            uploader=harness.uploader, status="PENDING",
        ),
    )
    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda self, messages, context: pytest.fail("a stale version must not call the model"),
    )

    assert generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    ) is None
    assert harness.record == []


def test_generate_skips_without_an_uploader(monkeypatch, harness):
    monkeypatch.setattr(
        metadata, "load_source",
        lambda session, doc, ver: SourceMetadata(
            doc, ver, "Handbook", "READY", harness.revision, None,
        ),
    )
    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda self, messages, context: pytest.fail("no actor must not call the model"),
    )

    assert generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    ) == "SKIPPED"
    assert harness.record[-1][3] == "SKIPPED"


def test_generate_requires_the_expected_revision(harness):
    assert generate_document_metadata(
        harness.document_id, harness.version_id, None,
    ) is None
    assert harness.calls == [] and harness.record == []


def test_generate_never_enters_the_gateway_without_an_llm_slot(monkeypatch, harness):
    monkeypatch.setattr(metadata, "binding", lambda session, purpose: None)
    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda *args, **kwargs: pytest.fail("an absent LLM slot must not reach the gateway"),
    )

    assert generate_document_metadata(
        harness.document_id, harness.version_id, harness.revision,
    ) == "FAILED"
    assert harness.record[-1][3] == "FAILED"
    assert harness.calls == []


def test_generate_uses_a_fresh_operation_key_per_attempt(harness):
    generate_document_metadata(harness.document_id, harness.version_id, harness.revision)
    generate_document_metadata(harness.document_id, harness.version_id, harness.revision)

    keys = [context.operation_key for _, context in harness.calls]
    assert keys[0] != keys[1]
    assert all(key.startswith(f"knowledge-metadata:{harness.version_id}:") for key in keys)


def test_process_ingestion_runs_metadata_only_after_finalization(monkeypatch):
    from dxos_ai.knowledge import ingestion

    claim = SimpleNamespace(job_id=uuid4(), target_revision=uuid4())
    document_id, version_id = uuid4(), uuid4()
    called = []

    class SessionScope:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def begin(self):
            return self

    monkeypatch.setattr(ingestion, "Session", lambda bind: SessionScope())
    monkeypatch.setattr(ingestion, "engine", lambda: None)
    monkeypatch.setattr(
        ingestion, "locked_claim", lambda session, item: SimpleNamespace(chunk_count=1),
    )
    monkeypatch.setattr(ingestion, "binding", lambda session, purpose: None)
    monkeypatch.setattr(ingestion, "claim_job", lambda job: claim)
    monkeypatch.setattr(
        ingestion, "embed_staged",
        lambda item: (document_id, version_id),
    )
    monkeypatch.setattr(
        metadata, "generate_document_metadata",
        lambda doc, ver, rev: called.append((doc, ver, rev)),
    )

    ingestion.process_ingestion(uuid4())

    assert called == [(document_id, version_id, claim.target_revision)]


def test_store_metadata_fences_on_ready_status_and_embedding_revision():
    class Result:
        def __init__(self, count):
            self.rowcount = count

    class FakeSession:
        def __init__(self, count):
            self.count = count
            self.params = None
            self.statement = ""

        def execute(self, statement, params):
            self.params = params
            self.statement = str(statement)
            return Result(self.count)

    document_id, version_id, revision = uuid4(), uuid4(), uuid4()
    accepted = FakeSession(1)
    assert store_metadata(
        accepted, document_id, version_id, revision, "READY", "Summary", ("topic",),
    ) is True
    assert accepted.params["rev"] == revision
    assert json.loads(accepted.params["topics"]) == ["topic"]
    assert "summary=:summary" in accepted.statement
    assert "metadata_status='READY'" in accepted.statement

    failed = FakeSession(1)
    assert store_metadata(
        failed, document_id, version_id, revision, "FAILED",
    ) is True
    assert "summary=" not in failed.statement
    assert "metadata_status=:status" in failed.statement
    assert "summary" not in failed.params and "topics" not in failed.params

    assert store_metadata(FakeSession(0), document_id, version_id, revision, "FAILED") is False


# --- Postgres integration (skipped without the disposable deployment) --------

def test_metadata_columns_exist_with_narrow_grants(admin_db):
    with admin_db.connect() as db:
        columns = set(db.execute(text("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema='cap_ai' AND table_name='document_versions'
        """)).scalars())
        assert {"summary", "topics", "metadata_status", "metadata_updated_at"} <= columns
        assert db.scalar(text("""
            SELECT has_column_privilege(
                'dxos_ai_worker','cap_ai.document_versions','summary','UPDATE'
            ) AND has_column_privilege(
                'dxos_ai_api','cap_ai.document_versions','metadata_status','UPDATE'
            ) AND NOT has_column_privilege(
                'dxos_ai_worker','cap_ai.document_versions','sha256','UPDATE'
            )
        """))
        assert db.scalar(text("""
            SELECT has_function_privilege(
                'dxos_ai_worker','cap_ai.source_uploader(uuid,uuid)','EXECUTE'
            )
        """))


def test_generate_enriches_the_permission_filtered_catalog(
    client, admin_db, actors, monkeypatch,
):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=False,
    )
    doc = ready_chunk(
        admin_db,
        client.post(f"{PREFIX}/documents", headers=client.actor_headers(library.owner), json={
            "file_id": str(seed_file(admin_db, library.app, library.owner, b"# Payroll\n")),
        }).json(),
        "personal payroll policy",
    )
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.documents SET title=:title WHERE id=:id"), {
            "title": "Payroll policy", "id": doc["document_id"],
        })
        revision = db.scalar(text(
            "SELECT indexed_embedding_revision FROM cap_ai.document_versions WHERE id=:id"
        ), {"id": doc["version_id"]})

    monkeypatch.setattr(
        ModelGateway, "generate",
        lambda self, messages, context: ChatResult(
            json.dumps({"summary": "Handles payroll.", "topics": ["payroll", "hr"]}),
            [], None, None,
        ),
    )
    monkeypatch.setattr(metadata, "binding", lambda session, purpose: SimpleNamespace())

    assert generate_document_metadata(
        UUID(doc["document_id"]), UUID(doc["version_id"]), revision,
    ) == "READY"
    with Session(engine()) as session:
        catalog = build_knowledge_catalog(session, library.owner)

    [scope] = catalog.scopes
    assert scope.doc_count == 1
    assert scope.topics == ("hr", "payroll")
    rendered = catalog.render()
    assert "- personal (1 docs): hr, payroll" in rendered
    assert "Payroll policy" not in rendered


def test_catalog_metadata_never_leaks_to_a_reader_without_access(
    client, admin_db, actors,
):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=True,
    )
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE core.apps SET spec=jsonb_set(
                spec,'{knowledge,application,allowedRoles}',CAST(:roles AS jsonb)
            ) WHERE app_id=:app
        """), {
            "roles": json.dumps([library.owner.role, library.manager.role]),
            "app": library.app,
        })

    def upload(role, body, title, summary, topics):
        file = seed_file(
            admin_db, library.app, library.manager, body, policy="APP_KNOWLEDGE",
        )
        response = client.post(f"{PREFIX}/documents", headers=client.actor_headers(
            library.manager,
        ), json={
            "file_id": str(file),
            "access": {"mode": "ROLE", "allowedRoles": [role]},
        })
        assert response.status_code == 201, response.text
        doc = ready_chunk(admin_db, response.json(), title.lower())
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.documents SET title=:title WHERE id=:id
            """), {"title": title, "id": doc["document_id"]})
            db.execute(text("""
                UPDATE cap_ai.document_versions
                SET summary=:summary,topics=CAST(:topics AS jsonb),metadata_status='READY'
                WHERE id=:id
            """), {
                "summary": summary, "topics": json.dumps(topics), "id": doc["version_id"],
            })
        return doc

    general = upload(
        library.owner.role, b"# General\n\npublic leave policy\n",
        "General leave policy", "Public leave rules.", ["leave", "policy"],
    )
    confidential = upload(
        library.manager.role, b"# Secret\n\nconfidential salary band\n",
        "Confidential salary", "Confidential salary bands.", ["salary", "confidential"],
    )
    app_scope = f"app_{library.app}"

    with Session(engine()) as session:
        owner_catalog = build_knowledge_catalog(session, library.owner)
    owner_scope = next(item for item in owner_catalog.scopes if item.scope_id == app_scope)
    assert owner_scope.doc_count == 1
    assert "salary" not in owner_scope.topics and "confidential" not in owner_scope.topics
    rendered = owner_catalog.render()
    # The scope has topics, so it renders them and omits titles and summaries.
    assert "leave" in rendered and "policy" in rendered
    assert "General leave policy" not in rendered
    assert "Public leave rules." not in rendered
    assert "Confidential salary" not in rendered
    assert "salary" not in rendered
    assert UUID(general["document_id"]) in {
        source.document_id for source in owner_catalog.sources
    }

    with Session(engine()) as session:
        manager_catalog = build_knowledge_catalog(session, library.manager)
    manager_scope = next(
        item for item in manager_catalog.scopes if item.scope_id == app_scope
    )
    assert manager_scope.doc_count == 1
    assert "salary" in manager_scope.topics
    assert "Public leave rules." not in manager_catalog.render()
    assert UUID(confidential["document_id"]) in {
        source.document_id for source in manager_catalog.sources
    }
