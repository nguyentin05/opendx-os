# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from sqlalchemy import text


def test_model_deployments_table_and_nullable_provider_fk(admin_db):
    with admin_db.begin() as db:
        cols = db.execute(text("""
            SELECT column_name, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'cap_ai' AND table_name = 'model_deployments'
        """)).mappings().all()
        col_map = {row["column_name"]: row["is_nullable"] for row in cols}
        expected = {"id", "revision", "provider_id", "weight", "priority", "rpm", "tpm", "enabled"}
        assert expected <= set(col_map)

        nullable = db.scalar(text("""
            SELECT is_nullable FROM information_schema.columns
            WHERE table_schema = 'cap_ai' AND table_name = 'models' AND column_name = 'provider_id'
        """))
        assert nullable == "YES"
