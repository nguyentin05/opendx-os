# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # One immutable ModelRevision can fail over across hosts/providers that name
    # the same underlying model differently. NULL keeps today's behavior: send
    # revision.name to the provider.
    op.execute("""
        ALTER TABLE cap_ai.model_deployments
            ADD COLUMN model_name text
            CHECK (model_name IS NULL OR btrim(model_name) <> '');
        GRANT UPDATE (model_name) ON cap_ai.model_deployments TO dxos_ai_api;
    """)


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
