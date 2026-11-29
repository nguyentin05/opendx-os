# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE cap_ai.processing_settings (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            allow_hosted_personal boolean NOT NULL DEFAULT false,
            allow_hosted_application boolean NOT NULL DEFAULT false
        );
        INSERT INTO cap_ai.processing_settings(singleton) VALUES (true);
        GRANT SELECT ON cap_ai.processing_settings TO dxos_ai_api, dxos_ai_worker;
        GRANT UPDATE (allow_hosted_personal, allow_hosted_application)
            ON cap_ai.processing_settings TO dxos_ai_api;

        DROP TABLE cap_ai.processing_policies;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
