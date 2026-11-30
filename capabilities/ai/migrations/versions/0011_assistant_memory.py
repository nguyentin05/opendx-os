# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.conversations ADD COLUMN summarized_through_seq
            int NOT NULL DEFAULT 0 CHECK (summarized_through_seq >= 0);
        UPDATE cap_ai.conversations SET summary='', summary_sources='[]'
            WHERE summary<>'' OR summary_sources<>'[]'::jsonb;
        GRANT UPDATE (summarized_through_seq) ON cap_ai.conversations TO dxos_ai_api;

        CREATE TABLE cap_ai.assistant_settings (
            singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
            working_context_limit int NOT NULL DEFAULT 16384
                CHECK (working_context_limit BETWEEN 4096 AND 131072)
        );
        INSERT INTO cap_ai.assistant_settings(singleton) VALUES (true);
        GRANT SELECT ON cap_ai.assistant_settings TO dxos_ai_api;
        GRANT UPDATE (working_context_limit) ON cap_ai.assistant_settings TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
