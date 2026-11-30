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


def operation_state(
    session: Session, operation_key: str, purpose: ModelPurpose = ModelPurpose.EMBEDDING,
) -> str | None:
    key = sha256(f"{purpose}:{operation_key}".encode()).hexdigest()
    return session.scalar(text("SELECT cap_ai.model_operation_state(:key)"), {"key": key})


def defer_ingestion(session: Session, job_id: UUID, version_id: UUID, code: str | None) -> None:
    state = "FAILED" if code == "SOURCE_UNAVAILABLE" else "PENDING"
    args = {"job": job_id, "ver": version_id, "state": state, "code": code}
    session.execute(text("""
        UPDATE cap_ai.ingestion_jobs SET state=:state,error_code=:code,
            lease_token=NULL,lease_until=NULL,delegation_hash=NULL,
            publish_attempts=0,dispatched_at=NULL,next_dispatch_at=clock_timestamp()+interval '2s'
        WHERE id=:job
    """), args)
    session.execute(text("""
        UPDATE cap_ai.document_versions SET status=:state,indexed_embedding_revision=NULL
        WHERE id=:ver
    """), args)
