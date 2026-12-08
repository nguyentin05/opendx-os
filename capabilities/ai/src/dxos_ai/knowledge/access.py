# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.models.registry import DataClass, ModelPurpose, bindings
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, execution_allowed


def can_read(session: Session, actor: Actor, document_id: UUID, version_id: UUID) -> bool:
    return bool(session.scalar(text("""
        SELECT cap_ai.can_search_source(:actor, :role, :doc, :version)
        FROM cap_ai.documents WHERE id=:doc AND active_version=:version
          AND cap_ai.embedding_ready(active_version)
    """), {
        "actor": actor.user_id, "role": actor.role, "doc": document_id, "version": version_id,
    }))


def processing_classes(
    session: Session, context: ProcessingContext,
) -> set[tuple[DataClass, str | None]] | None:
    result: set[tuple[DataClass, str | None]] = set()
    if context.ingestion_job_id:
        source = session.execute(text("""
            SELECT d.app_id, d.owner_id FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.document_versions v ON v.id=j.version_id
            JOIN cap_ai.documents d ON d.id=v.document_id AND d.desired_version=v.id
            WHERE j.id=:job AND j.lease_token=:lease AND j.state='INDEXING'
              AND j.lease_until > clock_timestamp()
              AND cap_ai.source_current(d.id,v.id)
        """), {"job": context.ingestion_job_id, "lease": context.ingestion_lease}).one_or_none()
        if source is None:
            return None
        result.add(
            ("PERSONAL", None) if source.owner_id else ("APPLICATION", source.app_id)
        )
    for ref in context.sources:
        if not context.actor or not can_read(
            session, context.actor, ref.document_id, ref.version_id,
        ):
            return None
        source = session.execute(text("""
            SELECT owner_id, app_id FROM cap_ai.documents WHERE id=:doc
        """), {"doc": ref.document_id}).one()
        result.add(
            ("PERSONAL", None) if source.owner_id else ("APPLICATION", source.app_id)
        )
    return result


def ingestion_eligibility(session: Session, version_id: UUID) -> tuple[UUID | None, str | None]:
    source = session.execute(text("""
        SELECT d.owner_id,d.app_id FROM cap_ai.documents d
        WHERE d.desired_version=:ver AND cap_ai.source_current(d.id,:ver)
    """), {"ver": version_id}).one_or_none()
    if source is None:
        return None, "SOURCE_UNAVAILABLE"
    result = bindings(session, ModelPurpose.EMBEDDING)
    if result is None:
        return None, "MODEL_UNAVAILABLE"
    revision, deployments = result
    classes: set[tuple[DataClass, str | None]] = {
        ("PERSONAL", None) if source.owner_id else ("APPLICATION", source.app_id),
    }
    if not any(execution_allowed(session, d.execution, classes) for d in deployments):
        return revision.revision, "MODEL_PROCESSING_DENIED"
    return revision.revision, None
