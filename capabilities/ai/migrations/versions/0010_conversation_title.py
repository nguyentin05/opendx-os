# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE (title) ON cap_ai.conversations TO dxos_ai_api")


def downgrade() -> None:
    raise RuntimeError("AI schema downgrades require an explicit deployment procedure")
