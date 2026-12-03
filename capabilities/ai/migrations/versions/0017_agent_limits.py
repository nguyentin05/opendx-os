# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.assistant_settings
            ADD COLUMN max_tool_calls_per_turn int NOT NULL DEFAULT 2
                CHECK (max_tool_calls_per_turn BETWEEN 1 AND 16),
            ADD COLUMN recursion_limit int NOT NULL DEFAULT 12
                CHECK (recursion_limit BETWEEN 4 AND 40),
            ADD COLUMN tool_retrieval_limit int NOT NULL DEFAULT 5
                CHECK (tool_retrieval_limit BETWEEN 1 AND 20),
            ADD COLUMN compaction_trigger_ratio numeric(3,2) NOT NULL DEFAULT 0.80
                CHECK (compaction_trigger_ratio BETWEEN 0.50 AND 0.95),
            ADD COLUMN compaction_target_ratio numeric(3,2) NOT NULL DEFAULT 0.50
                CHECK (compaction_target_ratio BETWEEN 0.20 AND 0.75);

        ALTER TABLE cap_ai.assistant_settings
            ADD CONSTRAINT assistant_compaction_ratios
                CHECK (compaction_target_ratio < compaction_trigger_ratio);

        GRANT UPDATE (
            max_tool_calls_per_turn, recursion_limit, tool_retrieval_limit,
            compaction_trigger_ratio, compaction_target_ratio
        ) ON cap_ai.assistant_settings TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
