# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import unicodedata
from uuid import UUID, uuid4

import pytest
from haystack import Document
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_embedding_readiness import bind_embedding
from test_knowledge_access import register_file, seed_app, seed_file

from dxos_ai.config import settings
from dxos_ai.database import engine
from dxos_ai.knowledge import retrieval
from dxos_ai.knowledge.indexing import normalize_lexical
from dxos_ai.knowledge.retrieval import Scope, search_knowledge, select_rerank_indices
from dxos_ai.models import gateway
from dxos_ai.models.gateway import EmbeddingResult, ModelError, ModelGateway

PREFIX = "/api/cap/ai"


def active_chunk(client, admin_db, app, actor, body, page=1, revision=None):
    file = seed_file(admin_db, app, actor, body.encode())
    doc = register_file(client, actor, file)
    return ready_chunk(admin_db, doc, body, page, revision)


def ready_chunk(admin_db, doc, body, page=1, revision=None):
    with admin_db.begin() as db:
        if revision is None:
            revision = db.scalar(text(
                "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
            ))
        if revision is None:
            _, revision = bind_embedding(db)
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=1,
                indexed_embedding_revision=:rev,index_profile=cap_ai.current_index_profile()
            WHERE id=:version
        """), {"rev": revision, "version": doc["version_id"]})
        db.execute(text("""
            UPDATE cap_ai.documents SET active_version=:version WHERE id=:doc
        """), {"doc": doc["document_id"], "version": doc["version_id"]})
        chunk = db.scalar(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,chunk_type,
                lexical_title,lexical_headings,lexical_body,
                folded_title,folded_headings,folded_body,
                embedding,dimension,model_revision
            )
            VALUES (:version,0,:body,jsonb_build_object(
                'pages',jsonb_build_array(CAST(:page AS int)), 'section_path','["Safety"]'::jsonb,
                'element_ids','["#/texts/1"]'::jsonb
            ),:body,'TEXT','Safety','Safety',:body,'Safety','Safety',:body,'[0,1]',2,:rev)
            RETURNING id
        """), {
            "version": doc["version_id"], "body": body, "page": page, "rev": revision,
        })
    return doc | {"chunk_id": str(chunk)}


def indexed_chunk(
    client, admin_db, app, actor, *, body, title="Safety", headings="Safety",
    page=1, revision=None,
):
    """Seed one searchable chunk with explicit original/folded lexical fields."""
    file = seed_file(admin_db, app, actor, body.encode())
    doc = register_file(client, actor, file)
    with admin_db.begin() as db:
        if revision is None:
            revision = db.scalar(text(
                "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
            ))
        if revision is None:
            _, revision = bind_embedding(db)
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=1,
                indexed_embedding_revision=:rev,index_profile=cap_ai.current_index_profile()
            WHERE id=:version
        """), {"rev": revision, "version": doc["version_id"]})
        db.execute(text("""
            UPDATE cap_ai.documents SET active_version=:version WHERE id=:doc
        """), {"doc": doc["document_id"], "version": doc["version_id"]})
        chunk = db.scalar(text("""
            INSERT INTO cap_ai.document_chunks(
                version_id,ordinal,body,provenance,index_text,chunk_type,
                lexical_title,lexical_headings,lexical_body,
                folded_title,folded_headings,folded_body,
                embedding,dimension,model_revision
            )
            VALUES (:version,0,:body,jsonb_build_object(
                'pages',jsonb_build_array(CAST(:page AS int)), 'section_path','["Safety"]'::jsonb,
                'element_ids','["#/texts/1"]'::jsonb
            ),:body,'TEXT',:title,:headings,:body,:ftitle,:fheadings,:fbody,'[0,1]',2,:rev)
            RETURNING id
        """), {
            "version": doc["version_id"], "body": body, "page": page, "rev": revision,
            "title": title, "headings": headings,
            "ftitle": normalize_lexical(title), "fheadings": normalize_lexical(headings),
            "fbody": normalize_lexical(body),
        })
    return doc | {"chunk_id": str(chunk)}


def chunked_document(client, admin_db, app, actor, chunks):
    """Seed one document version with several ordinal chunks: (ordinal, body, section, element)."""
    file = seed_file(admin_db, app, actor, "\n\n".join(body for _, body, _, _ in chunks).encode())
    doc = register_file(client, actor, file)
    ids = {}
    with admin_db.begin() as db:
        revision = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
        ))
        if revision is None:
            _, revision = bind_embedding(db)
        db.execute(text("""
            UPDATE cap_ai.document_versions SET status='READY',chunk_count=:count,
                indexed_embedding_revision=:rev,index_profile=cap_ai.current_index_profile()
            WHERE id=:version
        """), {"count": len(chunks), "rev": revision, "version": doc["version_id"]})
        db.execute(text("""
            UPDATE cap_ai.documents SET active_version=:version WHERE id=:doc
        """), {"doc": doc["document_id"], "version": doc["version_id"]})
        for ordinal, body, section, element in chunks:
            headings = " > ".join(section)
            chunk = db.scalar(text("""
                INSERT INTO cap_ai.document_chunks(
                    version_id,ordinal,body,provenance,index_text,chunk_type,
                    lexical_title,lexical_headings,lexical_body,
                    folded_title,folded_headings,folded_body,
                    embedding,dimension,model_revision
                )
                VALUES (:version,:ordinal,:body,jsonb_build_object(
                    'pages',jsonb_build_array(1),'section_path',CAST(:section AS jsonb),
                    'element_ids',CAST(:elements AS jsonb)
                ),:body,'TEXT','Safety',:headings,:body,'Safety',:folded_headings,:body,
                '[0,1]',2,:rev)
                RETURNING id
            """), {
                "version": doc["version_id"], "ordinal": ordinal, "body": body,
                "section": json.dumps(list(section)), "elements": json.dumps([element]),
                "headings": headings, "folded_headings": normalize_lexical(headings),
                "rev": revision,
            })
            ids[ordinal] = chunk
    return doc | {"chunk_ids": ids}


@pytest.fixture
def private_evidence(client, admin_db, actors):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety guide")
    return library, doc


def query(client, actor, text="maintenance", retrieval="LEXICAL", limit=10):
    response = client.post(f"{PREFIX}/search", headers=client.actor_headers(actor), json={
        "query": text, "scope": {"kind": "PERSONAL"}, "retrieval": retrieval, "limit": limit,
    })
    assert response.status_code == 200, response.text
    return response.json()["results"]


def citation_path(doc):
    path = f"{PREFIX}/documents/{doc['document_id']}/citations/{doc['chunk_id']}"
    return path + "?version_id=" + doc["version_id"]


def serialized(query, documents):
    """Size of the exact payload representation the Model Gateway validates."""
    return len(json.dumps({"query": query, "documents": documents}, ensure_ascii=False))


class FusedPipeline:
    """Hands the retrieval caller a fixed reciprocal-rank-fusion order."""

    def __init__(self, documents):
        self.documents = documents

    def run(self, inputs):
        return {"fusion": {"documents": self.documents}}


def fused_document(doc, body):
    return Document(id=doc["chunk_id"], content=body, meta={
        "citation_id": UUID(doc["chunk_id"]),
        "document_id": UUID(doc["document_id"]),
        "version_id": UUID(doc["version_id"]),
        "title": "Safety",
        "text": body,
        "provenance": {"pages": [1], "section_path": ["Safety"], "element_ids": ["#/texts/1"]},
    })


@pytest.fixture
def rerank_slot(admin_db):
    """Binds a reranker with a chosen payload bound and restores the previous slot."""
    with admin_db.connect() as db:
        previous = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='RERANKER'"
        ))

    def bind(input_chars):
        with admin_db.begin() as db:
            if input_chars is None:
                db.execute(text(
                    "UPDATE cap_ai.model_slots SET revision=NULL WHERE purpose='RERANKER'"
                ))
                return None
            provider = db.scalar(text("""
                INSERT INTO cap_ai.model_providers(name,execution,endpoint,protocol)
                VALUES (:name,'LOCAL','http://127.0.0.1:8000/v1','infinity') RETURNING id
            """), {"name": f"rerank-{uuid4()}"})
            revision = db.scalar(text("""
                INSERT INTO cap_ai.models(provider_id,purpose,name,input_chars,output_tokens)
                VALUES (:provider,'RERANKER','fake',:chars,64) RETURNING revision
            """), {"provider": provider, "chars": input_chars})
            db.execute(text("""
                INSERT INTO cap_ai.model_deployments(revision, provider_id)
                VALUES (:rev, :provider)
            """), {"rev": revision, "provider": provider})
            db.execute(text(
                "UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='RERANKER'"
            ), {"rev": revision})
        return revision

    yield bind
    with admin_db.begin() as db:
        db.execute(text(
            "UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='RERANKER'"
        ), {"rev": previous})


@pytest.fixture
def fused_evidence(client, admin_db, actors):
    """Seeds one readable chunk per body and returns the fused retrieval order."""
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)

    def build(bodies):
        docs = [
            active_chunk(client, admin_db, library.app, library.owner, body) for body in bodies
        ]
        return library, [fused_document(doc, body) for doc, body in zip(docs, bodies, strict=True)]

    return build


def search_evidence(library, *, strict=False, before_model_call=None):
    return search_knowledge(
        library.owner, "maintenance", Scope(kind="PERSONAL"),
        operation_key=f"search:{uuid4()}", limit=10,
        strict_model_errors=strict, before_model_call=before_model_call,
    )


def test_authorized_candidates_before_ranking(client, admin_db, private_evidence, actors):
    library, doc = private_evidence
    other = seed_app(admin_db, actors["other"], actors["user"], with_application=False)
    for _ in range(34):
        active_chunk(client, admin_db, other.app, other.owner, "maintenance maintenance")
    hits = query(client, library.owner, limit=1)
    assert [hit["chunk_id"] for hit in hits] == [doc["chunk_id"]]
    assert query(client, actors["admin"]) == []


def test_revoked_citation_denied(client, private_evidence, admin_db, actors):
    library, doc = private_evidence
    path = citation_path(doc)
    headers = client.actor_headers(library.owner)
    assert client.get(path, headers=headers).status_code == 200
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role
        """), {"actor": library.owner.user_id, "role": library.owner.role})
    assert client.get(path, headers=headers).status_code == 403
    assert client.get(path, headers=client.actor_headers(actors["user"])).status_code == 404


def test_model_switch_and_disable_gate_all_retrieval(
    client, private_evidence, admin_db, monkeypatch,
):
    library, doc = private_evidence
    auth = client.actor_headers(library.owner)
    with admin_db.begin() as db:
        first = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
        ))
        provider, current = bind_embedding(db)
    monkeypatch.setattr(ModelGateway, "embed", lambda *args: EmbeddingResult(
        UUID(str(current)), 2, [[0.0, 1.0]],
    ))
    assert query(client, library.owner) == []
    assert query(client, library.owner, retrieval="HYBRID") == []
    assert client.get(citation_path(doc), headers=auth).status_code == 404
    original = f"{PREFIX}/documents/{doc['document_id']}/original"
    assert client.get(original, headers=auth, follow_redirects=False).status_code == 307
    newer = active_chunk(client, admin_db, library.app, library.owner, "maintenance")
    assert [hit["chunk_id"] for hit in query(client, library.owner)] == [newer["chunk_id"]]
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_providers SET enabled=false WHERE id=:id"),
                   {"id": provider})
    assert query(client, library.owner) == []
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"),
                   {"rev": first})
    assert [hit["chunk_id"] for hit in query(client, library.owner)] == [doc["chunk_id"]]


def test_optional_reranker_unavailable(client, private_evidence, rerank_slot, monkeypatch):
    library, doc = private_evidence
    calls = []
    rerank_slot(24000)

    def unavailable(*args):
        calls.append(True)
        raise ModelError("MODEL_UNAVAILABLE")

    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    hits = query(client, library.owner, retrieval="HYBRID")
    assert calls == [True]
    assert hits[0]["chunk_id"] == doc["chunk_id"]


def test_valid_citation_provenance(client, private_evidence):
    library, doc = private_evidence
    reply = client.get(citation_path(doc), headers=client.actor_headers(library.owner))
    assert reply.status_code == 200
    assert reply.json()["positions"] == [{"page_no": 1, "provenance": "PAGE"}]
    assert reply.json()["section_path"] == ["Safety"]


def install_fused(monkeypatch, fused):
    """Serve a fixed fusion order without touching lexical, semantic or provider calls."""
    monkeypatch.setattr(retrieval, "retrieval_pipeline", lambda: FusedPipeline(fused))
    monkeypatch.setattr(
        ModelGateway, "embed", lambda *args: EmbeddingResult(UUID(int=1), 2, [[0.0, 1.0]]),
    )


def test_select_rerank_indices_uses_the_exact_serialized_payload():
    query = 'safety "quoted" procedure'
    documents = ["alpha\nline", "beta\\slash", "gamma"]
    one, two, three = (serialized(query, documents[:size]) for size in (1, 2, 3))
    assert select_rerank_indices(query, documents, three) == [0, 1, 2]
    assert select_rerank_indices(query, documents, three - 1) == [0, 1]
    assert select_rerank_indices(query, documents, two) == [0, 1]
    assert select_rerank_indices(query, documents, one) == [0]
    # Escapes, quotes and list framing count; a raw character count would wrongly fit.
    assert three > len(query) + sum(map(len, documents))
    assert select_rerank_indices(query, documents, len(query) + sum(map(len, documents))) == []


def test_select_rerank_indices_keeps_rank_order_and_maps_surviving_documents():
    query = "maintenance"
    later = f"maintenance {'x' * 400}"
    documents = ["maintenance alpha", later, "maintenance charlie"]
    survived = [documents[0], documents[2]]
    assert select_rerank_indices(query, documents, serialized(query, survived)) == [0, 2]
    assert select_rerank_indices(query, documents, serialized(query, documents)) == [0, 1, 2]


def test_select_rerank_indices_continues_after_a_leading_oversized_candidate():
    query = "maintenance"
    documents = [f"maintenance {'x' * 400}", "maintenance alpha"]
    assert select_rerank_indices(
        query, documents, serialized(query, documents[1:]),
    ) == [1]


def test_select_rerank_indices_returns_empty_when_nothing_fits():
    assert select_rerank_indices("maintenance", ["maintenance alpha"], 1) == []
    assert select_rerank_indices("maintenance", [], serialized("maintenance", [])) == []


def test_rerank_payload_is_bounded_and_remaps_selected_indices(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", f"maintenance {'b' * 400}", "maintenance charlie")
    library, fused = fused_evidence(bodies)
    budget = serialized("maintenance", [bodies[0], bodies[2]])
    revision = rerank_slot(budget)
    install_fused(monkeypatch, fused)
    sent = []

    def rerank(self, query, documents, context):
        sent.append((query, documents, context))
        return [gateway.RankedCandidate(1, None), gateway.RankedCandidate(0, None)]

    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    evidence = search_evidence(library)
    assert [item.text for item in evidence] == [bodies[2], bodies[0], bodies[1]]
    query, documents, context = sent[0]
    assert documents == [bodies[0], bodies[2]]
    assert serialized(query, documents) == budget
    assert context.expected_model_revision == revision
    assert {source.document_id for source in context.sources} == {
        fused[0].meta["document_id"], fused[2].meta["document_id"],
    }


def test_rerank_without_fitting_candidates_sends_nothing(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(10)
    install_fused(monkeypatch, fused)
    sends, hooks = [], []
    monkeypatch.setattr(ModelGateway, "rerank", lambda *args: sends.append(args))
    evidence = search_evidence(library, before_model_call=lambda: hooks.append(True))
    assert sends == []
    assert hooks == [True]  # only the embedding pre-call ran
    assert [item.text for item in evidence] == list(bodies)


def test_unbound_reranker_keeps_rrf_order_without_a_send(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(None)
    install_fused(monkeypatch, fused)
    sends, hooks = [], []
    monkeypatch.setattr(ModelGateway, "rerank", lambda *args: sends.append(args))
    evidence = search_evidence(library, before_model_call=lambda: hooks.append(True))
    assert sends == []
    assert hooks == [True]
    assert [item.text for item in evidence] == list(bodies)


def test_rerank_presend_hook_runs_after_selection_and_before_the_send(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo", "maintenance charlie")
    library, fused = fused_evidence(bodies)
    rerank_slot(serialized("maintenance", bodies[:1]))
    monkeypatch.setattr(retrieval, "retrieval_pipeline", lambda: FusedPipeline(fused))
    events = []

    def embed(*args):
        events.append("embed")
        return EmbeddingResult(UUID(int=1), 2, [[0.0, 1.0]])

    def rerank(self, query, documents, context):
        events.append(("rerank", documents))
        return [gateway.RankedCandidate(0, None)]

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    search_evidence(library, before_model_call=lambda: events.append("hook"))
    assert events == ["hook", "embed", "hook", ("rerank", [bodies[0]])]


def test_rerank_revision_is_pinned_between_selection_and_send(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(24000)
    install_fused(monkeypatch, fused)
    sends, hooks = [], []
    monkeypatch.setattr(gateway, "invoke", lambda *args: sends.append(True))

    def rebind():
        hooks.append(True)
        if len(hooks) == 2:  # the rerank pre-call, after the embedding pre-call
            rerank_slot(24000)

    evidence = search_evidence(library, strict=True, before_model_call=rebind)
    assert hooks == [True, True]
    assert sends == []
    assert [item.text for item in evidence] == list(bodies)


@pytest.mark.parametrize("reason", ["MODEL_PROCESSING_DENIED", "MODEL_CALL_UNCERTAIN"])
@pytest.mark.parametrize("strict", [False, True])
def test_rerank_errors_keep_fallback_and_strict_propagation(
    fused_evidence, rerank_slot, monkeypatch, reason, strict,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(24000)
    install_fused(monkeypatch, fused)

    def rerank(self, query, documents, context):
        raise ModelError(reason)

    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    if strict:
        with pytest.raises(ModelError, match=f"^{reason}$"):
            search_evidence(library, strict=True)
        return
    assert [item.text for item in search_evidence(library)] == list(bodies)


def personal_library(admin_db, actors):
    return seed_app(admin_db, actors["user"], actors["other"], with_application=False)


def test_lexical_matches_accented_unaccented_and_decomposed_vietnamese(
    client, admin_db, actors,
):
    library = personal_library(admin_db, actors)
    doc = indexed_chunk(
        client, admin_db, library.app, library.owner, body="Hướng dẫn an toàn lao động",
    )
    for needle in ("an toàn", "an toan", unicodedata.normalize("NFD", "an toàn")):
        hits = query(client, library.owner, text=needle)
        assert [hit["chunk_id"] for hit in hits] == [doc["chunk_id"]], needle


def test_lexical_folds_d_stroke_for_folded_matching(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    doc = indexed_chunk(
        client, admin_db, library.app, library.owner, body="Điện áp của máy nén khí là 220V",
    )
    for needle in ("điện", "dien", "Điện áp", "dien ap"):
        hits = query(client, library.owner, text=needle)
        assert doc["chunk_id"] in [hit["chunk_id"] for hit in hits], needle


def test_exact_procurement_code_is_boosted_over_shared_tokens(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    exact = indexed_chunk(
        client, admin_db, library.app, library.owner,
        body="Yêu cầu mua sắm PO-2024-001 đã được duyệt",
    )
    sibling = indexed_chunk(
        client, admin_db, library.app, library.owner,
        body="Yêu cầu mua sắm PO-2024-002 đã được duyệt",
    )
    ids = [hit["chunk_id"] for hit in query(client, library.owner, text="PO-2024-001")]
    assert ids[0] == exact["chunk_id"]
    assert sibling["chunk_id"] in ids


def test_title_and_heading_only_matches_are_returned(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    by_title = indexed_chunk(
        client, admin_db, library.app, library.owner,
        title="Procurement handbook", headings="Rules", body="Unrelated sentence.",
    )
    by_heading = indexed_chunk(
        client, admin_db, library.app, library.owner,
        title="Handbook", headings="Procurement > Rules", body="Another unrelated sentence.",
    )
    ids = [hit["chunk_id"] for hit in query(client, library.owner, text="procurement")]
    assert by_title["chunk_id"] in ids
    assert by_heading["chunk_id"] in ids


def test_query_with_extra_words_keeps_relevant_lexical_hits(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    relevant = indexed_chunk(
        client, admin_db, library.app, library.owner, body="maintenance safety procedure",
    )
    unrelated = indexed_chunk(
        client, admin_db, library.app, library.owner,
        title="Logistics", headings="Warehouse", body="warehouse inventory rotation",
    )
    ids = [
        hit["chunk_id"]
        for hit in query(client, library.owner, text="maintenance safety nonexistentword")
    ]
    assert relevant["chunk_id"] in ids
    assert unrelated["chunk_id"] not in ids


def test_punctuation_only_query_is_safe(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    indexed_chunk(client, admin_db, library.app, library.owner, body="maintenance safety")
    assert query(client, library.owner, text="!!! ??? --") == []


def test_exact_code_matches_only_authorized_sources(client, admin_db, actors):
    mine = personal_library(admin_db, actors)
    foreign = seed_app(admin_db, actors["other"], actors["user"], with_application=False)
    owned = indexed_chunk(
        client, admin_db, mine.app, mine.owner, body="PO-2024-001 approved",
    )
    indexed_chunk(client, admin_db, foreign.app, foreign.owner, body="PO-2024-001 approved")
    hits = query(client, mine.owner, text="PO-2024-001")
    assert [hit["chunk_id"] for hit in hits] == [owned["chunk_id"]]
    assert query(client, actors["admin"], text="PO-2024-001") == []


def test_channels_combine_by_candidate_without_duplicate_hits(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    doc = indexed_chunk(
        client, admin_db, library.app, library.owner, body="an toàn lao động",
    )
    # The accented query matches the original channel and, folded, the folded channel.
    assert [hit["chunk_id"] for hit in query(client, library.owner, text="an toàn")] == [
        doc["chunk_id"]
    ]


def test_lexical_tie_breaking_is_deterministic(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    docs = [
        indexed_chunk(
            client, admin_db, library.app, library.owner, body="identical maintenance text",
        )
        for _ in range(4)
    ]
    first = [hit["chunk_id"] for hit in query(client, library.owner)]
    second = [hit["chunk_id"] for hit in query(client, library.owner)]
    assert first == second
    assert first == sorted(first)
    assert set(first) == {doc["chunk_id"] for doc in docs}


def test_weighted_ranking_prefers_title_match_over_body_match(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    by_title = indexed_chunk(
        client, admin_db, library.app, library.owner,
        title="Maintenance", headings="", body="general notes",
    )
    indexed_chunk(
        client, admin_db, library.app, library.owner,
        title="Handbook", headings="", body="maintenance procedure",
    )
    ids = [hit["chunk_id"] for hit in query(client, library.owner, text="maintenance")]
    assert ids[0] == by_title["chunk_id"]


def test_legacy_profile_rows_stay_unsearchable(client, admin_db, actors):
    library = personal_library(admin_db, actors)
    doc = indexed_chunk(client, admin_db, library.app, library.owner, body="maintenance safety")
    with admin_db.begin() as db:
        db.execute(text(
            "UPDATE cap_ai.document_versions SET index_profile='legacy' WHERE id=:version"
        ), {"version": doc["version_id"]})
    assert query(client, library.owner) == []


def test_select_ranked_candidates_applies_threshold_only_to_fully_scored_results():
    from dxos_ai.knowledge.retrieval import select_ranked_candidates

    candidate = gateway.RankedCandidate
    assert select_ranked_candidates(
        [candidate(0, 0.9), candidate(1, 0.1), candidate(2, 0.7)],
        sent_count=3, threshold=0.5,
    ) == ([0, 2], None)
    # A partial or unscored response cannot qualify the candidates it did not score.
    assert select_ranked_candidates(
        [candidate(0, 0.9), candidate(1, None)], sent_count=2, threshold=0.5,
    ) == ([0, 1], "SCORE_UNAVAILABLE")
    assert select_ranked_candidates(
        [candidate(0, 0.9)], sent_count=2, threshold=0.5,
    ) == ([0], "SCORE_UNAVAILABLE")
    # Without a calibrated threshold the provider rank order is preserved as-is.
    assert select_ranked_candidates(
        [candidate(2, 0.1), candidate(0, None)], sent_count=3, threshold=None,
    ) == ([2, 0], None)


def _bind_calibration(monkeypatch, revision, threshold):
    monkeypatch.setenv("AI_RERANK_CALIBRATION", json.dumps({str(revision): threshold}))
    settings.cache_clear()


def test_calibrated_threshold_filters_unrelated_reranked_candidates(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo", "maintenance charlie")
    library, fused = fused_evidence(bodies)
    revision = rerank_slot(24000)
    install_fused(monkeypatch, fused)
    _bind_calibration(monkeypatch, revision, 0.5)
    try:
        def rerank(self, query, documents, context):
            return [
                gateway.RankedCandidate(0, 0.9),
                gateway.RankedCandidate(1, 0.1),
                gateway.RankedCandidate(2, 0.7),
            ]

        monkeypatch.setattr(ModelGateway, "rerank", rerank)
        evidence = search_evidence(library)
        assert [item.text for item in evidence] == [bodies[0], bodies[2]]
    finally:
        settings.cache_clear()


def test_uncalibrated_reranker_keeps_rank_order(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(24000)
    install_fused(monkeypatch, fused)
    monkeypatch.setenv("AI_RERANK_CALIBRATION", "{}")
    settings.cache_clear()
    try:
        def rerank(self, query, documents, context):
            return [
                gateway.RankedCandidate(1, 0.01),
                gateway.RankedCandidate(0, 0.02),
            ]

        monkeypatch.setattr(ModelGateway, "rerank", rerank)
        evidence = search_evidence(library)
        assert [item.text for item in evidence] == [bodies[1], bodies[0]]
    finally:
        settings.cache_clear()


def test_calibration_is_keyed_by_the_bound_model_revision(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha", "maintenance bravo")
    library, fused = fused_evidence(bodies)
    rerank_slot(24000)
    install_fused(monkeypatch, fused)
    _bind_calibration(monkeypatch, uuid4(), 0.99)
    try:
        def rerank(self, query, documents, context):
            return [
                gateway.RankedCandidate(0, 0.1),
                gateway.RankedCandidate(1, 0.2),
            ]

        monkeypatch.setattr(ModelGateway, "rerank", rerank)
        evidence = search_evidence(library)
        assert [item.text for item in evidence] == [bodies[0], bodies[1]]
    finally:
        settings.cache_clear()


def test_rerank_sends_contextual_index_text_but_evidence_stays_body(
    fused_evidence, rerank_slot, monkeypatch,
):
    bodies = ("maintenance alpha",)
    library, fused = fused_evidence(bodies)
    fused[0].meta["index_text"] = "Document: Handbook\n\nmaintenance alpha"
    rerank_slot(24000)
    install_fused(monkeypatch, fused)
    sent = []

    def rerank(self, query, documents, context):
        sent.append(documents)
        return [gateway.RankedCandidate(0, None)]

    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    evidence = search_evidence(library)
    assert sent == [["Document: Handbook\n\nmaintenance alpha"]]
    assert [item.text for item in evidence] == ["maintenance alpha"]


def _fused_meta(doc, citation, text, section, element="#/texts/1"):
    return Document(id=str(citation), content=text, meta={
        "citation_id": citation,
        "document_id": UUID(doc["document_id"]),
        "version_id": UUID(doc["version_id"]),
        "title": "Safety",
        "text": text,
        "provenance": {
            "pages": [1], "section_path": list(section), "element_ids": [element],
        },
    })


def test_duplicate_evidence_collapses_only_within_the_same_span(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = indexed_chunk(
        client, admin_db, library.app, library.owner, body="maintenance safety",
    )
    other_doc = indexed_chunk(
        client, admin_db, library.app, library.owner, body="maintenance safety",
    )
    base = _fused_meta(doc, uuid4(), "maintenance safety", ("Safety",))
    duplicate = _fused_meta(doc, uuid4(), "maintenance   safety", ("Safety",))
    other_section = _fused_meta(doc, uuid4(), "maintenance safety", ("Other",))
    foreign = _fused_meta(other_doc, uuid4(), "maintenance safety", ("Safety",))
    monkeypatch.setattr(
        retrieval, "retrieval_pipeline",
        lambda: FusedPipeline([base, duplicate, other_section, foreign]),
    )
    evidence = search_knowledge(
        library.owner, "maintenance", Scope(kind="PERSONAL"),
        operation_key=f"search:{uuid4()}", limit=10, hybrid=False,
    )
    assert [item.citation_id for item in evidence] == [
        base.meta["citation_id"], other_section.meta["citation_id"],
        foreign.meta["citation_id"],
    ]


def chunk_evidence(doc, ordinal, body, section=("Safety",), element="#/texts/1"):
    return _fused_meta(doc, doc["chunk_ids"][ordinal], body, section, element)


def fused_search(library, documents, monkeypatch, *, limit=10):
    monkeypatch.setattr(
        retrieval, "retrieval_pipeline", lambda: FusedPipeline(documents),
    )
    return search_knowledge(
        library.owner, "maintenance", Scope(kind="PERSONAL"),
        operation_key=f"search:{uuid4()}", limit=limit, hybrid=False,
    )


def test_expansion_keeps_all_ranked_anchors_before_neighbors(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (ordinal, f"maintenance anchor {ordinal}", ("Safety",), f"#/texts/{ordinal}")
        for ordinal in range(7)
    ])
    anchors = [chunk_evidence(doc, ordinal, f"maintenance anchor {ordinal}")
               for ordinal in range(1, 6)]
    evidence = fused_search(library, anchors, monkeypatch, limit=5)
    assert [item.citation_id for item in evidence] == [
        anchor.meta["citation_id"] for anchor in anchors
    ]


def test_figure_caption_hit_reports_a_derived_caption_warning(client, admin_db, actors):
    from dxos_ai.knowledge.retrieval import resolve_citation

    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "an image clearly shows the pressure gauge", (), ("#/pictures/1",)),
    ])
    with admin_db.begin() as db:
        db.execute(text(
            "UPDATE cap_ai.document_chunks SET chunk_type='FIGURE' WHERE id=:id"
        ), {"id": doc["chunk_ids"][0]})
    with Session(engine()) as session:
        item = resolve_citation(
            session, library.owner, doc["chunk_ids"][0],
            document_id=UUID(doc["document_id"]), version_id=UUID(doc["version_id"]),
        )
    assert item is not None and item.chunk_type == "FIGURE"
    assert item.hit()["warnings"] == ["DERIVED_CAPTION"]


def test_neighbor_expansion_retrieves_the_adjacent_exception_paragraph(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
        (1, "Exception: stop the pump when pressure exceeds 8 bar.", ("Safety",), "#/texts/2"),
        (2, "Closing notes.", ("Safety",), "#/texts/3"),
    ])
    evidence = fused_search(
        library, [chunk_evidence(doc, 0, "maintenance safety valve")], monkeypatch,
    )
    assert [item.text for item in evidence] == [
        "maintenance safety valve",
        "Exception: stop the pump when pressure exceeds 8 bar.",
    ]
    assert all(resolves(library.owner, item) for item in evidence)


def resolves(actor, item):
    from dxos_ai.knowledge.retrieval import resolve_citation

    with Session(engine()) as session:
        return resolve_citation(
            session, actor, item.citation_id,
            document_id=item.document_id, version_id=item.version_id,
        ) is not None


def test_old_version_citation_is_unavailable_after_a_version_change(
    client, admin_db, actors,
):
    from dxos_ai.knowledge.retrieval import resolve_citation

    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
    ])
    with admin_db.begin() as db:
        newer = db.scalar(text("""
            INSERT INTO cap_ai.document_versions(
                document_id,sha256,size_bytes,media_type
            ) VALUES (:doc,:sha,1,'text/markdown') RETURNING id
        """), {"doc": doc["document_id"], "sha": "f" * 64})
        db.execute(text(
            "UPDATE cap_ai.documents SET active_version=:version WHERE id=:doc"
        ), {"version": newer, "doc": doc["document_id"]})
    with Session(engine()) as session:
        assert resolve_citation(
            session, library.owner, doc["chunk_ids"][0],
            document_id=UUID(doc["document_id"]), version_id=UUID(doc["version_id"]),
        ) is None


def test_expansion_stays_within_section_and_active_version(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
        (1, "Other section text.", ("Operations",), "#/texts/2"),
    ])
    foreign_library = seed_app(admin_db, actors["other"], actors["user"], with_application=False)
    foreign = chunked_document(
        client, admin_db, foreign_library.app, foreign_library.owner, [
            (1, "Foreign adjacent text.", ("Safety",), "#/texts/1"),
        ],
    )
    evidence = fused_search(
        library, [chunk_evidence(doc, 0, "maintenance safety valve")], monkeypatch,
    )
    texts = [item.text for item in evidence]
    assert texts == ["maintenance safety valve"]
    assert foreign["chunk_ids"][1] not in {item.citation_id for item in evidence}


class WithdrawingPipeline(FusedPipeline):
    def __init__(self, documents, admin_db, document_id):
        super().__init__(documents)
        self.admin_db = admin_db
        self.document_id = document_id

    def run(self, inputs):
        with self.admin_db.begin() as db:
            db.execute(text(
                "UPDATE cap_ai.documents SET active_version=NULL WHERE id=:doc"
            ), {"doc": self.document_id})
        return {"fusion": {"documents": self.documents}}


def test_source_withdrawn_between_ranking_and_expansion_is_excluded(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
        (1, "Exception paragraph.", ("Safety",), "#/texts/2"),
    ])
    anchor = chunk_evidence(doc, 0, "maintenance safety valve")
    monkeypatch.setattr(
        retrieval, "retrieval_pipeline",
        lambda: WithdrawingPipeline([anchor], admin_db, doc["document_id"]),
    )
    evidence = search_knowledge(
        library.owner, "maintenance", Scope(kind="PERSONAL"),
        operation_key=f"search:{uuid4()}", limit=10, hybrid=False,
    )
    assert evidence == []


def test_duplicate_neighbor_appears_once_and_limit_is_respected(
    client, admin_db, actors, monkeypatch,
):
    library = personal_library(admin_db, actors)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "neighbor zero", ("Safety",), "#/texts/1"),
        (1, "maintenance anchor one", ("Safety",), "#/texts/2"),
        (2, "maintenance anchor two", ("Safety",), "#/texts/3"),
        (3, "neighbor three", ("Safety",), "#/texts/4"),
    ])
    anchors = [
        chunk_evidence(doc, 1, "maintenance anchor one"),
        chunk_evidence(doc, 2, "maintenance anchor two"),
    ]
    evidence = fused_search(library, anchors, monkeypatch, limit=10)
    ids = [item.citation_id for item in evidence]
    assert len(ids) == len(set(ids)) == 4
    assert set(ids) == set(doc["chunk_ids"].values())

    limited = fused_search(library, anchors[:1], monkeypatch, limit=2)
    assert [item.text for item in limited] == ["maintenance anchor one", "neighbor zero"]
