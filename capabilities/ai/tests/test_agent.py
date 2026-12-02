# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from test_knowledge_access import seed_app
from test_model_gateway import bind, flags, register
from test_retrieval import active_chunk, chunked_document

from dxos_ai.agent import conversations, graph
from dxos_ai.agent.context import budget_for, fits
from dxos_ai.config import settings
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway, ProviderResult
from dxos_ai.models.gateway import invoke as invoke_provider
from dxos_ai.models.registry import ModelPurpose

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
    monkeypatch.setattr(gateway, "invoke", unavailable)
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


def final(mode, answer="", ids=()):
    return ChatResult(json.dumps({
        "mode": mode, "answer": answer, "citation_ids": list(ids),
    }), [], None, None)


def tool(query="maintenance", *, call_id="tool-1", call_type="function", **scope):
    return ChatResult(None, [{
        "id": call_id, "type": call_type, "function": {
            "name": "search_knowledge", "arguments": json.dumps({"query": query, **scope}),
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
        return final("GENERAL", "Paris is the capital of France.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(conversations, "load_memory", load_memory)
    actor = actors["user"]
    conversation = create(client, actor)
    key = uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result["mode"] == "GENERAL" and result["citations"] == []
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
        assert doc["chunk_id"] in messages[-1]["content"]
        if sum(message["role"] == "tool" for message in messages) == 1:
            return tool("safety valve", scope="personal")
        return final("GROUNDED", "Inspect the valve.", [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation)
    assert result["mode"] == "GROUNDED"
    assert len(embed_contexts) == 2 and not embed_contexts[0]
    assert str(embed_contexts[1][0].document_id) == doc["document_id"]
    [cite] = result["citations"]
    assert cite["id"] == doc["chunk_id"]
    page = client.get(cite["url"], headers=client.actor_headers(actor))
    assert page.status_code == 200 and "safety valve" in page.json()["snippet"]


def test_general_after_personal_hit_returns_answer(client, actors, admin_db, monkeypatch):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    keys = []

    def generate(self, messages, context, **kwargs):
        keys.append(context.operation_key.rsplit(":", 2)[-2:])
        if messages[-1]["role"] != "tool":
            return tool("maintenance", scope="personal")
        assert "maintenance procedure" in messages[-1]["content"]
        return final("GENERAL", "Docker chạy ứng dụng trong container.")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation, query="/personal Docker là gì?")
    assert (result["status"], result["mode"], result["reason"]) == ("ANSWERED", "GENERAL", None)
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
    answers = iter([tool(), final("GROUNDED", "Private policy answer", ids)])

    def generate(self, messages, context, **kwargs):
        if messages[-1]["content"] == "new question":
            assert "Private policy answer" not in json.dumps(messages)
            assert not context.sources
            return final("GENERAL", "Safe answer")
        return next(answers)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation = create(client, actor)
    result = ask(client, actor, conversation)
    assert (result["status"], result["mode"]) == ("ANSWERED", "GROUNDED")
    assert [cite["id"] for cite in result["citations"]] == ids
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
    assert ask(client, actor, conversation, query="new question")["answer"] == "Safe answer"


@pytest.mark.parametrize(("response", "reason"), [
    (final("GROUNDED", "Fabricated citation", [str(uuid4())]), "INVALID_MODEL_OUTPUT"),
    (final("GROUNDED", "No evidence for this claim"), "INVALID_MODEL_OUTPUT"),
    (final("INSUFFICIENT", "This answer must be empty"), "INVALID_MODEL_OUTPUT"),
    (final("GENERAL", "A citation isn't permitted", [str(uuid4())]), "INVALID_MODEL_OUTPUT"),
    (final("UNKNOWN", "Unsupported mode"), "INVALID_MODEL_OUTPUT"),
    (ChatResult('{"answer":"Missing mode"}', [], None, None), "INVALID_MODEL_OUTPUT"),
    (ChatResult('"not an object"', [], None, None), "INVALID_MODEL_OUTPUT"),
    (ChatResult("not JSON", [], None, None), "INVALID_MODEL_OUTPUT"),
    (tool(" "), "INVALID_TOOL_CALL"),
    (tool(call_id=""), "INVALID_TOOL_CALL"),
    pytest.param(tool(call_type="bogus"), "INVALID_TOOL_CALL", id="unsupported-tool-type"),
    pytest.param(tool(" " * 500 + "valve"), "INVALID_TOOL_CALL", id="oversized-tool-query"),
    pytest.param(tool(application_id=None), "INVALID_TOOL_CALL", id="null-application-id"),
])
def test_invalid_output_after_empty_search_cannot_recover(
    client, actors, monkeypatch, response, reason,
):
    calls, searches = [], []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key.rsplit(":", 2)[-2:])
        return tool() if messages[-1]["role"] == "user" else response

    def search(actor, query, scope, **kwargs):
        searches.append(query)
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(graph, "search_knowledge", search)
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
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: final("GENERAL", "Old answer"))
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
        return final("GENERAL", "Ask an administrator for the internal procedure.")

    monkeypatch.setattr(conversations, "load_memory", load_memory)
    monkeypatch.setattr(conversations, "compact", compact)
    monkeypatch.setattr(graph, "search_knowledge", search)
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
    past = iter([tool(), final("GROUNDED", "Old private answer", [doc["chunk_id"]])])
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: next(past))
    actor = actors["user"]
    conversation = create(client, actor)
    assert ask(client, actor, conversation, query="Old private question")["status"] == "ANSWERED"
    calls = []

    def generate(self, messages, context, *, tools=None):
        calls.append((messages, context, tools))
        if context.operation_key.endswith(":recovery"):
            return final("GENERAL", "I can explain common maintenance practices.")
        assert tools and str(context.sources[0].document_id) == doc["document_id"]
        assert "Old private answer" in json.dumps(messages)
        if after_search and messages[-1]["role"] != "tool":
            return tool("maintenance secret")
        if after_search:
            assert "maintenance secret passage" in messages[-1]["content"]
            assert doc["chunk_id"] in messages[-1]["content"]
        raise ModelError("MODEL_PROCESSING_DENIED")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    key = uuid4()
    query = "How does this apply to me?"
    result = ask(client, actor, conversation, query=query, key=key)
    assert (result["status"], result["mode"], result["citations"]) == ("ANSWERED", "GENERAL", [])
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
        tool(), final("GROUNDED", "Document answer", [doc["chunk_id"]]),
        final("GENERAL", "Ask the maintenance team for its procedure."),
    ])
    payloads = []

    def invoke(model, payload, before_send):
        if model.purpose != ModelPurpose.LLM:
            raise ModelError("MODEL_UNAVAILABLE")
        before_send()
        assert model.revision == llm
        payloads.append(payload)
        return ProviderResult(next(responses))

    monkeypatch.setattr(gateway, "invoke", invoke)
    actor = actors["user"]
    conversation = create(client, actor)
    assert ask(client, actor, conversation, query="Document question")["mode"] == "GROUNDED"

    flags(admin_db, application=True)
    key = uuid4()
    query = "What about last month's procedure?"
    result = ask(client, actor, conversation, query=query, key=key)
    assert result["mode"] == "GENERAL" and result["citations"] == []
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


@pytest.mark.parametrize("mode", ["GENERAL", "INSUFFICIENT"])
def test_valid_empty_search_recovers_with_query_only(client, actors, monkeypatch, llm, mode):
    calls = []
    answers = iter([
        tool("missing internal procedure"),
        final(mode, "I found nothing." if mode == "GENERAL" else ""),
        final("GENERAL", "Could you specify which procedure you mean?"),
    ])

    def generate(self, messages, context, *, tools=None):
        calls.append((messages, context, tools))
        return next(answers)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result["status"] == "ANSWERED" and result["citations"] == []
    assert result["answer"] == "Could you specify which procedure you mean?"
    assert len(calls) == 3 and calls[1][0][-1]["content"] == "[]"
    assert_clean_call(calls[-1], "question", llm, f"turn:{conversation}:{key}:recovery")


@pytest.mark.parametrize(("response", "status", "reason"), [
    (tool(), "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    (final("GROUNDED", "Unverified", ["made-up-citation"]), "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    (ChatResult("not JSON", [], None, None), "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    (final("GENERAL", "  "), "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    (final("GENERAL", "Unverified", ["made-up-citation"]), "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    (ModelError("MODEL_PROCESSING_DENIED"), "UNAVAILABLE", "MODEL_PROCESSING_DENIED"),
    (ModelError("MODEL_UNAVAILABLE"), "UNAVAILABLE", "MODEL_UNAVAILABLE"),
])
def test_recovery_rejects_invalid_outputs_and_does_not_retry(
    client, actors, monkeypatch, response, status, reason,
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
        status, reason, None, [],
    )
    assert ask(client, actor, conversation, key=key) == result
    prefix = f"turn:{conversation}:{key}"
    assert calls == [f"{prefix}:generate:0", f"{prefix}:recovery"]


@pytest.mark.parametrize("stage", ["generate", "embed", "rerank"])
@pytest.mark.parametrize("reason", ["MODEL_PROCESSING_DENIED", "MODEL_CALL_UNCERTAIN"])
def test_model_errors_stop_normal_path(
    client, actors, admin_db, monkeypatch, request, stage, reason,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    if stage == "rerank":
        # Retrieval only sends a rerank request to a bound reranker.
        auth = client.actor_headers(actors["admin"])
        with admin_db.connect() as db:
            previous = db.scalar(text(
                "SELECT revision FROM cap_ai.model_slots WHERE purpose='RERANKER'"
            ))
        bind(client, auth, ModelPurpose.RERANKER,
             register(client, auth, ModelPurpose.RERANKER)[1])

        def restore():
            with admin_db.begin() as db:
                db.execute(text(
                    "UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='RERANKER'"
                ), {"rev": previous})

        request.addfinalizer(restore)
    calls = []

    def generate(self, messages, context, *, tools=None):
        if context.operation_key.endswith(":recovery"):
            calls.append("recovery")
            return final("GENERAL", "I can offer general guidance.")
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
        if assistant and len(generations) == 1:
            return ProviderResult(tool())
        return ProviderResult(final("GENERAL", "Ask your maintenance team."))

    monkeypatch.setattr(gateway.httpx, "Client", OfflineClient)
    monkeypatch.setattr(gateway, "resolve_destination", lambda model: "93.184.216.34")
    monkeypatch.setattr(gateway, "validate_payload", validate_payload)
    monkeypatch.setattr(gateway, "invoke", invoke)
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
            return final("GENERAL", "I can offer general guidance.")
        if change == "policy":
            flags(admin_db)
        else:
            register(client, client.actor_headers(actors["admin"]), ModelPurpose.LLM)
        return tool()

    def search(*args, **kwargs):
        searches.append(True)
        return []

    monkeypatch.setattr(graph, "search_knowledge", search)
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
        return ProviderResult(final("GENERAL", "I can help."))

    monkeypatch.setattr(gateway, "invoke", invoke)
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

    monkeypatch.setattr(gateway, "invoke", invoke)
    monkeypatch.setattr(ModelGateway, "generate", lower_after_generation)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    actor = actors["user"]
    conversation, key = create(client, actor), uuid4()
    query = "Đổi? " * 600
    result = ask(client, actor, conversation, query, key)
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_INPUT_TOO_LARGE")
    assert ask(client, actor, conversation, query, key) == result
    assert len(sent) == 1 and sent[0]["messages"][-1]["content"] == query


def test_search_checks_lease_again_before_reranking(client, actors, admin_db, monkeypatch):
    monkeypatch.setenv("AI_MODEL_TIMEOUT_SECONDS", "18")
    settings.cache_clear()
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    conversation = create(client, library.owner)
    attempts = []

    def generate(self, messages, context, **kwargs):
        attempts.append("generate")
        return tool()

    def embed(self, texts, context):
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
    assert attempts == ["generate"]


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

    def embed(self, texts, context):
        attempts.append("embed")
        raise ModelError("MODEL_UNAVAILABLE")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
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
    calls = iter([tool(), final("GROUNDED", "Inspect the equipment.", [doc["chunk_id"]])])
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: next(calls))
    result = ask(client, library.owner, create(client, library.owner))
    assert result["mode"] == "GROUNDED"


@pytest.mark.parametrize("cite_earlier", [True, False])
def test_evidence_shrinks_by_complete_hits_but_keeps_earlier_provenance(
    client, actors, admin_db, monkeypatch, set_context_limit, cite_earlier,
):
    set_context_limit(4608)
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
        assert fits(payload["messages"], payload.get("tools"), budget_for(model, 4608))
        if len(payloads) == 1:
            return ProviderResult(tool("alpha", call_id="earlier"))
        if len(payloads) == 2:
            return ProviderResult(tool("beta", call_id="current"))
        cited = earlier if cite_earlier else current
        return ProviderResult(final(
            "GROUNDED", "Based on the supplied evidence.", [cited["chunk_id"]],
        ))

    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(gateway, "invoke", invoke)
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
    assert (result["status"], result["mode"]) == ("ANSWERED", "GROUNDED")
    assert result["answer"] == "Based on the supplied evidence."
    expected = [] if cite_earlier else [current["chunk_id"]]
    assert [cite["id"] for cite in result["citations"]] == expected
    with admin_db.connect() as db:
        sources = db.scalar(text("""
            SELECT sources FROM cap_ai.messages WHERE conversation_id=:id AND role='assistant'
        """), {"id": conversation})
    assert {source["document_id"] for source in sources} == {
        earlier["document_id"], current["document_id"],
    }


def test_search_with_only_oversized_hits_does_not_recover(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(4096)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    active_chunk(client, admin_db, library.app, library.owner, "maintenance " * 400)
    payloads, retrieved = [], []
    original_search = graph.search_knowledge

    def search(*args, **kwargs):
        rows = original_search(*args, **kwargs)
        retrieved.extend(rows)
        return rows

    def invoke(model, payload, before_send):
        before_send()
        payloads.append(payload)
        assert len(payloads) == 1
        return ProviderResult(tool())

    monkeypatch.setattr(graph, "search_knowledge", search)
    monkeypatch.setattr(gateway, "invoke", invoke)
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
    prompts = []

    def generate(self, messages, context, **kwargs):
        prompts.append(messages[0]["content"])
        if messages[-1]["role"] != "tool":
            return tool()
        return final("GROUNDED", answer, [doc["chunk_id"]])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert result["answer"] == answer
    assert [row["id"] for row in result["citations"]] == [doc["chunk_id"]]
    for prompt in prompts:
        assert "Markdown" in prompt and "raw HTML" in prompt
        assert "only JSON" in prompt and "citation_ids" in prompt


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
        return final("GROUNDED", "Inspect the valve; stop on excess pressure.", [anchor_id])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    result = ask(client, library.owner, create(client, library.owner), query="maintenance")
    assert result["status"] == "ANSWERED", result
    assert [row["id"] for row in result["citations"]] == [anchor_id]
    [hits] = observations
    assert {hit["citation_id"] for hit in hits} == {
        anchor_id, str(doc["chunk_ids"][1]),
    }
    assert neighbor in {hit["text"] for hit in hits}


def test_oversized_expanded_evidence_is_skipped_without_truncation(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(4608)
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
        return final("GROUNDED", "Inspect the valve.", [anchor_id])

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", embed)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    result = ask(client, library.owner, create(client, library.owner), query="maintenance")
    assert result["status"] == "ANSWERED", result
    [observation] = observations
    assert anchor_id in observation
    # The oversized neighbor is dropped whole: no partial "Exception:" prefix is sent.
    assert "Exception:" not in observation

@pytest.mark.parametrize("case", [
    "valid", "missing", "empty", "unknown", "duplicates", "mixed", "wrong-type", "long-answer",
])
def test_grounded_answer_accepts_optional_citations(
    client, actors, admin_db, monkeypatch, case,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance safety valve")
    cid = doc["chunk_id"]
    unknown = str(uuid4())
    answer = "Inspect the valve." if case != "long-answer" else "Inspection procedure. " * 450
    expected = [cid] if case in ("valid", "duplicates", "mixed", "long-answer") else []
    response = {"mode": "GROUNDED", "answer": answer}
    if case != "missing":
        response["citation_ids"] = {
            "valid": [cid], "empty": [], "unknown": [unknown], "duplicates": [cid, cid],
            "mixed": [unknown, cid, None, 123, cid], "wrong-type": {"id": cid},
            "long-answer": [cid],
        }[case]
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if messages[-1]["role"] != "tool":
            return tool()
        hits = json.loads(messages[-1]["content"])
        assert cid in {hit["citation_id"] for hit in hits}
        assert str(context.sources[0].document_id) == doc["document_id"]
        return ChatResult(json.dumps(response), [], None, None)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    conversation = create(client, library.owner)
    key = uuid4()
    result = ask(client, library.owner, conversation, key=key)
    assert (result["status"], result["mode"], result["answer"]) == (
        "ANSWERED", "GROUNDED", answer,
    )
    assert [cite["id"] for cite in result["citations"]] == expected
    assert ask(client, library.owner, conversation, key=key) == result
    assert len(calls) == 2
    with admin_db.connect() as db:
        saved = db.execute(text("""
            SELECT content,sources FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
        """), {"id": conversation, "seq": result["message_seq"]}).one()
    assert saved.content == answer
    assert {source["document_id"] for source in saved.sources} == {doc["document_id"]}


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
        return final("GENERAL", answer)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert (result["status"], result["mode"], result["answer"]) == ("ANSWERED", "GENERAL", answer)
    assert result["citations"] == [] and len(calls) == 1


def test_grounded_answer_keeps_more_than_eight_citations(
    client, actors, admin_db, monkeypatch, set_context_limit,
):
    set_context_limit(16384)
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    chunks = [(i, f"Maintenance step {i}.", ("Safety",), f"#/texts/{i + 1}") for i in range(9)]
    doc = chunked_document(client, admin_db, library.app, library.owner, chunks)
    rows = [
        graph.Evidence(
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

    def search(actor, query, scope, **kwargs):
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
            hit["citation_id"] for message in messages if message["role"] == "tool"
            for hit in json.loads(message["content"])
        }
        assert supplied == set(ids)
        return final("GROUNDED", "Nine maintenance steps.", ids)

    monkeypatch.setattr(graph, "search_knowledge", search)
    monkeypatch.setattr(ModelGateway, "generate", generate)
    result = ask(client, library.owner, create(client, library.owner))
    assert (result["status"], result["mode"]) == ("ANSWERED", "GROUNDED")
    assert [cite["id"] for cite in result["citations"]] == ids
    assert searches == ["maintenance", "additional steps"] and len(calls) == 3


@pytest.mark.parametrize(("mode", "content", "status", "reason"), [
    ("INSUFFICIENT", "Which maintenance procedure do you mean?", "ANSWERED", None),
    ("INSUFFICIENT", "", "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    ("GROUNDED", "", "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
    ("GROUNDED", "   ", "UNAVAILABLE", "INVALID_MODEL_OUTPUT"),
])
def test_nonempty_search_still_requires_valid_answer(
    client, actors, admin_db, monkeypatch, mode, content, status, reason,
):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    doc = active_chunk(client, admin_db, library.app, library.owner, "maintenance procedure")
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if messages[-1]["role"] != "tool":
            return tool()
        assert doc["chunk_id"] in messages[-1]["content"]
        return final(mode, content)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(ModelGateway, "embed", unavailable)
    monkeypatch.setattr(ModelGateway, "rerank", unavailable)
    conversation = create(client, library.owner)
    result = ask(client, library.owner, conversation)
    assert (result["status"], result["reason"]) == (status, reason)
    assert result["citations"] == []
    if status == "ANSWERED":
        assert result["mode"] == "GENERAL"
        assert result["answer"] == content
        with admin_db.connect() as db:
            sources = db.scalar(text("""
                SELECT sources FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
            """), {"id": conversation, "seq": result["message_seq"]})
        assert [source["document_id"] for source in sources] == [doc["document_id"]]
    else:
        assert result["answer"] is None
    assert len(calls) == 2


@pytest.mark.parametrize("failure", ["multiple", "search-limit"])
def test_invalid_tool_call_count_is_unavailable(client, actors, monkeypatch, failure):
    calls, searches = [], []

    def generate(self, messages, context, *, tools=None):
        calls.append(context.operation_key)
        call = tool(call_id=f"tool-{len(calls)}")
        if failure == "multiple":
            return ChatResult(
                None, [*call.tool_calls, *tool(call_id="extra").tool_calls], None, None,
            )
        return call

    def search(actor, query, scope, **kwargs):
        searches.append(query)
        return []

    monkeypatch.setattr(ModelGateway, "generate", generate)
    monkeypatch.setattr(graph, "search_knowledge", search)
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "INVALID_TOOL_CALL")
    assert result["answer"] is None and result["citations"] == []
    assert len(calls) == (1 if failure == "multiple" else 3)
    assert len(searches) == (0 if failure == "multiple" else 2)
