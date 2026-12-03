# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.assistant_settings ADD COLUMN tool_inline_result_max_bytes int
            NOT NULL DEFAULT 1024
            CHECK (tool_inline_result_max_bytes BETWEEN 128 AND 65536);
        GRANT UPDATE (tool_inline_result_max_bytes) ON cap_ai.assistant_settings TO dxos_ai_api;

        ALTER TABLE cap_ai.messages ADD COLUMN tool_exchanges jsonb NOT NULL DEFAULT '[]'
            CHECK (jsonb_typeof(tool_exchanges) = 'array');
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
