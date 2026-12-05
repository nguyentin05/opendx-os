# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE cap_ai.models
            DROP CONSTRAINT models_input_chars_check,
            DROP CONSTRAINT models_output_tokens_check;
        ALTER TABLE cap_ai.models
            ADD CONSTRAINT models_input_chars_check
                CHECK (input_chars BETWEEN 1 AND 4000000),
            ADD CONSTRAINT models_output_tokens_check
                CHECK (output_tokens BETWEEN 1 AND 65536);

        ALTER TABLE cap_ai.assistant_settings
            DROP CONSTRAINT assistant_settings_working_context_limit_check;
        ALTER TABLE cap_ai.assistant_settings
            ADD CONSTRAINT assistant_settings_working_context_limit_check
                CHECK (working_context_limit BETWEEN 4096 AND 1048576);
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
