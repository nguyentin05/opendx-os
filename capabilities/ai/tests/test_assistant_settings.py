# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from test_agent import ask, create

from dxos_ai.database import postgres_url
from dxos_ai.models import registry
from dxos_ai.models.gateway import ModelGateway

PREFIX = "/api/cap/ai/admin"
CONVERSATIONS = "/api/cap/ai/conversations"
PROVENANCE = '[{"document_id":"00000000-0000-0000-0000-000000000001",' \
             '"version_id":"00000000-0000-0000-0000-000000000002"}]'
ASSISTANT_DEFAULTS = {
    "working_context_limit": 16384,
    "tool_inline_result_max_bytes": 1024,
    "max_tool_calls_per_turn": 2,
    "recursion_limit": 12,
    "tool_retrieval_limit": 5,
    "compaction_trigger_ratio": 0.8,
    "compaction_target_ratio": 0.5,
}


@pytest.fixture
def restore_defaults(admin_db):
    with admin_db.begin() as db:
        personal, application = db.execute(text("""
            SELECT allow_hosted_personal, allow_hosted_application
            FROM cap_ai.processing_settings
        """)).one()
    yield
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.assistant_settings(singleton) VALUES (true)
            ON CONFLICT (singleton) DO UPDATE SET working_context_limit=16384,
                tool_inline_result_max_bytes=1024, max_tool_calls_per_turn=2,
                recursion_limit=12, tool_retrieval_limit=5,
                compaction_trigger_ratio=0.80, compaction_target_ratio=0.50
        """))
        db.execute(text("""
            UPDATE cap_ai.processing_settings SET allow_hosted_personal=:personal,
                allow_hosted_application=:application WHERE singleton
        """), {"personal": personal, "application": application})


def test_registry_exposes_default(client, actors, admin_db):
    auth = client.actor_headers(actors["admin"])
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.status_code == 200, page.text
    assert page.json()["assistant_settings"] == {
        "working_context_limit": 16384,
        "tool_inline_result_max_bytes": 1024,
        "max_tool_calls_per_turn": 2,
        "recursion_limit": 12,
        "tool_retrieval_limit": 5,
        "compaction_trigger_ratio": 0.8,
        "compaction_target_ratio": 0.5,
    }
    with admin_db.connect() as db:
        assert registry.read_assistant_settings(db) == registry.AssistantSettings(
            working_context_limit=16384,
            tool_inline_result_max_bytes=1024,
            max_tool_calls_per_turn=2,
            recursion_limit=12,
            tool_retrieval_limit=5,
            compaction_trigger_ratio=0.8,
            compaction_target_ratio=0.5,
        )


def test_patch_updates_assistant_setting_only(client, actors, admin_db, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.processing_settings SET allow_hosted_personal=true,
                allow_hosted_application=false WHERE singleton
        """))
    before = client.get(f"{PREFIX}/registry", headers=auth).json()["processing_settings"]
    assert before == {"allow_hosted_personal": True, "allow_hosted_application": False}
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "working_context_limit": 32768,
    })
    assert response.status_code == 200, response.text
    assert response.json() == ASSISTANT_DEFAULTS | {"working_context_limit": 32768}
    after = client.get(f"{PREFIX}/registry", headers=auth).json()
    assert after["assistant_settings"] == response.json()
    assert after["processing_settings"] == before
    with admin_db.connect() as db:
        assert db.execute(text("""
            SELECT action, details FROM cap_ai.model_audit WHERE actor_id=:actor
        """), {"actor": actors["admin"].user_id}).all() == [
            ("SET_ASSISTANT_SETTINGS", {
                "old": ASSISTANT_DEFAULTS,
                "new": ASSISTANT_DEFAULTS | {"working_context_limit": 32768},
            }),
        ]


def test_context_limit_boundary_is_accepted(client, actors, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "working_context_limit": 1_048_576,
    })
    assert response.status_code == 200, response.text
    assert response.json()["working_context_limit"] == 1_048_576


def test_patch_updates_tool_inline_threshold_only(client, actors, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "tool_inline_result_max_bytes": 4096,
    })
    assert response.status_code == 200, response.text
    assert response.json() == ASSISTANT_DEFAULTS | {"tool_inline_result_max_bytes": 4096}


def test_patch_updates_agent_limits_and_compaction_ratios(client, actors, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    changes = {
        "max_tool_calls_per_turn": 3,
        "recursion_limit": 20,
        "tool_retrieval_limit": 8,
        "compaction_trigger_ratio": 0.9,
        "compaction_target_ratio": 0.4,
    }
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json=changes)
    assert response.status_code == 200, response.text
    assert response.json() == ASSISTANT_DEFAULTS | changes
    assert client.get(f"{PREFIX}/registry", headers=auth).json()[
        "assistant_settings"
    ] == response.json()


def test_recursion_limit_boundary_is_accepted(client, actors, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "max_tool_calls_per_turn": 3,
        "recursion_limit": 8,
    })
    assert response.status_code == 200, response.text
    assert response.json()["recursion_limit"] == 8


def test_incompatible_recursion_limit_reports_the_constraint(client, actors, restore_defaults):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
        "max_tool_calls_per_turn": 6,
    })
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert "recursion_limit" in detail
    assert "2 * max_tool_calls_per_turn + 2" in detail


def test_database_rejects_incompatible_recursion_limit(admin_db):
    with pytest.raises(IntegrityError):
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.assistant_settings
                SET max_tool_calls_per_turn=16, recursion_limit=12
                WHERE singleton
            """))


def test_database_rejects_context_limit_above_max(admin_db):
    with pytest.raises(IntegrityError):
        with admin_db.begin() as db:
            db.execute(text("""
                UPDATE cap_ai.assistant_settings
                SET working_context_limit=1048577
                WHERE singleton
            """))


@pytest.mark.parametrize("body", [
    {},
    {"working_context_limit": 4095},
    {"working_context_limit": 1048577},
    {"working_context_limit": True},
    {"working_context_limit": "16384"},
    {"working_context_limit": None},
    {"working_context_limit": 16384, "unknown": 0},
    {"tool_inline_result_max_bytes": 127},
    {"tool_inline_result_max_bytes": 65537},
    {"tool_inline_result_max_bytes": True},
    {"tool_inline_result_max_bytes": "1024"},
    {"tool_inline_result_max_bytes": None},
    {"max_tool_calls_per_turn": 0},
    {"max_tool_calls_per_turn": 17},
    {"max_tool_calls_per_turn": True},
    {"max_tool_calls_per_turn": "2"},
    {"max_tool_calls_per_turn": None},
    {"recursion_limit": 3},
    {"recursion_limit": 41},
    {"tool_retrieval_limit": 0},
    {"tool_retrieval_limit": 21},
    {"compaction_trigger_ratio": 0.49},
    {"compaction_trigger_ratio": 0.96},
    {"compaction_trigger_ratio": "0.8"},
    {"compaction_trigger_ratio": None},
    {"compaction_target_ratio": 0.19},
    {"compaction_target_ratio": 0.76},
    {"compaction_trigger_ratio": 0.6, "compaction_target_ratio": 0.7},
    {"max_tool_calls_per_turn": 16},
    {"max_tool_calls_per_turn": 6},
    {"recursion_limit": 6, "max_tool_calls_per_turn": 3},
])
def test_invalid_patch_rejected(client, actors, body):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/assistant-settings", headers=auth, json=body)
    assert response.status_code == 422, response.text


def test_non_admin_and_revoked_admin_cannot_patch(client, actors, admin_db):
    def patch(actor):
        return client.patch(
            f"{PREFIX}/assistant-settings", headers=client.actor_headers(actor),
            json={"working_context_limit": 32768},
        )

    assert patch(actors["user"]).status_code == 403
    admin = actors["admin"]
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role
        """), {"actor": admin.user_id, "role": admin.role})
    assert patch(admin).status_code == 403


def test_assistant_settings_grants_are_narrow(admin_db):
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT has_table_privilege('dxos_ai_api','cap_ai.assistant_settings','SELECT')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'working_context_limit','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'tool_inline_result_max_bytes','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'max_tool_calls_per_turn','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'recursion_limit','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'tool_retrieval_limit','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'compaction_trigger_ratio','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'compaction_target_ratio','UPDATE')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.assistant_settings','UPDATE')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.assistant_settings','INSERT')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.assistant_settings','DELETE')
              AND NOT has_column_privilege('dxos_ai_api','cap_ai.assistant_settings',
                  'singleton','UPDATE')
              AND NOT has_table_privilege('dxos_ai_worker','cap_ai.assistant_settings','SELECT')
              AND NOT has_any_column_privilege(
                  'dxos_ai_worker','cap_ai.assistant_settings','UPDATE')
              AND has_table_privilege('dxos_ai_api','cap_ai.messages','INSERT')
              AND NOT has_column_privilege(
                  'dxos_ai_api','cap_ai.messages','tool_exchanges','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.conversations',
                  'summarized_through_seq','UPDATE')
              AND NOT has_column_privilege('dxos_ai_api','cap_ai.conversations',
                  'owner_id','UPDATE')
              AND NOT has_any_column_privilege('dxos_ai_worker','cap_ai.conversations','UPDATE')
        """))


def test_missing_singleton_fails_closed(client, actors, admin_db, monkeypatch, restore_defaults):
    with admin_db.begin() as db:
        db.execute(text("DELETE FROM cap_ai.assistant_settings"))
    auth = client.actor_headers(actors["admin"])
    for response in (
        client.get(f"{PREFIX}/registry", headers=auth),
        client.patch(f"{PREFIX}/assistant-settings", headers=auth, json={
            "working_context_limit": 32768,
        }),
    ):
        assert response.status_code == 503, response.text
        assert response.json() == {"error": {"code": "ASSISTANT_SETTINGS_MISSING"}}

    used_provider = []
    monkeypatch.setattr(ModelGateway, "generate", lambda *args, **kwargs: used_provider.append(1))
    actor = actors["user"]
    result = ask(client, actor, create(client, actor))
    assert result["status"] == "UNAVAILABLE"
    assert result["reason"] == "ASSISTANT_UNAVAILABLE"
    assert not used_provider
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM cap_ai.assistant_settings")) == 0


def test_deletion_clears_all_memory_fields(client, actors, admin_db):
    actor = actors["user"]
    conversation_id = create(client, actor)
    with admin_db.begin() as db:
        db.execute(text("""
            UPDATE cap_ai.conversations SET summary='previous summary',
                summary_sources=CAST(:sources AS jsonb), summarized_through_seq=2
            WHERE id=:id
        """), {"id": conversation_id, "sources": PROVENANCE})
    response = client.delete(
        f"{CONVERSATIONS}/{conversation_id}", headers=client.actor_headers(actor),
    )
    assert response.status_code == 204, response.text
    with admin_db.connect() as db:
        assert db.execute(text("""
            SELECT deleted_at IS NOT NULL, summary, summary_sources, summarized_through_seq
            FROM cap_ai.conversations WHERE id=:id
        """), {"id": conversation_id}).one() == (True, "", [], 0)


def test_upgrade_from_0010_preserves_title_transcript_and_resets_memory(monkeypatch):
    dsn = os.environ.get("AI_TEST_ASSISTANT_UPGRADE_DATABASE_URL")
    if not dsn:
        pytest.skip("requires a separate disposable database migrated to revision 0010")
    url = postgres_url(dsn)
    assert url.database and url.database.endswith("_test")
    database = create_engine(url)
    try:
        owner, conversation, turn = uuid4(), uuid4(), uuid4()
        with database.begin() as db:
            assert db.scalar(text("SELECT version_num FROM cap_ai.alembic_version")) == "0010"
            db.execute(text("""
                INSERT INTO core.users(id, email, display_name) VALUES (:id,:email,'Upgrade test')
            """), {"id": owner, "email": f"{owner}@test.invalid"})
            db.execute(text("""
                INSERT INTO cap_ai.conversations(id,owner_id,title,summary,summary_sources)
                VALUES (:id,:owner,'Legacy','legacy excerpts',CAST(:sources AS jsonb))
            """), {"id": conversation, "owner": owner, "sources": PROVENANCE})
            messages = text("""
                SELECT id,conversation_id,seq,role,content,status,client_turn_id,lease_until,
                    response,sources
                FROM cap_ai.messages WHERE conversation_id=:id ORDER BY seq
            """)
            db.execute(text("""
                INSERT INTO cap_ai.messages(
                    conversation_id,seq,role,content,status,client_turn_id,response,sources
                ) VALUES
                    (:id,1,'user','Original question','RECEIVED',:turn,NULL,'[]'),
                    (:id,2,'assistant','Original answer','ANSWERED',NULL,
                     '{"mode":"GROUNDED"}',CAST(:sources AS jsonb))
            """), {"id": conversation, "turn": turn, "sources": PROVENANCE})
            before = db.execute(messages, {"id": conversation}).all()
            processing = text("SELECT * FROM cap_ai.processing_settings")
            db.execute(text("""
                UPDATE cap_ai.processing_settings SET allow_hosted_application=true
                WHERE singleton
            """))
            hosted_flags = db.execute(processing).all()
        monkeypatch.setenv("AI_MIGRATION_DATABASE_URL", dsn)
        command.upgrade(Config("alembic.ini"), "head")
        with database.connect() as db:
            assert db.execute(messages, {"id": conversation}).all() == before
            assert db.execute(processing).all() == hosted_flags
            assert db.execute(text("""
                SELECT title,summary,summary_sources,summarized_through_seq
                FROM cap_ai.conversations WHERE id=:id
            """), {"id": conversation}).one() == ("Legacy", "", [], 0)
            assert db.scalar(text("""
                SELECT has_column_privilege(
                    'dxos_ai_api', 'cap_ai.conversations', 'title', 'UPDATE'
                )
            """))
            assert db.execute(text("""
                SELECT singleton,working_context_limit,tool_inline_result_max_bytes,
                    max_tool_calls_per_turn,recursion_limit,tool_retrieval_limit,
                    compaction_trigger_ratio::float8,compaction_target_ratio::float8
                FROM cap_ai.assistant_settings
            """)).all() == [(True, 16384, 1024, 2, 12, 5, 0.8, 0.5)]
    finally:
        database.dispose()
