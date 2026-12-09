# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from hashlib import sha256
from uuid import UUID, uuid4

import model_double
import pytest
from sqlalchemy import text
from test_knowledge_access import seed_app
from test_model_gateway import bind, flags, register
from test_retrieval import active_chunk, chunked_document

from dxos_ai.agent import conversations
from dxos_ai.agent.context import budget_for, fits
from dxos_ai.agent.tools import knowledge
from dxos_ai.config import settings
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway, ProviderResult
from dxos_ai.models.gateway import invoke as invoke_provider
from dxos_ai.models.registry import ModelPurpose
from dxos_ai.security.identity import Actor

CONVERSATIONS = "/api/cap/ai/conversations"


def unavailable(*args):
    raise ModelError("MODEL_UNAVAILABLE")


@pytest.fixture(autouse=True)
def llm(client, actors, admin_db, monkeypatch):
    with admin_db.connect() as db:
        previous_revision = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='LLM'"
        ))
        previous_flags = db.execute(text("""
            SELECT allow_hosted_personal,allow_hosted_application FROM cap_ai.processing_settings
        """)).one()
    _, revision = register(client, client.actor_headers(actors["admin"]), ModelPurpose.LLM)
    flags(admin_db, personal=True)
    model_double.install(monkeypatch, unavailable)
    yield UUID(revision)
    flags(admin_db, *previous_flags)
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='LLM'"), {
            "rev": previous_revision,
        })


def create(client, actor):
    response = client.post(CONVERSATIONS, headers=client.actor_headers(actor), json={
        "title": "Private questions",
    })
    assert response.status_code == 201
    return response.json()["id"]


def ask(client, actor, conversation, query="question", key=None):
    response = client.post(
        f"{CONVERSATIONS}/{conversation}/messages",
        headers=client.actor_headers(actor) | {"Idempotency-Key": str(key or uuid4())},
        json={"query": query},
    )
    assert response.status_code == 200, response.text
    return response.json()


def final(answer, ids=()):
    if not ids:
        return ChatResult(answer, [], None, None)
    return ChatResult(json.dumps({
        "answer": answer, "citation_ids": list(ids),
    }), [], None, None)


def tool(query="maintenance", *, call_id="tool-1", call_type="function", scopes=("personal",)):
    return ChatResult(None, [{
        "id": call_id, "type": call_type, "function": {
            "name": "search_knowledge",
            "arguments": json.dumps({"query": query, "scopes": list(scopes)}),
        },
    }], None, None)


def test_general_chat(client, actors, admin_db, monkeypatch):
    calls = []
    reservations = []
    original_load_memory = conversations.load_memory

    def load_memory(session, actor, conversation, seq, **kwargs):
        with admin_db.connect() as db:
            reservations.append(db.scalar(text("""
                SELECT status FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
            """), {"id": conversation, "seq": seq}))
        return original_load_memory(session, actor, conversation, seq, **kwargs)

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        return final("Paris is the capital of France.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(conversations, "load_memory", load_memory)
    actor = actors["user"]
    conversation = create(client, actor)
    key = uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result == {
        "status": "ANSWERED", "answer": "Paris is the capital of France.",
        "reason": None, "citations": [], "message_seq": 2,
    }
    assert ask(client, actor, conversation, key=key) == result
    assert len(calls) == 1
    assert reservations == ["RUNNING"]


@pytest.mark.parametrize("allow_personal", [True, False])
def test_agent_uses_knowledge_tool(client, actors, admin_db, monkeypatch, allow_personal):
    flags(admin_db, personal=allow_personal, application=not allow_personal)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")

    embed_contexts = []

    def embed(self, texts, context):
        embed_contexts.append(context.sources)
        raise ModelError("MODEL_UNAVAILABLE")

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool()
        assert '"ref": "S1"' in messages[-1]["content"]
        assert doc["chunk_id"] not in messages[-1]["content"]
        if sum(message["role"] == "tool" for message in messages) == 1:
            return tool("safety valve", call_id="tool-2")
        return final("Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation)
    assert result["status"] == "ANSWERED"
    assert len(embed_contexts) == 2 and not embed_contexts[0]
    assert str(embed_contexts[1][0].document_id) == doc["document_id"]
    [cite] = result["citations"]
    assert cite["id"] == doc["chunk_id"]
    page = client.get(cite["url"], headers=client.actor_headers(actor))
    assert page.status_code == 200 and "safety valve" in page.json()["snippet"]
    assert page.json()["media_type"] == "text/markdown"
    # The named role opens the original through the role-checked route.
    owner = Actor(actor.user_id, page.json()["read_role"], actor.expires_at)
    original = client.get(
        f"/api/cap/ai/documents/{doc['document_id']}/original",
        headers=client.actor_headers(owner), follow_redirects=False,
    )
    assert original.status_code == 307


def test_configured_tool_retrieval_limit_reaches_the_search(
    client, actors, admin_db, monkeypatch, set_retrieval_limit,
):
    set_retrieval_limit(3)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    searches = []

    def search(actor, query, *, scopes, **kwargs):
        searches.append(kwargs["limit"])
        return []

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool()
        return final("I can help.")

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert result["status"] == "ANSWERED"
    assert searches == [3]


def test_multiple_tool_calls_execute_in_one_step(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    searches, calls = [], []

    def search(actor, query, *, scopes, **kwargs):
        searches.append(query)
        return []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if len(calls) == 1:
            first = tool("first", call_id="call-1").tool_calls[0]
            second = tool("second", call_id="call-2").tool_calls[0]
            return ChatResult(None, [first, second], None, None)
        assert messages[-1]["role"] == "tool"
        assert "call-1" in json.dumps(messages) and "call-2" in json.dumps(messages)
        return final("Both searches ran.")

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation)
    assert (result["status"], result["answer"]) == ("ANSWERED", "Both searches ran.")
    assert searches == ["first", "second"]
    assert len(calls) == 2
    with admin_db.connect() as db:
        exchanges = db.scalar(text("""
            SELECT tool_exchanges FROM cap_ai.messages
            WHERE conversation_id=:id AND role='assistant'
        """), {"id": conversation})
    assert [exchange["tool_call_id"] for exchange in exchanges] == ["call-1", "call-2"]
    # Empty knowledge results are not cached, so no ledger row is recorded.
    assert all(exchange["ledger_id"] is None for exchange in exchanges)


def test_exact_match_ledger_reuses_without_search(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    evidence = Evidence(
        citation_id=UUID(doc["chunk_id"]),
        document_id=UUID(doc["document_id"]),
        version_id=UUID(doc["version_id"]),
        title="Maintenance",
        text="maintenance valve",
        provenance={"pages": [1], "section_path": ["Safety"], "element_ids": ["e1"]},
    )
    searches, calls = [], []

    def search(actor, query, *, scopes, **kwargs):
        searches.append(query)
        return [evidence]

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if messages[-1]["role"] != "tool":
            return tool("valve")
        return final("Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = library.owner
    conversation = create(client, actor)
    assert ask(client, actor, conversation)["status"] == "ANSWERED"
    assert searches == ["valve"]
    assert ask(client, actor, conversation)["status"] == "ANSWERED"
    assert searches == ["valve"]
    assert len(calls) == 4
    with admin_db.connect() as db:
        rows = db.execute(text("""
            SELECT tool_exchanges FROM cap_ai.messages
            WHERE conversation_id=:id AND role='assistant' ORDER BY seq
        """), {"id": conversation}).scalars().all()
    first_exchange, second_exchange = rows[0][0], rows[1][0]
    assert first_exchange["ledger_id"]
    assert second_exchange["ledger_id"] == first_exchange["ledger_id"]
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT turn_seq FROM cap_ai.tool_calls WHERE id=:id
        """), {"id": first_exchange["ledger_id"]}) == 2


def test_tool_argument_error_is_recoverable(client, actors, admin_db, monkeypatch):
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if len(calls) == 1:
            return tool(" " * 501)
        assert messages[-1]["role"] == "tool"
        payload = json.loads(messages[-1]["content"])
        assert payload["error"] == "TOOL_EXECUTION_ERROR"
        assert payload["tool"] == "search_knowledge"
        return final("Please shorten the query.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation)
    assert (result["status"], result["answer"]) == ("ANSWERED", "Please shorten the query.")
    with admin_db.connect() as db:
        exchanges = db.scalar(text("""
            SELECT tool_exchanges FROM cap_ai.messages
            WHERE conversation_id=:id AND role='assistant'
        """), {"id": conversation})
    assert [exchange["is_error"] for exchange in exchanges] == [True]
    assert exchanges[0]["tool_name"] == "search_knowledge"


def test_general_after_personal_hit_returns_answer(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    keys = []

    def generate(self, messages, context, **kwargs):
        keys.append(context.operation_key.rsplit(":", 2)[-2:])
        if messages[-1]["role"] != "tool":
            return tool("maintenance")
        assert "maintenance procedure" in messages[-1]["content"]
        return final("Docker chạy ứng dụng trong container.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation, query="/personal Docker là gì?")
    assert (result["status"], result["reason"]) == ("ANSWERED", None)
    assert result["answer"] == "Docker chạy ứng dụng trong container." and result["citations"] == []
    assert keys == [["generate", "0"], ["generate", "1"]]


@pytest.mark.parametrize("with_citation", [True, False])
@pytest.mark.parametrize("change", ["role", "embedding"])
def test_conversation_owner_only_and_revoked_memory(
    client, actors, admin_db, monkeypatch, change, with_citation,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")
    ids = [doc["chunk_id"]] if with_citation else []
    answers = iter([tool(), final("Private policy answer", ids)])

    def generate(self, messages, context, **kwargs):
        if messages[-1]["content"] == "new question":
            assert "Private policy answer" not in json.dumps(messages)
            assert not context.sources
            return final("Safe answer")
        return next(answers)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result["status"] == "ANSWERED"
    assert [cite["id"] for cite in result["citations"]] == ids
    assert ask(client, actor, conversation, key=key) == result
    foreign = client.actor_headers(actors["admin"])
    assert client.get(f"{CONVERSATIONS}/{conversation}", headers=foreign).status_code == 404
    if with_citation:
        [cite] = result["citations"]
        assert client.get(cite["url"], headers=foreign).status_code == 404
    with admin_db.begin() as db:
        if change == "role":
            db.execute(text("""
                DELETE FROM core.user_roles WHERE user_id=:user AND role_name=:role
            """), {"user": library.owner.user_id, "role": library.owner.role})
        else:
            db.execute(text(
                "UPDATE cap_ai.model_slots SET revision=NULL WHERE purpose='EMBEDDING'"
            ))
    history = client.get(f"{CONVERSATIONS}/{conversation}", headers=client.actor_headers(actor))
    assert history.status_code == 200 and "Private policy answer" in history.text
    if with_citation:
        assert client.get(cite["url"], headers=client.actor_headers(actor)).status_code == 404
    assert ask(client, actor, conversation, key=key) == {
        "status": "UNAVAILABLE", "reason": "AUTHORIZATION_CHANGED",
        "answer": None, "citations": [],
    }
    assert ask(client, actor, conversation, query="new question")["answer"] == "Safe answer"


def test_revocation_after_generation_withholds_answer_before_persistence(
    client, actors, admin_db, monkeypatch,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")
    sent = []

    def invoke(model, payload, before_send):
        before_send()
        sent.append(payload)
        if len(sent) == 1:
            return ProviderResult(tool())
        assert len(sent) == 2
        assert '"ref": "S1"' in payload["messages"][-1]["content"]
        assert doc["chunk_id"] not in payload["messages"][-1]["content"]
        with admin_db.begin() as db:
            db.execute(text("UPDATE cap_ai.documents SET active_version=NULL WHERE id=:id"), {
                "id": doc["document_id"],
            })
        return ProviderResult(final("Private answer about the valve.", [doc["chunk_id"]]))

    model_double.install(monkeypatch, invoke)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    actor = library.owner
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result == {
        "status": "UNAVAILABLE", "reason": "AUTHORIZATION_CHANGED",
        "answer": None, "citations": [], "message_seq": 2,
    }
    assert ask(client, actor, conversation, key=key) == result
    assert len(sent) == 2
    with admin_db.connect() as db:
        stored = db.execute(text("""
            SELECT content,response,sources FROM cap_ai.messages
            WHERE conversation_id=:id AND seq=2
        """), {"id": conversation}).one()
    assert stored == ("", result, [])


def test_historical_no_evidence_response_is_readable_and_replayed(
    client, actors, admin_db, monkeypatch,
):
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    historical = {
        "status": "NO_EVIDENCE", "mode": "INSUFFICIENT", "reason": None,
        "answer": None, "citations": [], "message_seq": 2,
    }
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.messages(conversation_id,seq,role,content,status,
                client_turn_id,response)
            VALUES (:id,1,'user','question','RECEIVED',:key,NULL),
                (:id,2,'assistant','','NO_EVIDENCE',NULL,CAST(:response AS jsonb))
        """), {"id": conversation, "key": key, "response": json.dumps(historical)})
    sends = []

    def generate(*args, **kwargs):
        sends.append(True)
        return final("Unexpected new answer")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    response = client.get(f"{CONVERSATIONS}/{conversation}", headers=client.actor_headers(actor))
    assert response.status_code == 200
    assert response.json()["messages"][-1]["response"] == historical
    assert ask(client, actor, conversation, key=key) == historical
    assert sends == []


@pytest.mark.parametrize(("response", "reason"), [
    pytest.param(final(""), "INVALID_MODEL_OUTPUT", id="empty-answer"),
    pytest.param(final("  "), "INVALID_MODEL_OUTPUT", id="blank-answer"),
    pytest.param(final("unsafe\x00answer"), "INVALID_MODEL_OUTPUT", id="nul"),
    pytest.param(final("\ud800"), "INVALID_MODEL_OUTPUT", id="invalid-unicode"),
    pytest.param(
        ChatResult('{"citation_ids":[]}', [], None, None),
        "INVALID_MODEL_OUTPUT", id="missing-answer",
    ),
    pytest.param(
        ChatResult('{"answer":9}', [], None, None),
        "INVALID_MODEL_OUTPUT", id="non-string-answer",
    ),
    pytest.param(
        ChatResult('{"answer":"Unverified","citation_ids":"bad"}', [], None, None),
        "INVALID_MODEL_OUTPUT", id="non-list-citation-ids",
    ),
    (tool(call_id=""), "INVALID_TOOL_CALL"),
    pytest.param(tool(call_type="bogus"), "INVALID_TOOL_CALL", id="unsupported-tool-type"),
])
def test_invalid_output_after_empty_search_cannot_recover(
    client, actors, admin_db, monkeypatch, response, reason,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    calls, searches = [], []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key.rsplit(":", 2)[-2:])
        return tool() if messages[-1]["role"] == "user" else response

    def search(actor, query, *, scopes, **kwargs):
        searches.append(query)
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(knowledge, "search_knowledge", search)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", reason)
    assert result["answer"] is None and result["citations"] == []
    assert calls == [["generate", "0"], ["generate", "1"]]
    assert searches == ["maintenance"]


def assert_clean_call(call, query, revision, operation_key):
    messages, processing, tools = call
    assert [row["role"] for row in messages] == ["system", "user"]
    assert messages[0]["content"] and messages[1] == {"role": "user", "content": query}
    assert tools is None and processing.sources == () and processing.query
    assert processing.expected_model_revision == revision and processing.assistant
    assert processing.operation_key == operation_key


def test_hosted_without_knowledge_skips_memory_and_search(
    client, actors, admin_db, monkeypatch, llm,
):
    actor = actors["user"]
    conversation = create(client, actor)
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: final("Old answer"))
    assert ask(client, actor, conversation, query="Old question")["answer"] == "Old answer"
    flags(admin_db)
    key = uuid4()
    calls = []
    knowledge_calls = []

    def load_memory(*args, **kwargs):
        knowledge_calls.append("memory")

    def compact(*args):
        knowledge_calls.append("compaction")

    def search(*args, **kwargs):
        knowledge_calls.append("search")
        return []

    def generate(self, messages, context, *, tools=None):
        calls.append((messages, context, tools))
        with admin_db.begin() as db:
            assert db.scalar(text("""
                SELECT pg_try_advisory_xact_lock(hashtext('dxos.ai.models'))
            """))
            assert db.scalar(text("""
                SELECT status FROM cap_ai.messages WHERE conversation_id=:id AND client_turn_id=:key
            """), {"id": conversation, "key": key}) == "RUNNING"
        return final("Ask an administrator for the internal procedure.")

    monkeypatch.setattr(conversations, "load_memory", load_memory)
    monkeypatch.setattr(conversations, "compact", compact)
    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    result = ask(client, actor, conversation, query="New question", key=key)
    assert result["status"] == "ANSWERED" and result["citations"] == []
    assert knowledge_calls == []
    [call] = calls
    assert_clean_call(call, "New question", llm, f"turn:{conversation}:{key}:generate:0")


@pytest.mark.parametrize("after_search", [False, True])
def test_processing_denial_recovers_with_only_original_query(
    client, actors, admin_db, monkeypatch, llm, after_search,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance secret passage")
    past = iter([tool(), final("Old private answer", [doc["chunk_id"]])])
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: next(past))
    actor = actors["user"]
    conversation = create(client, actor)
    assert ask(client, actor, conversation, query="Old private question")["status"] == "ANSWERED"
    calls = []

    def generate(self, messages, context, *, tools=None):
        calls.append((messages, context, tools))
        if context.operation_key.endswith(":recovery"):
            return final("I can explain common maintenance practices.", [doc["chunk_id"]])
        assert tools and str(context.sources[0].document_id) == doc["document_id"]
        assert "Old private answer" in json.dumps(messages)
        if after_search and messages[-1]["role"] != "tool":
            return tool("maintenance secret")
        if after_search:
            assert "maintenance secret passage" in messages[-1]["content"]
            assert '"ref": "S1"' in messages[-1]["content"]
            assert doc["chunk_id"] not in messages[-1]["content"]
        raise ModelError("MODEL_PROCESSING_DENIED")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    key = uuid4()
    query = "How does this apply to me?"
    result = ask(client, actor, conversation, query=query, key=key)
    assert (result["status"], result["citations"]) == ("ANSWERED", [])
    assert result["answer"] == "I can explain common maintenance practices."
    assert ask(client, actor, conversation, query=query, key=key) == result
    prefix = f"turn:{conversation}:{key}"
    assert [call[1].operation_key for call in calls] == [
        *(f"{prefix}:generate:{i}" for i in range(1 + after_search)), f"{prefix}:recovery",
    ]
    assert all(c[1].expected_model_revision == llm and c[1].assistant for c in calls)
    assert_clean_call(calls[-1], query, llm, f"{prefix}:recovery")
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT sources FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
        """), {"id": conversation, "seq": result["message_seq"]}) == []


def test_hosted_source_denial_recovers_through_model_gateway(
    client, actors, admin_db, monkeypatch, llm,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance private data")
    responses = iter([
        tool(), final("Document answer", [doc["chunk_id"]]),
        final("Ask the maintenance team for its procedure."),
    ])
    payloads = []

    def invoke(model, payload, before_send):
        if model.purpose != ModelPurpose.LLM:
            raise ModelError("MODEL_UNAVAILABLE")
        before_send()
        assert model.revision == llm
        payloads.append(payload)
        return ProviderResult(next(responses))

    model_double.install(monkeypatch, invoke)
    actor = actors["user"]
    conversation = create(client, actor)
    assert ask(client, actor, conversation, query="Document question")["status"] == "ANSWERED"

    flags(admin_db, application=True)
    key = uuid4()
    query = "What about last month's procedure?"
    result = ask(client, actor, conversation, query=query, key=key)
    assert result["status"] == "ANSWERED" and result["citations"] == []
    assert ask(client, actor, conversation, query=query, key=key) == result
    assert len(payloads) == 3
    assert list(payloads[-1]) == ["messages"]
    assert [row["role"] for row in payloads[-1]["messages"]] == ["system", "user"]
    assert payloads[-1]["messages"][1] == {"role": "user", "content": query}
    with admin_db.connect() as db:
        for suffix, state in [("generate:0", None), ("recovery", "SUCCEEDED")]:
            operation = sha256(f"LLM:turn:{conversation}:{key}:{suffix}".encode()).hexdigest()
            assert db.scalar(text("""
                SELECT state FROM cap_ai.model_operations WHERE operation_key=:key
            """), {"key": operation}) == state


@pytest.mark.parametrize("answer", [
    "Which procedure do you mean?",
    "I could not find a matching procedure.",
])
def test_valid_reply_after_empty_search_finishes_turn(
    client, actors, admin_db, monkeypatch, answer,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    calls = []
    searches = []

    def search(actor, query, *, scopes, **kwargs):
        searches.append(query)
        return []

    def generate(self, messages, context, *, tools=None):
        calls.append(context.operation_key)
        if messages[-1]["role"] == "user":
            return tool("missing internal procedure")
        assert messages[-1]["role"] == "tool"
        assert messages[-1]["content"] == (
            "Không có kết quả trong [personal]. Chưa thử: []."
        )
        return final(answer)

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result == {
        "status": "ANSWERED", "answer": answer, "reason": None,
        "citations": [], "message_seq": 2,
    }
    assert ask(client, actor, conversation, key=key) == result
    assert searches == ["missing internal procedure"]
    assert calls == [f"turn:{conversation}:{key}:generate:{i}" for i in range(2)]


@pytest.mark.parametrize(("response", "reason"), [
    (tool(), "INVALID_TOOL_CALL"),
    (ChatResult('{"answer": 9}', [], None, None), "INVALID_MODEL_OUTPUT"),
    (final("  "), "INVALID_MODEL_OUTPUT"),
    (ChatResult('{"answer":"Unverified","citation_ids":"bad"}', [], None, None),
     "INVALID_MODEL_OUTPUT"),
    (ModelError("MODEL_PROCESSING_DENIED"), "MODEL_PROCESSING_DENIED"),
    (ModelError("MODEL_UNAVAILABLE"), "MODEL_UNAVAILABLE"),
])
def test_recovery_rejects_invalid_outputs_and_does_not_retry(
    client, actors, monkeypatch, response, reason,
):
    calls = []

    def generate(self, messages, context, *, tools=None):
        calls.append(context.operation_key)
        if not context.operation_key.endswith(":recovery"):
            raise ModelError("MODEL_PROCESSING_DENIED")
        if isinstance(response, ModelError):
            raise response
        return response

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert (result["status"], result["reason"], result["answer"], result["citations"]) == (
        "UNAVAILABLE", reason, None, [],
    )
    assert ask(client, actor, conversation, key=key) == result
    prefix = f"turn:{conversation}:{key}"
    assert calls == [f"{prefix}:generate:0", f"{prefix}:recovery"]


def register_reranker(client, actors, admin_db, request):
    auth = client.actor_headers(actors["admin"])
    with admin_db.connect() as db:
        previous = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='RERANKER'"
        ))
    register(client, auth, ModelPurpose.RERANKER)
    request.addfinalizer(lambda: bind(
        client, auth, ModelPurpose.RERANKER, str(previous) if previous else None,
    ))


@pytest.mark.parametrize("stage", ["generate", "embed", "rerank"])
@pytest.mark.parametrize("reason", ["MODEL_PROCESSING_DENIED", "MODEL_CALL_UNCERTAIN"])
def test_model_errors_stop_normal_path(
    client, actors, admin_db, monkeypatch, request, stage, reason,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    if stage == "rerank":
        register_reranker(client, actors, admin_db, request)
    calls = []

    def generate(self, messages, context, *, tools=None):
        if context.operation_key.endswith(":recovery"):
            calls.append("recovery")
            return final("I can offer general guidance.")
        calls.append("generate")
        if stage == "generate":
            raise ModelError(reason)
        return tool()

    def embed(self, texts, context):
        assert context.assistant
        calls.append("embed")
        raise ModelError(reason if stage == "embed" else "MODEL_UNAVAILABLE")

    def rerank(self, query, documents, context):
        assert context.assistant
        calls.append("rerank")
        raise ModelError(reason)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert ask(client, actor, conversation, key=key) == result
    stages = ["generate", "embed", "rerank"]
    expected_calls = stages[:stages.index(stage) + 1]
    if reason == "MODEL_PROCESSING_DENIED":
        assert result["status"] == "ANSWERED" and result["citations"] == []
        expected_calls.append("recovery")
    else:
        assert (result["status"], result["reason"]) == ("UNAVAILABLE", reason)
    assert calls == expected_calls


@pytest.mark.parametrize("assistant", [True, False], ids=["assistant", "fixed-answers"])
def test_wrapped_reranker_policy_denial(client, actors, admin_db, monkeypatch, assistant):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM, endpoint="http://127.0.0.1:8000/v1", execution="LOCAL")
    with admin_db.connect() as db:
        previous_reranker = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='RERANKER'"
        ))
    _, reranker = register(client, auth, ModelPurpose.RERANKER)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve procedure")
    pre_send_checks, rerank_requests, generations = [], [], []
    original_validate = gateway.validate_payload

    def validate_payload(model, payload):
        original_validate(model, payload)
        if model.purpose == ModelPurpose.RERANKER:
            response = client.patch("/api/cap/ai/admin/processing-settings", headers=auth, json={
                "allow_hosted_personal": False, "allow_hosted_application": False,
            })
            assert response.status_code == 200, response.text

    def rerank_transport(request):
        rerank_requests.append(request)
        return gateway.httpx.Response(500)

    class OfflineClient(gateway.httpx.Client):
        def __init__(self, **kwargs):
            super().__init__(transport=gateway.httpx.MockTransport(rerank_transport), **kwargs)

    def invoke(model, payload, before_send):
        if model.purpose == ModelPurpose.RERANKER:
            def check():
                pre_send_checks.append(True)
                before_send()

            return invoke_provider(model, payload, check)
        if model.purpose != ModelPurpose.LLM:
            raise ModelError("MODEL_UNAVAILABLE")
        before_send()
        generations.append(payload)
        if not assistant:
            return ProviderResult(ChatResult("Ask your maintenance team.", [], None, None))
        if len(generations) == 1:
            return ProviderResult(tool())
        return ProviderResult(final("Ask your maintenance team."))

    monkeypatch.setattr(gateway.httpx, "Client", OfflineClient)
    monkeypatch.setattr(gateway, "resolve_destination", lambda model: "93.184.216.34")
    monkeypatch.setattr(gateway, "validate_payload", validate_payload)
    model_double.install(monkeypatch, invoke)
    try:
        if assistant:
            conversation, key = create(client, library.owner), uuid4()
            result = ask(client, library.owner, conversation, query="maintenance", key=key)
        else:
            response = client.post(
                "/api/cap/ai/answers", headers=client.actor_headers(library.owner),
                json={"query": "maintenance", "scope": {"kind": "PERSONAL"}},
            )
            assert response.status_code == 200, response.text
            result = response.json()
        assert pre_send_checks == [True] and rerank_requests == []
        with admin_db.connect() as db:
            assert db.scalar(text("""
                SELECT state FROM cap_ai.model_operations WHERE revision=:rev
            """), {"rev": reranker}) == "FAILED_UNSENT"
        assert result["status"] == "ANSWERED", result
        if assistant:
            assert len(generations) == 2 and list(generations[1]) == ["messages"]
            assert [m["role"] for m in generations[1]["messages"]] == ["system", "user"]
            assert result["citations"] == []
        else:
            assert len(generations) == 1 and len(result["citations"]) == 1
            assert result["answer"] == "Ask your maintenance team."
    finally:
        bind(client, auth, ModelPurpose.RERANKER,
             str(previous_reranker) if previous_reranker else None)


@pytest.mark.parametrize("change", ["policy", "binding"])
def test_search_rechecks_capability_and_pins_binding(
    client, actors, admin_db, monkeypatch, llm, change,
):
    actor = actors["user"]
    calls = []
    searches = []

    def generate(self, messages, context, *, tools=None):
        calls.append((messages, context, tools))
        if context.operation_key.endswith(":recovery"):
            return final("I can offer general guidance.")
        if change == "policy":
            flags(admin_db)
        else:
            register(client, client.actor_headers(actors["admin"]), ModelPurpose.LLM)
        return tool()

    def search(*args, **kwargs):
        searches.append(True)
        return []

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert searches == []
    if change == "policy":
        assert result["status"] == "ANSWERED" and len(calls) == 2
        assert_clean_call(calls[-1], "question", llm, f"turn:{conversation}:{key}:recovery")
    else:
        assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_UNAVAILABLE")
        assert len(calls) == 1


@pytest.fixture
def set_retrieval_limit(client, actors, admin_db):
    with admin_db.connect() as db:
        previous = db.scalar(text("SELECT tool_retrieval_limit FROM cap_ai.assistant_settings"))

    def set_limit(value):
        response = client.patch(
            "/api/cap/ai/admin/assistant-settings", headers=client.actor_headers(actors["admin"]),
            json={"tool_retrieval_limit": value},
        )
        assert response.status_code == 200, response.text

    yield set_limit
    set_limit(previous)


@pytest.fixture
def set_context_limit(client, actors, admin_db):
    with admin_db.connect() as db:
        previous = db.scalar(text("SELECT working_context_limit FROM cap_ai.assistant_settings"))

    def set_limit(value):
        response = client.patch(
            "/api/cap/ai/admin/assistant-settings", headers=client.actor_headers(actors["admin"]),
            json={"working_context_limit": value},
        )
        assert response.status_code == 200, response.text

    yield set_limit
    set_limit(previous)


@pytest.mark.parametrize("limit,input_chars,expect_send", [
    (4096, 24000, False), (8192, 4000, False), (8192, 24000, True),
], ids=["tokens", "characters", "fits"])
def test_current_query_is_preserved_or_rejected_before_gateway_admission(
    client, actors, admin_db, monkeypatch, llm, set_context_limit, limit, input_chars, expect_send,
):
    set_context_limit(limit)
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.models SET input_chars=:cap WHERE revision=:revision"), {
            "cap": input_chars, "revision": llm,
        })
    query = "Đổi? " * 600
    calls = []

    def invoke(model, payload, before_send):
        before_send()
        assert fits(payload["messages"], payload["tools"], budget_for(model, limit))
        calls.append(payload["messages"][-1]["content"])
        return ProviderResult(final("I can help."))

    model_double.install(monkeypatch, invoke)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, query=query, key=key)
    if expect_send:
        assert calls == [query] and result["status"] == "ANSWERED"
    else:
        assert calls == [] and result["reason"] == "MODEL_INPUT_TOO_LARGE"
        with admin_db.connect() as db:
            operation = sha256(f"LLM:turn:{conversation}:{key}:generate:0".encode()).hexdigest()
            assert db.scalar(text("""
                SELECT state FROM cap_ai.model_operations WHERE operation_key=:key
            """), {"key": operation}) is None


def test_setting_lowered_after_search_decision_stops_before_next_send(
    client, actors, monkeypatch, set_context_limit,
):
    set_context_limit(8192)
    sent = []
    generate = ModelGateway.generate

    def invoke(model, payload, before_send):
        before_send()
        sent.append(payload)
        return ProviderResult(tool())

    def lower_after_generation(self, messages, processing, *, tools=None):
        result = generate(self, messages, processing, tools=tools)
        set_context_limit(4096)
        return result

    model_double.install(monkeypatch, invoke)
    monkeypatch.setattr(ModelGateway, "generate", lower_after_generation)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    query = "Đổi? " * 600
    result = ask(client, actor, conversation, query, key)
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_INPUT_TOO_LARGE")
    assert ask(client, actor, conversation, query, key) == result
    assert len(sent) == 1 and sent[0]["messages"][-1]["content"] == query


def test_search_checks_lease_again_before_reranking(
    client, actors, admin_db, monkeypatch, request,
):
    monkeypatch.setenv("AI_MODEL_TIMEOUT_SECONDS", "18")
    settings.cache_clear()
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    register_reranker(client, actors, admin_db, request)
    conversation = create(client, library.owner)
    attempts = []

    def generate(self, messages, context, **kwargs):
        attempts.append("generate")
        return tool()

    def embed(self, texts, context):
        attempts.append("embed")
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.messages SET lease_until=clock_timestamp()+interval '10 seconds'
                WHERE conversation_id=:id AND status='RUNNING'
            """), {"id": conversation})
        raise ModelError("MODEL_UNAVAILABLE")

    def rerank(self, query, documents, context):
        attempts.append("rerank")
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", rerank)
    result = ask(client, library.owner, conversation)
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_UNAVAILABLE")
    assert attempts == ["generate", "embed"]


def test_expired_turn_stops_before_search_and_replays_unavailable(
    client, actors, admin_db, monkeypatch,
):
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    attempts = []

    def generate(self, messages, context, **kwargs):
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.messages SET lease_until=clock_timestamp()-interval '1 second'
                WHERE conversation_id=:id AND status='RUNNING'
            """), {"id": conversation})
        attempts.append("generate")
        return tool()

    def search(*args, **kwargs):
        attempts.append("search")
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(knowledge, "search_knowledge", search)
    failed = client.post(
        f"{CONVERSATIONS}/{conversation}/messages",
        headers=client.actor_headers(actor) | {"Idempotency-Key": str(key)},
        json={"query": "question"},
    )
    assert failed.status_code == 409
    replay = ask(client, actor, conversation, key=key)
    assert (replay["status"], replay["reason"]) == ("UNAVAILABLE", "MODEL_CALL_UNCERTAIN")
    assert attempts == ["generate"]


def test_short_search_can_run_at_maximum_supported_timeout(client, actors, admin_db, monkeypatch):
    monkeypatch.setenv("AI_MODEL_TIMEOUT_SECONDS", "120")
    settings.cache_clear()
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    calls = iter([tool(), final("Inspect the equipment.", [doc["chunk_id"]])])
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: next(calls))
    result = ask(client, library.owner, create(client, library.owner))
    assert result["status"] == "ANSWERED"
    assert [cite["id"] for cite in result["citations"]] == [doc["chunk_id"]]


@pytest.mark.parametrize("cite_earlier", [True, False])
def test_evidence_shrinks_by_complete_hits_but_keeps_earlier_provenance(
    client, actors, admin_db, monkeypatch, set_context_limit, cite_earlier,
):
    limit = 7000
    set_context_limit(limit)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    earlier_text = "alpha " + "a" * 1340
    current_text = "beta " + "b" * 2000
    earlier = active_chunk(client, admin_db, library.app, library.owner, earlier_text)
    current = active_chunk(client, admin_db, library.app, library.owner, current_text)
    payloads, embed_sources = [], []

    def embed(self, texts, processing):
        embed_sources.append({str(source.document_id) for source in processing.sources})
        raise ModelError("MODEL_UNAVAILABLE")

    def invoke(model, payload, before_send):
        before_send()
        payloads.append(payload)
        assert fits(payload["messages"], payload.get("tools"), budget_for(model, limit))
        if len(payloads) == 1:
            return ProviderResult(tool("alpha", call_id="earlier"))
        if len(payloads) == 2:
            return ProviderResult(tool("beta", call_id="current"))
        cited = earlier if cite_earlier else current
        return ProviderResult(final(
            "Based on the supplied evidence.", [cited["chunk_id"]],
        ))

    monkeypatch.setattr(ModelGateway, "embed", embed)
    model_double.install(monkeypatch, invoke)
    conversation = create(client, library.owner)
    result = ask(client, library.owner, conversation, query="Compare the two procedures. " * 15)
    assert len(payloads) == 3 and "tools" in payloads[0] and "tools" not in payloads[-1]
    [earlier_hit] = json.loads(payloads[1]["messages"][-1]["content"])
    assert earlier_hit["text"] == earlier_text
    tool_messages = payloads[-1]["messages"][-4:]
    for i, call_id in [(0, "earlier"), (2, "current")]:
        call, response = tool_messages[i:i + 2]
        assert call["role"] == "assistant" and response["role"] == "tool"
        assert call["tool_calls"][0]["id"] == response["tool_call_id"] == call_id
    assert json.loads(payloads[-1]["messages"][-3]["content"]) == []
    [current_hit] = json.loads(payloads[-1]["messages"][-1]["content"])
    assert current_hit["text"] == current_text
    assert embed_sources == [set(), {earlier["document_id"]}]
    assert result["status"] == "ANSWERED"
    assert result["answer"] == "Based on the supplied evidence."
    expected = [] if cite_earlier else [current["chunk_id"]]
    assert [cite["id"] for cite in result["citations"]] == expected
    with admin_db.connect() as db:
        sources = db.scalar(text("""
            SELECT sources FROM cap_ai.messages WHERE conversation_id=:id AND role='assistant'
        """), {"id": conversation})
    assert {(source["document_id"], source["version_id"]) for source in sources} == {
        (earlier["document_id"], earlier["version_id"]),
        (current["document_id"], current["version_id"]),
    }


def test_search_with_only_oversized_hits_does_not_recover(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(4608)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance " * 400)
    payloads, retrieved = [], []
    original_search = knowledge.search_knowledge

    def search(*args, **kwargs):
        rows = original_search(*args, **kwargs)
        retrieved.extend(rows)
        return rows

    def invoke(model, payload, before_send):
        before_send()
        payloads.append(payload)
        assert len(payloads) == 1
        return ProviderResult(tool())

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    model_double.install(monkeypatch, invoke)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    result = ask(client, library.owner, create(client, library.owner))
    assert retrieved, "Retrieval must succeed before testing the context limit"
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_INPUT_TOO_LARGE")
    assert result["answer"] is None and result["citations"] == []
    assert len(payloads) == 1 and payloads[0]["messages"][-1]["role"] == "user"


def test_agent_requests_markdown_and_preserves_grounding(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")
    answer = "# Inspection\n\n| Step | Result |\n| --- | --- |\n| 1 | Pass |\n\n```text\nOK\n```"
    cited = f"{answer}\n\nSee [Inspection](#cite-{doc['chunk_id']})."
    normalized = f"{answer}\n\nSee [1](#cite-{doc['chunk_id']})."
    prompts = []

    def generate(self, messages, context, **kwargs):
        prompts.append(messages[0]["content"])
        if messages[-1]["role"] != "tool":
            return tool()
        return ChatResult(cited, [], None, None)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert result["answer"] == normalized
    assert [row["id"] for row in result["citations"]] == [doc["chunk_id"]]
    for prompt in prompts:
        assert "Markdown" in prompt and "no raw HTML" in prompt
        assert "outer JSON wrapper" in prompt and "[S1]" in prompt
        assert "exactly one valid JSON object" not in prompt
        assert "citation_ids" not in prompt


def test_agent_passes_expanded_neighbor_to_the_existing_packer(
    client, actors, admin_db, monkeypatch,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
        (1, "Exception: stop the pump when pressure exceeds 8 bar.", ("Safety",), "#/texts/2"),
    ])
    anchor_id = str(doc["chunk_ids"][0])
    neighbor = "Exception: stop the pump when pressure exceeds 8 bar."
    observations = []

    def embed(self, texts, context):
        raise ModelError("MODEL_UNAVAILABLE")

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(query="maintenance")
        hits = json.loads(messages[-1]["content"])
        observations.append(hits)
        return final("Inspect the valve; stop on excess pressure.", [anchor_id])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    result = ask(client, library.owner, create(client, library.owner), query="maintenance")
    assert result["status"] == "ANSWERED", result
    assert [row["id"] for row in result["citations"]] == [anchor_id]
    [hits] = observations
    assert {hit["ref"] for hit in hits} == {"S1", "S2"}
    assert all("citation_id" not in hit for hit in hits)
    assert neighbor in {hit["text"] for hit in hits}


def test_oversized_expanded_evidence_is_skipped_without_truncation(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(5120)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    huge = "Exception: " + "x" * 30000
    doc = chunked_document(client, admin_db, library.app, library.owner, [
        (0, "maintenance safety valve", ("Safety",), "#/texts/1"),
        (1, huge, ("Safety",), "#/texts/2"),
    ])
    anchor_id = str(doc["chunk_ids"][0])
    observations = []

    def embed(self, texts, context):
        raise ModelError("MODEL_UNAVAILABLE")

    def generate(self, messages, context, **kwargs):
        if messages[-1]["role"] != "tool":
            return tool(query="maintenance")
        observations.append(messages[-1]["content"])
        return final("Inspect the valve.", [anchor_id])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    result = ask(client, library.owner, create(client, library.owner), query="maintenance")
    assert result["status"] == "ANSWERED", result
    [observation] = observations
    assert '"ref": "S1"' in observation
    assert anchor_id not in observation
    # The oversized neighbor is dropped whole: no partial "Exception:" prefix is sent.
    assert "Exception:" not in observation


@pytest.mark.parametrize("case", [
    "valid", "missing", "empty", "unknown", "duplicates", "known-and-unknown",
    "non-string-id", "non-array", "null", "long-answer",
])
def test_reply_citations_are_optional_but_must_be_a_list_of_strings(
    client, actors, admin_db, monkeypatch, case,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")
    cid = doc["chunk_id"]
    unknown = str(uuid4())
    answer = "Inspect the valve." if case != "long-answer" else "Inspection procedure. " * 450
    expected = [cid] if case in ("valid", "duplicates", "known-and-unknown", "long-answer") else []
    response = {"answer": answer}
    if case != "missing":
        response["citation_ids"] = {
            "valid": [cid], "empty": [], "unknown": [unknown], "duplicates": [cid, cid],
            "known-and-unknown": [unknown, cid, cid], "non-string-id": [cid, 123],
            "non-array": {"id": cid}, "null": None, "long-answer": [cid],
        }[case]
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if messages[-1]["role"] != "tool":
            return tool()
        hits = json.loads(messages[-1]["content"])
        assert "S1" in {hit["ref"] for hit in hits}
        assert str(context.sources[0].document_id) == doc["document_id"]
        return ChatResult(json.dumps(response), [], None, None)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    conversation = create(client, library.owner)
    key = uuid4()
    result = ask(client, library.owner, conversation, key=key)
    assert ask(client, library.owner, conversation, key=key) == result
    assert len(calls) == 2
    if case in ("non-string-id", "non-array", "null"):
        assert result == {
            "status": "UNAVAILABLE", "reason": "INVALID_MODEL_OUTPUT",
            "answer": None, "citations": [], "message_seq": 2,
        }
        return

    assert (result["status"], result["answer"]) == ("ANSWERED", answer)
    assert [cite["id"] for cite in result["citations"]] == expected
    with admin_db.connect() as db:
        saved = db.execute(text("""
            SELECT content,sources FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
        """), {"id": conversation, "seq": result["message_seq"]}).one()
    assert saved.content == answer
    assert saved.sources == [{
        "document_id": doc["document_id"], "version_id": doc["version_id"],
    }]


@pytest.mark.parametrize("clean", [False, True])
def test_general_answer_is_not_truncated(client, actors, admin_db, monkeypatch, clean):
    if clean:
        flags(admin_db)
    answer = "General explanation. " * 450
    assert len(answer) > 8000
    calls = []

    def generate(self, messages, context, *, tools=None):
        calls.append(tools)
        assert (tools is None) == clean
        return final(answer)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert (result["status"], result["answer"]) == ("ANSWERED", answer)
    assert result["citations"] == [] and len(calls) == 1


def test_grounded_answer_keeps_more_than_eight_citations(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(16384)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    chunks = [(i, f"Maintenance step {i}.", ("Safety",), f"#/texts/{i + 1}") for i in range(9)]
    doc = chunked_document(client, admin_db, library.app, library.owner, chunks)
    rows = [
        Evidence(
            citation_id=UUID(str(doc["chunk_ids"][i])),
            document_id=UUID(str(doc["document_id"])),
            version_id=UUID(str(doc["version_id"])),
            title="Maintenance", text=body,
            provenance={"pages": [1], "section_path": list(section), "element_ids": [element]},
        )
        for i, body, section, element in chunks
    ]
    ids = [str(row.citation_id) for row in rows]
    searches = []
    calls = []

    def search(actor, query, *, scopes, **kwargs):
        assert kwargs["limit"] == 5
        searches.append(query)
        return rows[:5] if query == "maintenance" else rows[5:]

    def generate(self, messages, context, *, tools=None):
        calls.append(context.operation_key)
        if len(calls) == 1:
            return tool()
        if len(calls) == 2:
            return tool("additional steps", call_id="tool-2")
        assert tools is None
        supplied = {
            hit["ref"] for message in messages if message["role"] == "tool"
            for hit in json.loads(message["content"])
        }
        assert supplied == {f"S{index}" for index in range(1, len(ids) + 1)}
        return final("Nine maintenance steps.", ids)

    monkeypatch.setattr(knowledge, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    result = ask(client, library.owner, create(client, library.owner))
    assert result["status"] == "ANSWERED"
    assert [cite["id"] for cite in result["citations"]] == ids
    assert searches == ["maintenance", "additional steps"] and len(calls) == 3


@pytest.mark.parametrize(("content", "status", "reason"), [
    ("Which maintenance procedure do you mean?", "ANSWERED", None),
    ("", "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    ("   ", "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
])
def test_nonempty_search_still_requires_valid_answer(
    client, actors, admin_db, monkeypatch, content, status, reason,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if messages[-1]["role"] != "tool":
            return tool()
        assert '"ref": "S1"' in messages[-1]["content"]
        assert doc["chunk_id"] not in messages[-1]["content"]
        return final(content)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    conversation = create(client, library.owner)
    result = ask(client, library.owner, conversation)
    assert (result["status"], result["reason"]) == (status, reason)
    assert result["citations"] == []
    if status == "ANSWERED":
        assert result["answer"] == content
        with admin_db.connect() as db:
            sources = db.scalar(text("""
                SELECT sources FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
            """), {"id": conversation, "seq": result["message_seq"]})
        assert [source["document_id"] for source in sources] == [doc["document_id"]]
    else:
        assert result["answer"] is None
    assert len(calls) == 2


def test_tool_call_limit_is_unavailable(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance valve")
    calls, searches = [], []

    def generate(self, messages, context, *, tools=None):
        calls.append(context.operation_key)
        return tool(call_id=f"tool-{len(calls)}")

    def search(actor, query, *, scopes, **kwargs):
        searches.append(query)
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(knowledge, "search_knowledge", search)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "INVALID_TOOL_CALL")
    assert result["answer"] is None and result["citations"] == []
    assert len(calls) == 3
    assert len(searches) == 2
