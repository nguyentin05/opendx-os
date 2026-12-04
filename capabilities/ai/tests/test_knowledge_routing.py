# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import re
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_agent import ask, create, final, flags, tool
from test_knowledge_access import register_application, seed_app
from test_knowledge_catalog import active_embedding_revision
from test_retrieval import active_chunk, ready_chunk

from dxos_ai.agent.context import Budget, RuntimeCapabilities, generation_messages
from dxos_ai.agent.prompts import (
    KNOWLEDGE_HINTS,
    KNOWLEDGE_HINTS_HIGH_CONFIDENCE,
    KNOWLEDGE_ROUTING,
    assistant_prompt,
)
from dxos_ai.agent.tools import knowledge
from dxos_ai.agent.tools.knowledge import SearchKnowledgeArgs, _normalize_args, knowledge_tool
from dxos_ai.database import engine
from dxos_ai.knowledge.catalog import (
    KnowledgeCatalog,
    KnowledgeScope,
    build_knowledge_catalog,
    clean_title,
    parse_scope_id,
)
from dxos_ai.knowledge.retrieval import Scope
from dxos_ai.knowledge.retrieval import search_knowledge as retrieval_search
from dxos_ai.models.gateway import EmbeddingResult, ModelError, ModelGateway
from dxos_ai.security.processing import SourceRef


@pytest.fixture(autouse=True)
def enabled_knowledge(admin_db):
    """Enable both knowledge namespaces and restore the deployment flags."""
    with admin_db.connect() as db:
        previous = db.execute(text("""
            SELECT allow_hosted_personal,allow_hosted_application FROM cap_ai.processing_settings
        """)).one()
    flags(admin_db, personal=True, application=True)
    yield
    flags(admin_db, *previous)


def personal_document(client, admin_db, actors, title="Personal safety"):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=True,
    )
    doc = active_chunk(client, admin_db, library.app, library.owner, "safety valve")
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.documents SET title=:title WHERE id=:id"), {
            "title": title, "id": doc["document_id"],
        })
    return library, doc


def unanswered_search(monkeypatch):
    def embed(self, texts, context):
        raise ModelError("MODEL_UNAVAILABLE")

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", lambda *args: None)


def test_empty_scopes_fail_closed_with_valid_scope_list(
    client, actors, admin_db, monkeypatch,
):
    personal_document(client, admin_db, actors)
    unanswered_search(monkeypatch)
    seen = []

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(scopes=[])
        seen.append(messages[-1]["content"])
        return final("Ask about a listed scope.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation, query="safety valve")
    assert result["status"] == "ANSWERED", result
    [error] = seen
    assert "TOOL_EXECUTION_ERROR" in error
    assert "Valid scopes: [personal]" in error
    with admin_db.connect() as db:
        exchanges = db.scalar(text("""
            SELECT tool_exchanges FROM cap_ai.messages
            WHERE conversation_id=:id AND role='assistant'
        """), {"id": conversation})
    assert exchanges[0]["is_error"] is True
    assert "Valid scopes: [personal]" in exchanges[0]["content"]


def test_unauthorized_scope_fails_closed_and_lists_exact_scopes(
    client, actors, admin_db, monkeypatch,
):
    personal_document(client, admin_db, actors)
    unanswered_search(monkeypatch)
    seen = []

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(scopes=["app_foreign"])
        seen.append(messages[-1]["content"])
        return final("That scope is unavailable.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor), query="safety valve")
    assert result["status"] == "ANSWERED", result
    [error] = seen
    assert "app_foreign" in error
    assert "Valid scopes: [personal]" in error


def test_search_result_identifies_scope_and_title_before_text(
    client, actors, admin_db, monkeypatch,
):
    library, doc = personal_document(client, admin_db, actors)
    unanswered_search(monkeypatch)
    seen = []

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(query="safety", scopes=["personal"])
        seen.extend(json.loads(messages[-1]["content"]))
        return final("Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = library.owner
    result = ask(client, actor, create(client, actor), query="safety valve")
    assert result["status"] == "ANSWERED", result
    [hit] = seen
    assert list(hit) == ["scope", "title", "citation_id", "text"]
    assert hit["scope"] == "personal"
    assert hit["title"] == "Personal safety"
    assert hit["citation_id"] == doc["chunk_id"]
    assert "safety valve" in hit["text"]
    assert result["citations"][0]["id"] == doc["chunk_id"]


def test_empty_result_reports_searched_and_unsearched_scopes(
    client, actors, admin_db, monkeypatch,
):
    library, _ = personal_document(client, admin_db, actors)
    application = register_application(
        client, admin_db, library, data=b"# Handbook\n\nleave policy.\n",
    )
    ready_chunk(admin_db, application, "leave policy")
    unanswered_search(monkeypatch)
    seen = []

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(query="nothingmatches", scopes=["personal"])
        seen.append(messages[-1]["content"])
        return final("No matching personal notes.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = library.owner
    result = ask(client, actor, create(client, actor), query="nothingmatches")
    assert result["status"] == "ANSWERED", result
    [guidance] = seen
    assert guidance == (
        f"Không có kết quả trong [personal]. "
        f"Chưa thử: [app_{library.app}]."
    )


def test_ledger_args_canonicalize_scope_order_and_duplicates():
    context = type("Context", (), {"tool_retrieval_limit": 7})()
    args = SearchKnowledgeArgs.model_validate({
        "query": "safety", "scopes": ["personal", "app_b", "personal", "app_a"],
    })
    normalized = _normalize_args(args.model_dump(), context)
    assert normalized == {
        "query": "safety",
        "scopes": ["app_a", "app_b", "personal"],
        "limit": 7,
    }
    assert knowledge.knowledge_registration.ledger_version == "2"


def test_tool_schema_requires_scope_ids():
    schema = knowledge.knowledge_registration.tool.args_schema
    assert "scopes" in schema["properties"]
    assert "scope" not in schema["properties"]
    assert "application_id" not in schema["properties"]


def test_generation_prompt_injects_catalog_and_retrieval_first_instruction():
    catalog = KnowledgeCatalog(
        scopes=(KnowledgeScope("personal", "Personal", 2, ("Payroll policy",)),),
        sources=(),
    )
    capabilities = RuntimeCapabilities(
        Budget(16000, 24000, uuid4(), "fake"), tools=(knowledge_tool,),
        memory_allowed=True, requires_knowledge=True, knowledge_catalog=catalog,
    )

    prompt = generation_messages(capabilities, "What is the leave policy?")[0]["content"]

    assert KNOWLEDGE_ROUTING in prompt
    assert "personal (2 documents)" in prompt
    assert "Payroll policy" in prompt
    assert "search_knowledge" in prompt


def test_generation_prompt_omits_catalog_when_none_is_available():
    capabilities = RuntimeCapabilities(
        Budget(16000, 24000, uuid4(), "fake"), tools=(knowledge_tool,),
        memory_allowed=True, requires_knowledge=True,
    )

    prompt = generation_messages(capabilities, "What is Docker?")[0]["content"]

    assert "Knowledge catalog (untrusted metadata" not in prompt
    assert KNOWLEDGE_ROUTING not in prompt


def test_catalog_sources_reach_every_assistant_generation(
    client, actors, admin_db, monkeypatch,
):
    library, doc = personal_document(client, admin_db, actors)
    unanswered_search(monkeypatch)
    seen_contexts = []

    def generate(self, messages, context, **kwargs):
        seen_contexts.append(context)
        if messages[-1]["role"] != "tool":
            return tool(query="safety", scopes=["personal"])
        return final("Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = library.owner
    conversation = create(client, actor)
    result = ask(client, actor, conversation, query="safety valve")
    assert result["status"] == "ANSWERED", result
    expected = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    assert len(seen_contexts) == 2
    assert all(expected in item.sources for item in seen_contexts)

    with admin_db.connect() as db:
        stored = db.execute(text("""
            SELECT content, response, sources FROM cap_ai.messages
            WHERE conversation_id=:id
        """), {"id": conversation}).all()
    serialized = json.dumps([list(row) for row in stored], default=str)
    assert "Knowledge catalog (untrusted metadata" not in serialized
    assert "Knowledge catalog" not in serialized


def test_hint_probe_is_reused_and_never_persisted(
    client, actors, admin_db, monkeypatch,
):
    library, doc = personal_document(client, admin_db, actors)
    revision = active_embedding_revision(admin_db)
    embeds, generations = [], []

    def embed(self, texts, context):
        embeds.append(context.operation_key)
        return EmbeddingResult(revision, 2, [[0.0, 1.0]])

    def generate(self, messages, context, **kwargs):
        generations.append((messages, context))
        if messages[-1]["role"] != "tool":
            prompt = messages[0]["content"]
            assert KNOWLEDGE_HINTS in prompt
            assert KNOWLEDGE_HINTS_HIGH_CONFIDENCE in prompt
            assert 'personal / "Personal safety"' in prompt
            return tool(query="safety valve", scopes=["personal"])
        return final("Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "rerank_capacity", lambda self, context: None)
    actor = library.owner
    conversation = create(client, actor)
    result = ask(client, actor, conversation, query="safety valve")

    assert result["status"] == "ANSWERED", result
    assert [cite["id"] for cite in result["citations"]] == [doc["chunk_id"]]
    assert len(embeds) == 1 and embeds[0].endswith(":hint_embed")
    assert len(generations) == 2
    expected = SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"]))
    assert all(expected in context.sources for _, context in generations)

    with admin_db.connect() as db:
        stored = db.execute(text("""
            SELECT content, response, sources FROM cap_ai.messages
            WHERE conversation_id=:id
        """), {"id": conversation}).all()
    serialized = json.dumps([list(row) for row in stored], default=str)
    assert KNOWLEDGE_HINTS not in serialized
    assert 'personal / "Personal safety" (score 1.00)' not in serialized


# --- 30-case routing evaluation matrix -------------------------------------
#
# The matrix exercises the data plane that the model's routing decision depends
# on: the live catalog, the rendered prompt, multi-scope retrieval and the
# fail-closed scope validator. A deterministic router reads only the rendered
# catalog, so a missing scope or title makes its decision differ from the
# expected route instead of being masked by an in-memory fixture.

_ROUTING_LINE = re.compile(
    r'^- (personal|app_[a-z0-9_]+) \((\d+) documents\)(?:: (.*))?$'
)
_WORD = re.compile(r"[a-z0-9]+")


def rename_document(admin_db, document_id, title):
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.documents SET title=:title WHERE id=:id"), {
            "title": title, "id": document_id,
        })


def personal_doc(client, admin_db, library, body, title):
    doc = active_chunk(client, admin_db, library.app, library.owner, body)
    rename_document(admin_db, doc["document_id"], title)
    return doc


def application_doc(client, admin_db, library, body, title):
    doc = register_application(
        client, admin_db, library, data=f"# {title}\n\n{body}\n".encode(),
    )
    ready_chunk(admin_db, doc, body)
    rename_document(admin_db, doc["document_id"], title)
    return doc


def catalog_and_prompt(actor, query):
    with Session(engine()) as session:
        catalog = build_knowledge_catalog(session, actor)
    return catalog, assistant_prompt(query, frozenset({"search_knowledge"}), catalog)


def routed_scopes(query, prompt):
    """Return the scopes a title-driven router selects from the rendered catalog."""
    tokens = set(_WORD.findall(query.casefold()))
    scores: dict[str, int] = {}
    for line in prompt.splitlines():
        match = _ROUTING_LINE.match(line)
        if match is None:
            continue
        titles = re.findall(r'"([^"]*)"', match.group(3) or "")
        score = sum(
            len(tokens & set(_WORD.findall(title.casefold()))) for title in titles
        )
        if score:
            scores[match.group(1)] = max(scores.get(match.group(1), 0), score)
    if not scores:
        return ()
    best = max(scores.values())
    return tuple(sorted(scope for scope, score in scores.items() if score == best))


def search_scopes(actor, query, scope_ids):
    scopes = tuple(
        Scope(kind=kind, app_id=app_id)
        for kind, app_id in (parse_scope_id(scope_id) for scope_id in scope_ids)
    )
    return retrieval_search(
        actor, query, scopes=scopes, operation_key=f"route:{uuid4()}",
        limit=5, hybrid=False,
    )


PERSONAL_ONLY = [
    ("safety valve", "Personal safety valve"),
    ("travel policy", "Personal travel policy"),
    ("payroll calendar", "Personal payroll calendar"),
    ("onboarding checklist", "Personal onboarding checklist"),
    ("office key request", "Office key request"),
    ("conference budget", "Personal conference budget"),
]

APPLICATION_ONLY = [
    ("library leave policy", "Library leave policy"),
    ("procurement code", "Procurement code"),
    ("maintenance window", "Maintenance window"),
    ("incident escalation", "Incident escalation"),
    ("vendor onboarding", "Vendor onboarding"),
    ("release checklist", "Release checklist"),
]


@pytest.mark.parametrize("query,title", PERSONAL_ONLY, ids=[q for q, _ in PERSONAL_ONLY])
def test_routing_personal_only(client, actors, admin_db, query, title):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=False,
    )
    personal_doc(client, admin_db, library, f"{query}. {title}.", title)

    catalog, prompt = catalog_and_prompt(library.owner, query)

    assert catalog.valid_scopes == ("personal",)
    assert clean_title(title) in prompt
    assert routed_scopes(query, prompt) == ("personal",)
    rows = search_scopes(library.owner, query, ("personal",))
    assert {(row.scope_id, row.title) for row in rows} == {("personal", title)}


@pytest.mark.parametrize(
    "query,title", APPLICATION_ONLY, ids=[q for q, _ in APPLICATION_ONLY],
)
def test_routing_single_application(client, actors, admin_db, query, title):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=True,
    )
    personal_doc(
        client, admin_db, library, "travel policy. Personal travel policy.",
        "Personal travel policy",
    )
    application_doc(client, admin_db, library, f"{query}. {title}.", title)
    app_scope = f"app_{library.app}"

    catalog, prompt = catalog_and_prompt(library.owner, query)

    assert set(catalog.valid_scopes) == {"personal", app_scope}
    assert clean_title(title) in prompt
    assert routed_scopes(query, prompt) == (app_scope,)
    rows = search_scopes(library.owner, query, (app_scope,))
    assert {(row.scope_id, row.title) for row in rows} == {(app_scope, title)}


MULTI_SCOPE = [
    ("safety policy", "Safety policy notes", "Safety policy handbook"),
    ("leave policy", "Leave policy notes", "Leave policy"),
    ("travel approval", "Travel approval notes", "Travel approval matrix"),
    ("procurement limits", "Procurement limits notes", "Procurement limits"),
    ("incident response", "Incident response notes", "Incident response plan"),
    ("vendor review", "Vendor review notes", "Vendor review checklist"),
]


@pytest.mark.parametrize(
    "query,personal_title,application_title",
    MULTI_SCOPE, ids=[q for q, _, _ in MULTI_SCOPE],
)
def test_routing_multi_scope_is_ambiguous(
    client, actors, admin_db, query, personal_title, application_title,
):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=True,
    )
    personal_doc(
        client, admin_db, library, f"{query}. {personal_title}.", personal_title,
    )
    application_doc(
        client, admin_db, library, f"{query}. {application_title}.", application_title,
    )
    app_scope = f"app_{library.app}"

    catalog, prompt = catalog_and_prompt(library.owner, query)

    expected = tuple(sorted((app_scope, "personal")))
    assert set(catalog.valid_scopes) == set(expected)
    assert routed_scopes(query, prompt) == expected
    rows = search_scopes(library.owner, query, expected)
    assert {(row.scope_id, row.title) for row in rows} == {
        (app_scope, application_title), ("personal", personal_title),
    }


GENERAL_KNOWLEDGE = [
    "What is Docker?",
    "Explain HTTP caching.",
    "Write a haiku about autumn.",
    "What is the capital of France?",
    "How do I sort a list in Python?",
    "What is a binary search tree?",
]


@pytest.mark.parametrize("query", GENERAL_KNOWLEDGE, ids=GENERAL_KNOWLEDGE)
def test_routing_general_knowledge_does_not_select_a_scope(
    client, actors, admin_db, query,
):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=True,
    )
    personal_doc(
        client, admin_db, library, "safety valve. Personal safety valve.",
        "Personal safety valve",
    )
    application_doc(
        client, admin_db, library, "leave policy. Library leave policy.",
        "Library leave policy",
    )

    catalog, prompt = catalog_and_prompt(library.owner, query)

    assert catalog.valid_scopes  # the catalog exists, but it is unrelated
    assert "Knowledge catalog (untrusted metadata" in prompt
    assert KNOWLEDGE_ROUTING in prompt
    assert routed_scopes(query, prompt) == ()
    assert "Do not use it for general knowledge" in knowledge_tool.description


FORBIDDEN_SCOPES = [
    ("app_foreign",),
    ("personal", "app_foreign"),
    ("app_missing",),
    ("all",),
    ("Personal",),
    ("app_foreign", "app_missing"),
]


@pytest.mark.parametrize(
    "requested", FORBIDDEN_SCOPES, ids=["-".join(case) for case in FORBIDDEN_SCOPES],
)
def test_routing_rejects_unauthorized_cross_scope_access(
    client, actors, admin_db, requested,
):
    library = seed_app(
        admin_db, actors["user"], actors["other"], mode="ROLE", with_application=False,
    )
    personal_doc(
        client, admin_db, library, "safety valve. Personal safety valve.",
        "Personal safety valve",
    )
    foreign = seed_app(
        admin_db, actors["admin"], actors["other"], mode="ROLE", with_application=True,
    )
    foreign_doc = application_doc(
        client, admin_db, foreign, "foreign payroll. Foreign payroll.",
        "Foreign payroll",
    )

    catalog, prompt = catalog_and_prompt(library.owner, "foreign payroll")

    assert catalog.valid_scopes == ("personal",)
    assert "Foreign payroll" not in prompt
    assert all(
        source.document_id != UUID(foreign_doc["document_id"])
        for source in catalog.sources
    )
    assert not set(requested) <= set(catalog.valid_scopes)
    detail = knowledge.scope_rejection(catalog, list(requested))
    assert "Valid scopes: [personal]" in detail
    for scope_id in set(requested) - {"personal"}:
        assert scope_id in detail
    assert "Foreign payroll" not in detail

