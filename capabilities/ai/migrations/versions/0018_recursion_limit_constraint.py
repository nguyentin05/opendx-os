# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.assistant_settings
            ADD CONSTRAINT assistant_recursion_for_tool_calls
                CHECK (recursion_limit >= 2 * max_tool_calls_per_turn + 2);
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
