# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import pytest
from sqlalchemy import text

from dxos_ai.models import registry

PREFIX = "/api/cap/ai/admin"


@pytest.fixture(autouse=True)
def confirmed_defaults(admin_db):
    with admin_db.begin() as db:
        db.execute(text("""
            INSERT INTO cap_ai.processing_settings(singleton)
            VALUES (true) ON CONFLICT (singleton) DO UPDATE
            SET allow_hosted_personal=false, allow_hosted_application=false
        """))


def test_fresh_and_upgraded_settings_start_disabled(admin_db):
    with admin_db.connect() as db:
        assert db.execute(text("""
            SELECT singleton, allow_hosted_personal, allow_hosted_application
            FROM cap_ai.processing_settings
        """)).all() == [(True, False, False)]
        assert registry.read_processing_settings(db) == registry.ProcessingSettings(
            allow_hosted_personal=False, allow_hosted_application=False,
        )


def test_processing_settings_grants_are_narrow(admin_db):
    with admin_db.connect() as db:
        assert db.scalar(text("""
            SELECT has_table_privilege('dxos_ai_api','cap_ai.processing_settings','SELECT')
              AND has_table_privilege('dxos_ai_worker','cap_ai.processing_settings','SELECT')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.processing_settings','INSERT')
              AND NOT has_table_privilege('dxos_ai_worker','cap_ai.processing_settings','INSERT')
              AND NOT has_table_privilege('dxos_ai_api','cap_ai.processing_settings','DELETE')
              AND NOT has_table_privilege('dxos_ai_worker','cap_ai.processing_settings','DELETE')
              AND has_column_privilege('dxos_ai_api','cap_ai.processing_settings',
                  'allow_hosted_personal','UPDATE')
              AND has_column_privilege('dxos_ai_api','cap_ai.processing_settings',
                  'allow_hosted_application','UPDATE')
              AND NOT has_column_privilege('dxos_ai_api','cap_ai.processing_settings',
                  'singleton','UPDATE')
              AND NOT has_table_privilege('dxos_ai_worker','cap_ai.processing_settings','UPDATE')
        """))


def test_registry_exposes_processing_settings_only(client, actors):
    auth = client.actor_headers(actors["admin"])
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["processing_settings"] == {
        "allow_hosted_personal": False, "allow_hosted_application": False,
    }
    assert "policies" not in body


def test_patch_updates_one_flag_and_preserves_the_other(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/processing-settings", headers=auth, json={
        "allow_hosted_personal": True,
    })
    assert response.status_code == 200, response.text
    assert response.json() == {
        "allow_hosted_personal": True, "allow_hosted_application": False,
    }
    page = client.get(f"{PREFIX}/registry", headers=auth)
    assert page.json()["processing_settings"] == {
        "allow_hosted_personal": True, "allow_hosted_application": False,
    }
    with admin_db.connect() as db:
        action, details = db.execute(text("""
            SELECT action, details FROM cap_ai.model_audit ORDER BY id DESC LIMIT 1
        """)).one()
    assert action == "SET_PROCESSING_SETTINGS"
    assert details == {
        "old": {"allow_hosted_personal": False, "allow_hosted_application": False},
        "new": {"allow_hosted_personal": True, "allow_hosted_application": False},
    }


def test_patch_updates_both_flags_atomically(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/processing-settings", headers=auth, json={
        "allow_hosted_personal": True, "allow_hosted_application": True,
    })
    assert response.status_code == 200, response.text
    assert response.json() == {
        "allow_hosted_personal": True, "allow_hosted_application": True,
    }
    with admin_db.connect() as db:
        assert db.execute(text("""
            SELECT allow_hosted_personal, allow_hosted_application
            FROM cap_ai.processing_settings
        """)).one() == (True, True)
        action, details = db.execute(text("""
            SELECT action, details FROM cap_ai.model_audit ORDER BY id DESC LIMIT 1
        """)).one()
    assert action == "SET_PROCESSING_SETTINGS"
    assert details["new"] == {
        "allow_hosted_personal": True, "allow_hosted_application": True,
    }


@pytest.mark.parametrize("body", [
    {},
    {"unknown": True},
    {"allow_hosted_personal": None},
    {"allow_hosted_application": None},
    {"allow_hosted_personal": "true"},
    {"allow_hosted_personal": 1},
    {"allow_hosted_personal": True, "allow_hosted_application": None},
])
def test_invalid_patch_rejected(client, actors, body):
    auth = client.actor_headers(actors["admin"])
    response = client.patch(f"{PREFIX}/processing-settings", headers=auth, json=body)
    assert response.status_code == 422, response.text


def test_non_admin_and_revoked_admin_cannot_patch(client, admin_db, actors):
    user = client.actor_headers(actors["user"])
    assert client.patch(f"{PREFIX}/processing-settings", headers=user, json={
        "allow_hosted_personal": True,
    }).status_code == 403
    admin = client.actor_headers(actors["admin"])
    with admin_db.begin() as db:
        db.execute(text("""
            DELETE FROM core.user_roles WHERE user_id=:actor AND role_name=:role
        """), {"actor": actors["admin"].user_id, "role": actors["admin"].role})
    assert client.patch(f"{PREFIX}/processing-settings", headers=admin, json={
        "allow_hosted_personal": True,
    }).status_code == 403


def test_missing_settings_row_is_a_configuration_error(admin_db):
    with admin_db.begin() as db:
        db.execute(text("DELETE FROM cap_ai.processing_settings"))
    with admin_db.connect() as db:
        with pytest.raises(registry.ProcessingConfigurationError):
            registry.read_processing_settings(db)


def test_missing_settings_row_is_a_503_not_a_crash(client, admin_db, actors):
    auth = client.actor_headers(actors["admin"])
    with admin_db.begin() as db:
        db.execute(text("DELETE FROM cap_ai.processing_settings"))
    for method, path in (("GET", "/registry"), ("PATCH", "/processing-settings")):
        response = client.request(
            method, f"{PREFIX}{path}", headers=auth,
            **({"json": {"allow_hosted_personal": True}} if method == "PATCH" else {}),
        )
        assert response.status_code == 503, (method, path, response.text)
        assert response.json() == {"error": {"code": "PROCESSING_SETTINGS_MISSING"}}
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM cap_ai.processing_settings")) == 0


def test_upgrade_from_0008_drops_legacy_policies(monkeypatch):
    import os

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine

    from dxos_ai.database import postgres_url

    dsn = os.environ.get("AI_TEST_UPGRADE_DATABASE_URL")
    if not dsn:
        pytest.skip("requires a disposable database migrated to revision 0008")
    url = postgres_url(dsn)
    assert url.database and url.database.endswith("_test")
    db = create_engine(url)
    try:
        with db.connect() as connection:
            if connection.scalar(text(
                "SELECT version_num FROM cap_ai.alembic_version"
            )) != "0008":
                pytest.skip("requires a separate disposable database migrated to revision 0008")
        with db.begin() as db_session:
            provider = db_session.scalar(text("""
                INSERT INTO cap_ai.model_providers(name, execution, endpoint, protocol)
                VALUES (gen_random_uuid()::text, 'LOCAL', 'http://localhost', 'openai')
                RETURNING id
            """))
            revision = db_session.scalar(text("""
                INSERT INTO cap_ai.models(
                    provider_id, purpose, name, dimension, input_chars, output_tokens
                ) VALUES (:provider, 'LLM', 'legacy', NULL, 1000, 1) RETURNING revision
            """), {"provider": provider})
            db_session.execute(text("""
                INSERT INTO cap_ai.processing_policies(data_class, purpose, revision, decision)
                VALUES ('QUERY', 'LLM', :revision, 'ALLOW')
            """), {"revision": revision})
            db_session.execute(text("""
                INSERT INTO cap_ai.model_audit(actor_id, action, target)
                SELECT id, 'SEED', 'seed' FROM core.users LIMIT 1
            """))
            tables = ("model_providers", "models", "model_audit", "documents")
            before = {
                table: db_session.scalar(text(f"SELECT count(*) FROM cap_ai.{table}"))
                for table in tables
            }

        monkeypatch.setenv("AI_MIGRATION_DATABASE_URL", dsn)
        command.upgrade(Config("alembic.ini"), "head")

        with db.connect() as connection:
            assert connection.scalar(
                text("SELECT to_regclass('cap_ai.processing_policies')")
            ) is None
            assert connection.execute(text("""
                SELECT singleton, allow_hosted_personal, allow_hosted_application
                FROM cap_ai.processing_settings
            """)).all() == [(True, False, False)]
            after = {
                table: connection.scalar(text(f"SELECT count(*) FROM cap_ai.{table}"))
                for table in tables
            }
            assert after == before
    finally:
        db.dispose()
