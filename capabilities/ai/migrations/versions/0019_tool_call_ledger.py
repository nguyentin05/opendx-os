# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE cap_ai.tool_calls (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            conversation_id uuid NOT NULL REFERENCES cap_ai.conversations(id),
            turn_seq int,
            tool_call_id text NOT NULL,
            tool_name text NOT NULL,
            tool_version text NOT NULL,
            normalized_args jsonb NOT NULL,
            args_hash text NOT NULL,
            result_refs jsonb NOT NULL DEFAULT '[]',
            source_ids jsonb NOT NULL DEFAULT '[]',
            status text NOT NULL CHECK (status IN ('SUCCEEDED','FAILED')),
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            FOREIGN KEY (conversation_id, turn_seq)
                REFERENCES cap_ai.messages(conversation_id, seq)
        );
        CREATE INDEX tool_calls_reuse ON cap_ai.tool_calls(
            conversation_id, tool_name, args_hash, tool_version, expires_at
        );

        GRANT SELECT, INSERT ON cap_ai.tool_calls TO dxos_ai_api;
        GRANT UPDATE (turn_seq) ON cap_ai.tool_calls TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
