# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from uuid import UUID

import pytest
from langchain_core.tools import tool
from sqlalchemy import text
from sqlalchemy.orm import Session
from test_model_gateway import bind, flags, register

from dxos_ai.agent import context
from dxos_ai.agent.tools import ToolAvailability, ToolRegistration, resolve_tools
from dxos_ai.agent.tools.knowledge import knowledge_registration
from dxos_ai.database import engine
from dxos_ai.models.gateway import ModelError
from dxos_ai.models.registry import ModelPurpose


@pytest.mark.parametrize(("execution", "processing", "available"), [
    ("LOCAL", (False, False), True),
    ("LOCAL", None, True),
    ("HOSTED", (False, False), False),
    ("HOSTED", (True, False), True),
    ("HOSTED", (False, True), True),
    ("HOSTED", (True, True), True),
    ("HOSTED", None, False),
])
def test_capabilities_use_current_global_settings(
    client, admin_db, actors, execution, processing, available,
):
    auth = client.actor_headers(actors["admin"])
    endpoint = "http://127.0.0.1:8000/v1" if execution == "LOCAL" else "https://models.test/v1"
    _, revision = register(client, auth, ModelPurpose.LLM, endpoint=endpoint, execution=execution)
    with admin_db.begin() as db:
        previous_flags = db.execute(text("""
            SELECT allow_hosted_personal, allow_hosted_application FROM cap_ai.processing_settings
        """)).one()
        previous_limit = db.scalar(text(
            "SELECT working_context_limit FROM cap_ai.assistant_settings WHERE singleton"
        ))
        db.execute(text("UPDATE cap_ai.assistant_settings SET working_context_limit=8192"))
    if processing is None:
        with admin_db.begin() as db:
            db.execute(text("DELETE FROM cap_ai.processing_settings WHERE singleton"))
    else:
        flags(admin_db, *processing)
    try:
        with Session(engine()) as session:
            capabilities = context.load_capabilities(session, actors["user"])
        assert capabilities.memory_allowed is available
        assert capabilities.requires_knowledge is available
        if available:
            assert capabilities.tool_names == {"search_knowledge"}
            [schema] = capabilities.tool_schemas
            assert schema["function"]["name"] == "search_knowledge"
        else:
            assert capabilities.tools == ()
            assert capabilities.tool_schemas is None
        assert capabilities.budget.model_revision == UUID(revision)
        assert capabilities.budget.model_name == "fake"
        assert capabilities.budget.input_chars == 24000
        assert capabilities.budget.input_tokens == 8192
    finally:
        with admin_db.begin() as db:
            db.execute(text("""
                INSERT INTO cap_ai.processing_settings(singleton, allow_hosted_personal,
                    allow_hosted_application) VALUES (true, :personal, :application)
                ON CONFLICT (singleton) DO UPDATE SET
                    allow_hosted_personal=excluded.allow_hosted_personal,
                    allow_hosted_application=excluded.allow_hosted_application
            """), {"personal": previous_flags[0], "application": previous_flags[1]})
            db.execute(text("""
                UPDATE cap_ai.assistant_settings SET working_context_limit=:limit WHERE singleton
            """), {"limit": previous_limit})


@pytest.mark.parametrize(("missing", "reason"), [
    ("actor", "MODEL_PROCESSING_DENIED"),
    ("role", "MODEL_PROCESSING_DENIED"),
    ("binding", "MODEL_UNAVAILABLE"),
    ("settings", "ASSISTANT_UNAVAILABLE"),
    ("settings-and-binding", "ASSISTANT_UNAVAILABLE"),
])
def test_capabilities_fail_closed(client, admin_db, actors, missing, reason):
    auth = client.actor_headers(actors["admin"])
    register(client, auth, ModelPurpose.LLM)
    actor = actors["user"]
    missing_settings = missing in ("settings", "settings-and-binding")
    if missing in ("binding", "settings-and-binding"):
        bind(client, auth, ModelPurpose.LLM, None)
    with admin_db.begin() as db:
        if missing == "role":
            db.execute(text("DELETE FROM core.user_roles WHERE user_id=:id AND role_name=:role"),
                       {"id": actor.user_id, "role": actor.role})
        elif missing_settings:
            db.execute(text("DELETE FROM cap_ai.assistant_settings WHERE singleton"))
    try:
        with Session(engine()) as session, pytest.raises(ModelError, match=reason):
            context.load_capabilities(session, None if missing == "actor" else actor)
    finally:
        if missing_settings:
            with admin_db.begin() as db:
                db.execute(text("INSERT INTO cap_ai.assistant_settings(singleton) VALUES (true)"))


def test_tool_registry_filters_by_availability_and_keeps_metadata():
    @tool
    def visible(value: str) -> str:
        """Return the value unchanged."""
        return value

    @tool
    def hidden(value: str) -> str:
        """Return the value unchanged."""
        return value

    availability = ToolAvailability(object(), object(), object())
    registrations = (
        ToolRegistration(visible, lambda context: True),
        ToolRegistration(hidden, lambda context: False, requires_knowledge=True),
    )
    selected = resolve_tools(availability, registrations)
    assert [registration.tool.name for registration in selected] == ["visible"]
    assert not any(registration.requires_knowledge for registration in selected)
    assert knowledge_registration.tool.name == "search_knowledge"
    assert knowledge_registration.requires_knowledge is True


def test_capabilities_carry_configured_agent_limits(client, admin_db, actors):
    register(client, client.actor_headers(actors["admin"]), ModelPurpose.LLM)
    with admin_db.begin() as db:
        previous = dict(db.execute(text("""
            SELECT working_context_limit, max_tool_calls_per_turn, recursion_limit,
                tool_retrieval_limit, compaction_trigger_ratio, compaction_target_ratio
            FROM cap_ai.assistant_settings WHERE singleton
        """)).mappings().one())
        db.execute(text("""
            UPDATE cap_ai.assistant_settings SET working_context_limit=8192,
                max_tool_calls_per_turn=3, recursion_limit=20, tool_retrieval_limit=7,
                compaction_trigger_ratio=0.70, compaction_target_ratio=0.40
            WHERE singleton
        """))
    try:
        with Session(engine()) as session:
            capabilities = context.load_capabilities(session, actors["user"])
        assert capabilities.budget.input_tokens == 8192
        assert capabilities.max_tool_calls_per_turn == 3
        assert capabilities.recursion_limit == 20
        assert capabilities.tool_retrieval_limit == 7
        assert capabilities.budget.compaction_trigger_ratio == 0.7
        assert capabilities.budget.compaction_target_ratio == 0.4
    finally:
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.assistant_settings SET working_context_limit=:working_context_limit,
                    max_tool_calls_per_turn=:max_tool_calls_per_turn,
                    recursion_limit=:recursion_limit, tool_retrieval_limit=:tool_retrieval_limit,
                    compaction_trigger_ratio=:compaction_trigger_ratio,
                    compaction_target_ratio=:compaction_target_ratio
                WHERE singleton
            """), previous)
