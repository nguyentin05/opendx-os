# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from hashlib import sha256
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.models.registry import ModelPurpose


def embedding_ready(session: Session, version_id: UUID) -> bool:
    return bool(session.scalar(text("SELECT cap_ai.embedding_ready(:version)"), {
        "version": version_id,
    }))


def operation_state(session: Session, operation_key: str) -> str | None:
    key = sha256(f"{ModelPurpose.EMBEDDING}:{operation_key}".encode()).hexdigest()
    return session.scalar(text("SELECT cap_ai.model_operation_state(:key)"), {"key": key})
