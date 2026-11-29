# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from test_agent import CONVERSATIONS, create
from test_agent import llm as llm
from test_knowledge_access import seed_app
from test_model_gateway import bind, flags, register
from test_retrieval import active_chunk

from dxos_ai.agent.compaction import SummaryUpdate, compact
from dxos_ai.agent.context import load_capabilities
from dxos_ai.agent.conversations import save_summary
from dxos_ai.agent.memory import build_context, load_memory, pack_sources
from dxos_ai.database import engine
from dxos_ai.models import gateway
from dxos_ai.models.gateway import ChatResult, ModelError, ProviderResult
from dxos_ai.models.registry import ModelPurpose, SlotInput, select_model
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import SourceRef


def question(number):
    return f"Question {number}: " + "Đổi cấu hình? " * 53


def answer(number):
    return f"Answer {number}: " + "Giữ cấu hình hiện tại. " * 47


def add_history(db, conversation, count):
    for number in range(1, count + 1):
        db.execute(text("""
            INSERT INTO cap_ai.messages(conversation_id, seq, role, status,
                content, client_turn_id, response)
            VALUES (:id,:u,'user','RECEIVED',:question,:key,NULL),
                (:id,:a,'assistant','ANSWERED',:answer,NULL,'{"mode":"GENERAL"}')
        """), {
            "id": conversation, "u": number * 2 - 1, "a": number * 2, "key": uuid4(),
            "question": question(number), "answer": answer(number),
        })
    active = count * 2 + 1
    db.execute(text("""
        INSERT INTO cap_ai.messages(
            conversation_id,seq,role,status,content,client_turn_id,lease_until
        )
        VALUES (:id,:seq,'user','RUNNING','CURRENT-QUERY',:key,clock_timestamp()+interval '3 min')
    """), {"id": conversation, "seq": active, "key": uuid4()})
    return active


def set_pair_sources(db, conversation, seq, sources, *, mode="GENERAL"):
    db.execute(text("""
        UPDATE cap_ai.messages SET sources=CAST(:sources AS jsonb),
            response=jsonb_build_object('mode', CAST(:mode AS text))
        WHERE conversation_id=:id AND seq=:seq
    """), {"id": conversation, "seq": seq, "sources": sources, "mode": mode})


def set_summary(db, conversation, summary="Initial durable summary", sources="[]", cursor=2):
    db.execute(text("""
        UPDATE cap_ai.conversations SET summary=:summary,summary_sources=CAST(:sources AS jsonb),
            summarized_through_seq=:cursor WHERE id=:id
    """), {"id": conversation, "summary": summary, "sources": sources, "cursor": cursor})


@pytest.fixture
def history(client, admin_db, actors):
    owner = actors["user"]
    conversation = UUID(create(client, owner))
    with admin_db.begin() as db:
        active = add_history(db, conversation, 4)
    return Actor(owner.user_id, None, owner.expires_at), conversation, active


@pytest.fixture
def sources(client, admin_db, actors):
    library = seed_app(admin_db, actors["user"], actors["other"], with_package=False)
    refs = []
    with admin_db.connect() as db:
        revision = db.scalar(text(
            "SELECT revision FROM cap_ai.model_slots WHERE purpose='EMBEDDING'"
        ))
    for label in ("Original evidence", "Later evidence", "Newest evidence"):
        doc = active_chunk(client, admin_db, library.app, library.owner, label)
        refs.append(SourceRef(UUID(doc["document_id"]), UUID(doc["version_id"])))
    yield tuple(refs), library.owner.role
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='EMBEDDING'"), {
            "rev": revision,
        })


def test_load_history_across_pages_uses_full_completed_pairs(client, admin_db, actors):
    owner = actors["user"]
    conversation = UUID(create(client, owner))
    with admin_db.begin() as db:
        active = add_history(db, conversation, 71)
        set_summary(db, conversation, cursor=4)
    with Session(engine()) as session:
        snapshot = load_memory(session, owner, conversation, active)
        assert snapshot.summary == "Initial durable summary"
        assert snapshot.summarized_through_seq == 4
        assert [pair.assistant_seq for pair in snapshot.pairs] == list(range(6, 144, 2))
        assert snapshot.pairs[0].question == question(3)
        assert snapshot.pairs[-1].answer == answer(71)
        assert not load_memory(session, actors["other"], conversation, active).pairs
        oldest = load_memory(session, owner, conversation, active, limit=3)
        assert [pair.assistant_seq for pair in oldest.pairs] == [6, 8, 10]
        assert oldest.newer_pairs_omitted
        newest = load_memory(session, owner, conversation, active, newest=True, max_chars=4000)
        assert [pair.assistant_seq for pair in newest.pairs] == [140, 142]
        assert newest.older_pairs_omitted


def test_snapshot_drops_ineligible_pairs_and_whole_revoked_summary(admin_db, history, sources):
    actor, conversation, active = history
    (old, current, revoked), _ = sources
    with admin_db.begin() as db:
        set_summary(db, conversation, sources=pack_sources((old, revoked)))
        set_pair_sources(db, conversation, 4, pack_sources((current,)))
        set_pair_sources(db, conversation, 6, '{"bad":"provenance"}')
        set_pair_sources(db, conversation, 8, '[]', mode="GROUNDED")
        db.execute(text("UPDATE cap_ai.documents SET active_version=NULL WHERE id=:id"), {
            "id": revoked.document_id,
        })
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        assert (snapshot.summary, snapshot.summary_sources, snapshot.summarized_through_seq) == (
            "", (), 2,
        )
        assert [pair.assistant_seq for pair in snapshot.pairs] == [4]
    with admin_db.begin() as db:
        set_pair_sources(db, conversation, 6, pack_sources((revoked,)))
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        assert [pair.assistant_seq for pair in snapshot.pairs] == [4]
    with admin_db.begin() as db:
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL WHERE purpose='EMBEDDING'"))
    with Session(engine()) as session:
        assert not load_memory(session, actor, conversation, active).pairs


def provider_result(summary, calls=None, output_tokens=None):
    result = ChatResult(summary, calls or [], None, output_tokens)
    return ProviderResult(result, None, output_tokens)


def test_rolling_summary_reloads_source_union_without_editing_transcript(
    admin_db, client, actors, history, sources, monkeypatch,
):
    actor, conversation, active = history
    (old, next_source, newest), _ = sources
    with admin_db.begin() as db:
        set_summary(db, conversation, sources=pack_sources((old,)))
        set_pair_sources(db, conversation, 4, pack_sources((next_source, old)), mode="GROUNDED")
        set_pair_sources(db, conversation, 6, pack_sources((newest,)))

    path = f"{CONVERSATIONS}/{conversation}"
    headers = client.actor_headers(actors["user"])
    transcript = client.get(path, headers=headers).json()
    payloads = []

    def invoke(model, payload, before_send):
        assert model.revision == capabilities.budget.model_revision
        assert "tools" not in payload
        before_send()
        payloads.append(json.dumps(payload, ensure_ascii=False))
        return provider_result(f"Durable summary {len(payloads)}")

    monkeypatch.setattr(gateway, "invoke", invoke)
    keys = [f"turn:{uuid4()}" for _ in range(2)]
    for key, through, expected, refs in (
        (keys[0], 4, 2, (old, next_source)), (keys[1], 6, 4, (old, next_source, newest)),
    ):
        with Session(engine()) as reading:
            snapshot = load_memory(reading, actor, conversation, active)
            capabilities = load_capabilities(reading, actor)
        update = compact(actor, key, snapshot, snapshot.pairs[:1], capabilities)
        assert update is not None
        assert (update.expected_seq, update.through_seq, update.sources) == (
            expected, through, refs,
        )
        with Session(engine()) as writing, writing.begin():
            assert save_summary(writing, actor, conversation, active, update)

    assert "Initial durable summary" in payloads[0] and question(2) in payloads[0]
    assert "Durable summary 1" in payloads[1] and question(3) in payloads[1]
    assert question(2) not in payloads[1] and question(4) not in "".join(payloads)
    assert "CURRENT-QUERY" not in "".join(payloads)
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        assert (snapshot.summary, snapshot.summary_sources, snapshot.summarized_through_seq) == (
            "Durable summary 2", (old, next_source, newest), 6,
        )
        assert [pair.assistant_seq for pair in snapshot.pairs] == [8]
    # The task's legacy write path must not overwrite a rolling summary.
    with Session(engine()) as session, session.begin():
        build_context(session, actor, conversation, active)
    with Session(engine()) as session:
        assert load_memory(session, actor, conversation, active) == snapshot
    assert client.get(path, headers=headers).json() == transcript
    with admin_db.connect() as db:
        for key in keys:
            assert db.scalar(text("""
                SELECT state FROM cap_ai.model_operations WHERE operation_key=:k
            """), {
                "k": sha256(f"LLM:{key}:compact".encode()).hexdigest(),
            }) == "SUCCEEDED"


@pytest.mark.parametrize("change", [
    "lease", "delete", "cursor", "owner", "actor", "read", "embedding", "incomplete",
])
def test_save_checks_current_state_after_snapshot(admin_db, actors, history, sources, change):
    actor, conversation, active = history
    (first, _, _), reader = sources
    with admin_db.begin() as db:
        set_summary(db, conversation)
        set_pair_sources(db, conversation, 4, pack_sources((first,)))
    with Session(engine()) as reading:
        snapshot = load_memory(reading, actor, conversation, active)
        assert snapshot.pairs[0].sources == (first,)
    update = SummaryUpdate("New summary", (first,), 2, 4)

    changes = {
        "lease": """UPDATE cap_ai.messages SET lease_until=clock_timestamp()
                    WHERE conversation_id=:id AND seq=:active""",
        "delete": "UPDATE cap_ai.conversations SET deleted_at=clock_timestamp() WHERE id=:id",
        "cursor": "UPDATE cap_ai.conversations SET summarized_through_seq=4 WHERE id=:id",
        "owner": "UPDATE cap_ai.conversations SET owner_id=:other WHERE id=:id",
        "actor": "UPDATE core.users SET status='DISABLED' WHERE id=:actor",
        "read": "DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:reader",
        "embedding": "UPDATE cap_ai.model_slots SET revision=NULL WHERE purpose='EMBEDDING'",
        "incomplete": """UPDATE cap_ai.messages SET status='UNAVAILABLE'
                         WHERE conversation_id=:id AND seq=4""",
    }
    with Session(engine()) as writing:
        with Session(admin_db) as racing, racing.begin():
            racing.execute(text(changes[change]), {
                "id": conversation, "other": actors["other"].user_id, "actor": actor.user_id,
                "reader": reader, "active": active,
            })
        with writing.begin():
            assert not save_summary(writing, actor, conversation, active, update)
    with admin_db.connect() as db:
        saved = db.execute(text("""
            SELECT summary,summarized_through_seq FROM cap_ai.conversations WHERE id=:id
        """), {"id": conversation}).one()
        assert saved == ("Initial durable summary", 4 if change == "cursor" else 2)


def change_reader_role(admin_db, admin, actor, reader, *, grant):
    function = "grant_role" if grant else "revoke_role"
    with Session(admin_db) as session, session.begin():
        session.execute(text("SET LOCAL lock_timeout = '150ms'"))
        session.execute(text("SET LOCAL SESSION AUTHORIZATION dxos_authz"))
        assert session.scalar(text(f"SELECT core.{function}(:admin,:role,:actor,:reader)"), {
            "admin": admin.user_id, "role": admin.role, "actor": actor.user_id, "reader": reader,
        })


@pytest.mark.parametrize("change", ["role", "embedding"])
def test_checkpoint_serializes_concurrent_source_revocation(
    admin_db, actors, history, sources, change,
):
    actor, conversation, active = history
    (source, _, _), reader = sources
    with admin_db.begin() as db:
        set_pair_sources(db, conversation, 2, pack_sources((source,)))
    admin = actors["admin"]

    def revoke():
        if change == "role":
            change_reader_role(admin_db, admin, actor, reader, grant=False)
        else:
            with Session(engine()) as session:
                session.execute(text("SET LOCAL lock_timeout = '150ms'"))
                assert select_model(
                    ModelPurpose.EMBEDDING, SlotInput(revision=None), admin, session,
                ).status_code == 204

    with Session(engine()) as checkpoint, checkpoint.begin():
        assert save_summary(checkpoint, actor, conversation, active, SummaryUpdate(
            "Compact checkpoint", (source,), 0, 2,
        ))
        with pytest.raises(OperationalError, match="lock timeout"):
            revoke()
    revoke()

    with Session(engine()) as checkpoint, checkpoint.begin():
        assert not save_summary(checkpoint, actor, conversation, active, SummaryUpdate(
            "Stale checkpoint", (source,), 2, 4,
        ))
        snapshot = load_memory(checkpoint, actor, conversation, active)
        assert snapshot.summary == ""
        assert snapshot.summarized_through_seq == 2


def test_checkpoint_ignores_role_granted_after_reader_lock(admin_db, actors, history, sources):
    actor, conversation, active = history
    (source, _, _), reader = sources
    with admin_db.begin() as db:
        set_pair_sources(db, conversation, 2, pack_sources((source,)))
    change_reader_role(admin_db, actors["admin"], actor, reader, grant=False)
    update = SummaryUpdate("Compact checkpoint", (source,), 0, 2)
    grants = []

    def grant_after_lock(_connection, _cursor, statement, *_):
        if "cap_ai.lock_summary_reader_roles(" in statement:
            change_reader_role(admin_db, actors["admin"], actor, reader, grant=True)
            grants.append(reader)

    with Session(engine()) as checkpoint, checkpoint.begin():
        event.listen(checkpoint.connection(), "after_cursor_execute", grant_after_lock)
        assert not save_summary(checkpoint, actor, conversation, active, update)
    assert grants == [reader]

    with Session(engine()) as checkpoint, checkpoint.begin():
        assert save_summary(checkpoint, actor, conversation, active, update)


@pytest.mark.parametrize(("result", "short_history"), [
    pytest.param(provider_result("   "), False, id="empty"),
    pytest.param(provider_result("Too long " * 2000), False, id="long"),
    pytest.param(provider_result("Concise", [{"id": "generated-call"}]), False, id="tool"),
    pytest.param(
        provider_result("Longer than the old memory. " * 20), True, id="nonreducing",
    ),
    pytest.param(provider_result("Concise", output_tokens=10000), False, id="reported-over-cap"),
    pytest.param(
        provider_result("Underreported " * 100, output_tokens=3), False, id="underreported",
    ),
])
def test_compact_rejects_invalid_or_nonreducing_output(
    admin_db, history, monkeypatch, result, short_history,
):
    actor, conversation, active = history
    with admin_db.begin() as db:
        set_summary(db, conversation)
        if short_history:
            db.execute(text("""
                UPDATE cap_ai.messages SET content='Short'
                WHERE conversation_id=:id AND seq IN (3,4)
            """), {"id": conversation})
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        capabilities = load_capabilities(session, actor)

    def invoke(model, payload, before_send):
        before_send()
        return result

    monkeypatch.setattr(gateway, "invoke", invoke)
    assert compact(actor, str(uuid4()), snapshot, snapshot.pairs[:1], capabilities) is None
    with Session(engine()) as session:
        assert load_memory(session, actor, conversation, active) == snapshot


@pytest.mark.parametrize("reason", [
    "MODEL_PROCESSING_DENIED", "MODEL_CALL_UNCERTAIN", "MODEL_UNAVAILABLE",
])
def test_compaction_error_leaves_checkpoint_unchanged(
    admin_db, client, actors, history, sources, monkeypatch, reason,
):
    actor, conversation, active = history
    (source, _, _), _ = sources
    with admin_db.begin() as db:
        set_summary(db, conversation)
        set_pair_sources(db, conversation, 4, pack_sources((source,)))
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        capabilities = load_capabilities(session, actor)

    calls = []

    def invoke(model, payload, before_send):
        calls.append(payload)
        before_send()
        raise TimeoutError

    monkeypatch.setattr(gateway, "invoke", invoke)
    if reason == "MODEL_PROCESSING_DENIED":
        flags(admin_db, application=True)
    if reason == "MODEL_UNAVAILABLE":
        auth = client.actor_headers(actors["admin"])
        _, revision = register(client, auth, ModelPurpose.LLM)
        bind(client, auth, ModelPurpose.LLM, revision)
    with pytest.raises(ModelError, match=reason):
        compact(actor, str(uuid4()), snapshot, snapshot.pairs[:1], capabilities)
    assert len(calls) == (1 if reason == "MODEL_CALL_UNCERTAIN" else 0)
    with Session(engine()) as session:
        assert load_memory(session, actor, conversation, active) == snapshot


def test_compaction_skips_newest_window_and_prompt_that_exceeds_budget(history, monkeypatch):
    actor, conversation, active = history
    with Session(engine()) as session:
        snapshot = load_memory(session, actor, conversation, active)
        newest = load_memory(session, actor, conversation, active, limit=2, newest=True)
        capabilities = load_capabilities(session, actor)

    def invoke(*args):
        pytest.fail("a rejected compaction entered provider transport")

    monkeypatch.setattr(gateway, "invoke", invoke)
    assert compact(actor, str(uuid4()), newest, newest.pairs[:1], capabilities) is None
    assert compact(actor, str(uuid4()), snapshot, snapshot.pairs[1:2], capabilities) is None
    small = replace(capabilities, budget=replace(capabilities.budget, input_chars=600))
    assert compact(actor, str(uuid4()), snapshot, snapshot.pairs[:1], small) is None
