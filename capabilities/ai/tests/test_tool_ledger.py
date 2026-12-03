# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_knowledge_access import seed_app
from test_retrieval import active_chunk

from dxos_ai.agent import tool_ledger
from dxos_ai.agent.tools import ToolItem
from dxos_ai.agent.tools.knowledge import knowledge_registration
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.security.processing import SourceRef


@pytest.fixture
def ledger(client, admin_db, actors):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    normalized = knowledge_registration.normalize_args({"query": "valve"})
    with admin_db.begin() as db:
        conversation = db.scalar(text("""
            INSERT INTO cap_ai.conversations(owner_id,title) VALUES (:owner,'Ledger')
            RETURNING id
        """), {"owner": library.owner.user_id})
        ledger_id = insert_row(db, conversation, normalized, doc)
    return library.owner, conversation, ledger_id, normalized, doc


def insert_row(
    db, conversation, normalized, doc, *, status="SUCCEEDED", ttl=3600,
    citation=None, document=None, version=None,
):
    refs = [{
        "citation_id": str(citation or doc["chunk_id"]),
        "document_id": str(document or doc["document_id"]),
        "version_id": str(version or doc["version_id"]),
    }]
    sources = [{
        "document_id": str(doc["document_id"]), "version_id": str(doc["version_id"]),
    }]
    return db.scalar(text("""
        INSERT INTO cap_ai.tool_calls(
            conversation_id, tool_call_id, tool_name, tool_version,
            normalized_args, args_hash, result_refs, source_ids, status, expires_at
        ) VALUES (
            :conversation, 'tool-1', 'search_knowledge', '1',
            CAST(:args AS jsonb), :hash, CAST(:refs AS jsonb), CAST(:sources AS jsonb),
            :status, clock_timestamp() + make_interval(secs => :ttl)
        ) RETURNING id
    """), {
        "conversation": conversation, "args": json.dumps(normalized),
        "hash": tool_ledger.args_hash(normalized), "refs": json.dumps(refs),
        "sources": json.dumps(sources), "status": status, "ttl": ttl,
    })


def lookup(actor, conversation, normalized):
    with Session(engine()) as session, session.begin():
        return tool_ledger.lookup(
            session, actor, conversation, knowledge_registration, normalized,
        )


def test_exact_match_rehydrates_current_evidence(ledger):
    actor, conversation, ledger_id, normalized, doc = ledger
    hit = lookup(actor, conversation, normalized)
    assert hit is not None
    row_id, items = hit
    assert row_id == ledger_id and len(items) == 1
    assert items[0].content["citation_id"] == doc["chunk_id"]
    assert items[0].sources == (
        SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"])),
    )
    assert items[0].citation is not None
    assert items[0].citation.text


def test_normalization_makes_omitted_defaults_equivalent(ledger):
    actor, conversation, _, normalized, _ = ledger
    assert knowledge_registration.normalize_args({"query": "valve"}) == normalized
    assert knowledge_registration.normalize_args(
        {"query": "valve", "scope": "all"},
    ) == normalized
    assert lookup(actor, conversation, normalized) is not None


def test_revoked_source_is_a_miss(admin_db, ledger):
    actor, conversation, _, normalized, doc = ledger
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.documents SET active_version=NULL WHERE id=:id"), {
            "id": doc["document_id"],
        })
    assert lookup(actor, conversation, normalized) is None


def test_unready_embedding_is_a_miss(admin_db, ledger):
    actor, conversation, _, normalized, doc = ledger
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.document_versions SET indexed_embedding_revision=NULL
            WHERE id=:id
        """), {"id": doc["version_id"]})
    assert lookup(actor, conversation, normalized) is None


def test_unresolvable_citation_is_a_miss(admin_db, ledger):
    actor, conversation, ledger_id, normalized, doc = ledger
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.tool_calls SET result_refs=CAST(:refs AS jsonb) WHERE id=:id
        """), {
            "id": ledger_id,
            "refs": json.dumps([{
                "citation_id": str(uuid4()),
                "document_id": doc["document_id"],
                "version_id": doc["version_id"],
            }]),
        })
    assert lookup(actor, conversation, normalized) is None


def test_expired_or_failed_entries_are_misses(client, admin_db, actors, ledger):
    actor, _, _, normalized, doc = ledger
    with admin_db.begin() as db:
        conversation = db.scalar(text("""
            INSERT INTO cap_ai.conversations(owner_id,title) VALUES (:owner,'Expired')
            RETURNING id
        """), {"owner": actor.user_id})
        assert insert_row(db, conversation, normalized, doc, ttl=-1)
        assert insert_row(db, conversation, normalized, doc, status="FAILED")
    assert lookup(actor, conversation, normalized) is None


def test_tool_call_grants_are_narrow(admin_db):
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT has_table_privilege('dxos_ai_api','cap_ai.tool_calls','SELECT')
              AND has_table_privilege('dxos_ai_api','cap_ai.tool_calls','INSERT')
              AND has_column_privilege('dxos_ai_api','cap_ai.tool_calls','turn_seq','UPDATE')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.tool_calls','UPDATE')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.tool_calls','DELETE')
              AND NOT has_table_privilege('dxos_ai_worker','cap_ai.tool_calls','SELECT')
        """))


def test_record_stores_metadata_only(client, admin_db, actors, ledger):
    actor, conversation, _, normalized, doc = ledger
    evidence = Evidence(
        citation_id=UUID(doc["chunk_id"]),
        document_id=UUID(doc["document_id"]),
        version_id=UUID(doc["version_id"]),
        title="Maintenance",
        text="maintenance valve",
        provenance={"pages": [1], "section_path": ["Safety"], "element_ids": ["e1"]},
    )
    items = (ToolItem(
        content={
            "citation_id": str(evidence.citation_id),
            "title": evidence.title,
            "text": evidence.text,
        },
        sources=(evidence.source,), citation=evidence,
    ),)
    with Session(engine()) as session, session.begin():
        ledger_id = tool_ledger.record(
            session, conversation, "tool-2", knowledge_registration, normalized, items,
        )
    assert ledger_id is not None
    with admin_db.connect() as db:
        row = db.execute(text("""
            SELECT status, result_refs, source_ids, expires_at > clock_timestamp()
            FROM cap_ai.tool_calls WHERE id=:id
        """), {"id": ledger_id}).one()
    assert row.status == "SUCCEEDED" and row[3] is True
    assert row.result_refs[0]["citation_id"] == doc["chunk_id"]
    assert "text" not in row.result_refs[0]
    assert row.source_ids == [{
        "document_id": doc["document_id"], "version_id": doc["version_id"],
    }]
