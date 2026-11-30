# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from test_agent import CONVERSATIONS, ask, create, final
from test_agent import llm as llm

from dxos_ai.database import engine
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security import identity


def test_owner_transcript_includes_title(client, actors, monkeypatch):
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: final("GENERAL", "Answer"))
    actor = actors["user"]
    conversation = create(client, actor)
    ask(client, actor, conversation)
    url = f"{CONVERSATIONS}/{conversation}"
    headers = client.actor_headers(actor)
    for after, sequences in [(0, [1, 2]), (1, [2]), (2, [])]:
        result = client.get(url, params={"after_seq": after}, headers=headers).json()
        assert result["title"] == "Private questions"
        assert [message["seq"] for message in result["messages"]] == sequences
        assert result["next_after_seq"] is None
    assert client.get(url, headers=client.actor_headers(actors["other"])).status_code == 404
    assert client.delete(url, headers=headers).status_code == 204
    assert client.get(url, headers=headers).status_code == 404


def test_title_column_grant(client, actors):
    conversation = create(client, actors["user"])
    with engine().begin() as db:
        assert db.scalar(text("SELECT current_user")) == "dxos_ai_api"
        assert db.scalar(text("""
            UPDATE cap_ai.conversations SET title='Updated' WHERE id=:id RETURNING title
        """), {"id": conversation}) == "Updated"
    with pytest.raises(ProgrammingError), engine().begin() as db:
        db.execute(text("UPDATE cap_ai.conversations SET owner_id=owner_id WHERE id=:id"), {
            "id": conversation,
        })


DEFAULT = "Cuộc trò chuyện riêng"


@pytest.mark.parametrize(("raw", "expected"), [
    ("  Quy trình bảo trì  ", "Quy trình bảo trì"),
    ("Maintenance schedule", "Maintenance schedule"),
    ("ế" * 60, "ế" * 60),
    ("ế" * 61, None),
    ("   ", None),
    (None, None),
    ("One\nTwo", None),
    ("One\u2028Two", None),
    ("Title\0", None),
    ("\x1bTitle", None),
    ("**Title**", None),
    ("<b>Title</b>", None),
    ("- Title", None),
    ("team@example.invalid", None),
    ("ID 12345678901", None),
    ("71a3e0db-ae9f-4a68-8dad-f38a63cf2bf4", None),
    ("https://example.invalid", None),
])
def test_normalize_title(raw, expected):
    from dxos_ai.agent.title import normalize_title

    assert normalize_title(raw) == expected


@pytest.fixture
def thread(client, actors):
    actor = actors["user"]
    headers = client.actor_headers(actor)
    response = client.post(CONVERSATIONS, headers=headers, json={"title": DEFAULT})
    assert response.status_code == 201
    return actor, response.json()["id"], headers


def test_title_runs_after_response_and_only_once(client, thread, monkeypatch, llm):
    actor, conversation, headers = thread
    events = []
    key = uuid4()
    query = "Lịch bảo trì van?"

    def generate(self, messages, context, *, tools=None):
        if context.operation_key.endswith(":title"):
            events.append("title")
            assert context.operation_key == f"conversation:{conversation}:title"
            assert context.actor.user_id == actor.user_id
            assert context.actor.expires_at == int(actor.expires_at)
            assert not context.sources and tools is None
            assert context.assistant and context.expected_model_revision == llm
            assert [message["role"] for message in messages] == ["system", "user"]
            assert messages[-1]["content"] == query
            return ChatResult("Lịch bảo trì van", [], None, None)
        return final("GENERAL", "Answer")

    # Assert on ASGI send events, since TestClient waits for background tasks.
    async def app(scope, receive, send):
        async def capture(message):
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                events.append("body")

        await client.app(scope, receive, capture)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    with TestClient(app) as api:
        api.actor_headers = client.actor_headers
        result = ask(api, actor, conversation, query, key)
        assert events == ["body", "title"]
        assert ask(api, actor, conversation, query, key) == result
        ask(api, actor, conversation, "Second question")
    assert events.count("title") == 1
    assert client.get(f"{CONVERSATIONS}/{conversation}", headers=headers).json()["title"] == (
        "Lịch bảo trì van"
    )


@pytest.mark.parametrize("change", ["failure", "invalid", "tools", "custom", "deleted", "expired"])
def test_title_failure_or_changed_eligibility(client, thread, admin_db, monkeypatch, change):
    actor, conversation, headers = thread
    calls = []

    def generate(self, messages, context, **kwargs):
        if not context.operation_key.endswith(":title"):
            return final("GENERAL", "Answer")
        calls.append(context.operation_key)
        if change == "failure":
            raise ModelError("MODEL_PROCESSING_DENIED")
        if change == "invalid":
            return ChatResult("**Invalid**", [], None, None)
        if change == "tools":
            return ChatResult("Title", [{"id": "unexpected"}], None, None)
        if change == "expired":
            monkeypatch.setattr(
                identity, "time", SimpleNamespace(time=lambda: actor.expires_at + 1),
            )
        if change in ("custom", "deleted"):
            update = "title='Custom'" if change == "custom" else "deleted_at=clock_timestamp()"
            with admin_db.begin() as db:
                db.execute(text(f"UPDATE cap_ai.conversations SET {update} WHERE id=:id"),
                           {"id": conversation})
        return ChatResult("Generated title", [], None, None)

    monkeypatch.setattr(ModelGateway, "generate", generate)
    key = uuid4()
    result = ask(client, actor, conversation, key=key)
    assert result["answer"] == "Answer"
    assert len(calls) == 1
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT title FROM cap_ai.conversations WHERE id=:id"),
                         {"id": conversation}) == ("Custom" if change == "custom" else DEFAULT)
    if change == "deleted":
        assert client.get(f"{CONVERSATIONS}/{conversation}", headers=headers).status_code == 404
    if change in ("failure", "invalid", "tools"):
        assert ask(client, actor, conversation, key=key) == result
        assert len(calls) == 1


def test_title_not_scheduled_on_authorization_changed(client, thread, monkeypatch):
    actor, conversation, _ = thread
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        monkeypatch.setattr(identity, "time", SimpleNamespace(time=lambda: actor.expires_at + 1))
        return final("GENERAL", "Answer")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    assert ask(client, actor, conversation)["reason"] == "AUTHORIZATION_CHANGED"
    assert len(calls) == 1


def test_uncertain_first_turn_does_not_schedule_title(client, thread, monkeypatch):
    actor, conversation, headers = thread
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if context.operation_key.endswith(":title"):
            return ChatResult("Generated title", [], None, None)
        raise ModelError("MODEL_CALL_UNCERTAIN")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    key = uuid4()
    result = ask(client, actor, conversation, key=key)
    assert (result["status"], result["reason"]) == ("UNAVAILABLE", "MODEL_CALL_UNCERTAIN")
    assert ask(client, actor, conversation, key=key) == result
    assert calls == [f"turn:{conversation}:{key}:generate:0"]
    assert client.get(f"{CONVERSATIONS}/{conversation}", headers=headers).json()["title"] == DEFAULT


def test_competing_first_turn_schedules_one_title(client, thread, monkeypatch):
    actor, conversation, headers = thread
    entered, release = Event(), Event()
    calls = []

    def generate(self, messages, context, **kwargs):
        if context.operation_key.endswith(":title"):
            calls.append(context.operation_key)
            return ChatResult("Generated title", [], None, None)
        entered.set()
        assert release.wait(5)
        return final("GENERAL", "Answer")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(ask, client, actor, conversation)
        try:
            assert entered.wait(5)
            second = client.post(
                f"{CONVERSATIONS}/{conversation}/messages", json={"query": "Another"},
                headers=headers | {"Idempotency-Key": str(uuid4())},
            )
            assert second.status_code == 409
        finally:
            release.set()
        assert first.result(timeout=5)["message_seq"] == 2
    assert len(calls) == 1


def test_first_turn_with_original_custom_title_is_ineligible(client, actors, admin_db, monkeypatch):
    actor = actors["user"]
    conversation = create(client, actor)
    calls = []

    def generate(self, messages, context, **kwargs):
        calls.append(context.operation_key)
        if context.operation_key.endswith(":title"):
            return ChatResult("Generated title", [], None, None)
        with admin_db.begin() as db:
            db.execute(text("UPDATE cap_ai.conversations SET title=:title WHERE id=:id"),
                       {"title": DEFAULT, "id": conversation})
        return final("GENERAL", "Answer")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    assert ask(client, actor, conversation)["answer"] == "Answer"
    assert len(calls) == 1


def test_expired_first_turn_replay_does_not_generate_title(client, thread, admin_db, monkeypatch):
    actor, conversation, _ = thread
    key = uuid4()
    query = "Question"
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.messages(
                conversation_id,seq,role,content,status,client_turn_id,lease_until
            )
            VALUES (:id,1,'user',:query,'RUNNING',:key,clock_timestamp()-interval '1 second')
        """), {"id": conversation, "query": query, "key": key})

    def generate(self, messages, context, **kwargs):
        pytest.fail("Expired first-turn replay must not call a model")

    monkeypatch.setattr(ModelGateway, "generate", generate)
    assert ask(client, actor, conversation, query, key)["reason"] == "MODEL_CALL_UNCERTAIN"


def test_actor_expiration_while_waiting_for_title_write(client, thread, admin_db, monkeypatch, llm):
    from dxos_ai.agent import title

    actor, conversation, headers = thread
    now = [time.time()]
    actor = replace(actor, expires_at=now[0] + 10)
    test_clock = SimpleNamespace(time=lambda: now[0])
    monkeypatch.setattr(identity, "time", test_clock)
    monkeypatch.setattr(title, "time", test_clock, raising=False)
    monkeypatch.setattr(ModelGateway, "generate", lambda *a, **kw: ChatResult(
        "Generated title", [], None, None,
    ))

    with ThreadPoolExecutor(max_workers=1) as pool:
        with admin_db.begin() as lock:
            lock.execute(text("SELECT 1 FROM cap_ai.conversations WHERE id=:id FOR UPDATE"), {
                "id": conversation,
            })
            task = pool.submit(
                title.generate_conversation_title, actor, conversation, "Question", llm,
            )
            limit = time.monotonic() + 5
            while time.monotonic() < limit:
                with admin_db.connect() as db:
                    blocked = db.scalar(text("""
                        SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE usename='dxos_ai_api'
                            AND wait_event_type='Lock' AND query LIKE '%title IN%')
                    """))
                if blocked:
                    break
                time.sleep(0.01)
            assert blocked
            now[0] = actor.expires_at + 1
        task.result(timeout=5)

    assert client.get(f"{CONVERSATIONS}/{conversation}", headers=headers).json()["title"] == DEFAULT
