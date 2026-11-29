# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from test_agent import CONVERSATIONS, ask, create, final

from dxos_ai.database import engine
from dxos_ai.models.gateway import ModelGateway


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
