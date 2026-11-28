# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import logging
from threading import Event

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.database import engine
from dxos_ai.knowledge.access import ingestion_eligibility
from dxos_ai.knowledge.readiness import defer_ingestion
from dxos_ai.models.registry import ModelPurpose, binding, model_lock

MAX_PUBLISH_ATTEMPTS = 8
BROKER_RECOVERY_SECONDS = 360


def reconcile_embedding_jobs(session: Session, *, limit: int = 10) -> int:
    model_lock(session, shared=True)
    model = binding(session, ModelPurpose.EMBEDDING)
    if model is None:
        return 0
    rows = session.execute(text("""
        WITH stale AS (
            SELECT j.id FROM cap_ai.ingestion_jobs j
            JOIN cap_ai.document_versions v ON v.id=j.version_id
            JOIN cap_ai.documents d ON d.id=v.document_id AND d.desired_version=v.id
            WHERE j.state='READY' AND v.status='READY' AND (
                v.indexed_embedding_revision IS NULL OR v.indexed_embedding_revision<:rev
                OR v.indexed_embedding_revision>:rev
            )
              AND cap_ai.source_current(d.id,v.id)
            ORDER BY j.id LIMIT :limit FOR UPDATE OF j,d SKIP LOCKED
        ), queued AS (
            UPDATE cap_ai.ingestion_jobs j SET state='PENDING',attempts=0,publish_attempts=0,
                next_dispatch_at=clock_timestamp(),dispatched_at=NULL,error_code=NULL,
                lease_token=NULL,lease_until=NULL,delegation_hash=NULL
            FROM stale WHERE j.id=stale.id RETURNING j.version_id
        )
        UPDATE cap_ai.document_versions v SET status='PENDING',indexed_embedding_revision=NULL
        FROM queued WHERE v.id=queued.version_id RETURNING v.id
    """), {"rev": model.revision, "limit": limit}).all()
    return len(rows)


def publish_pending_jobs() -> int:
    from dxos_ai.worker import app

    with Session(engine()) as session, session.begin():
        reconcile_embedding_jobs(session)

    published = 0
    for _ in range(10):
        with Session(engine()) as session, session.begin():
            # The worker repeats eligibility under the model lock before claiming.
            row = session.execute(text("""
                SELECT id,version_id,publish_attempts,attempts FROM cap_ai.ingestion_jobs
                WHERE next_dispatch_at<=clock_timestamp() AND (
                    state='PENDING' OR (state='INDEXING' AND lease_until<=clock_timestamp())
                )
                ORDER BY next_dispatch_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            """)).one_or_none()
            if row is None:
                break
            _, wait_code = ingestion_eligibility(session, row.version_id)
            if wait_code is not None:
                defer_ingestion(session, row.id, row.version_id, wait_code)
                continue
            if row.publish_attempts >= MAX_PUBLISH_ATTEMPTS or row.attempts >= 3:
                session.execute(text("""
                    UPDATE cap_ai.ingestion_jobs SET state='FAILED',
                        error_code=CASE WHEN cap_ai.embedding_attempt_uncertain(id)
                            THEN 'MODEL_CALL_UNCERTAIN' ELSE 'INGESTION_DELIVERY_UNAVAILABLE' END,
                        lease_token=NULL,lease_until=NULL,delegation_hash=NULL WHERE id=:job
                """), {"job": row.id})
                session.execute(text("""
                    UPDATE cap_ai.document_versions SET status='FAILED' WHERE id=:ver
                """), {"ver": row.version_id})
                continue
            try:
                app.send_task("knowledge.ingest", args=[str(row.id)], retry=False)
            except Exception:
                accepted = False
            else:
                accepted = True
                published += 1
            wait = (
                BROKER_RECOVERY_SECONDS if accepted else 2 ** min(row.publish_attempts, 6)
            )
            session.execute(text("""
                UPDATE cap_ai.ingestion_jobs SET publish_attempts=publish_attempts+1,
                    next_dispatch_at=clock_timestamp() + make_interval(secs=>:wait),
                    dispatched_at=CASE WHEN :accepted THEN clock_timestamp() ELSE dispatched_at END
                WHERE id=:job
            """), {"job": row.id, "wait": wait, "accepted": accepted})
    return published


def poll_dispatch(stop: Event) -> None:
    while not stop.is_set():
        try:
            publish_pending_jobs()
        except Exception:
            logging.getLogger(__name__).warning("AI ingestion dispatch unavailable")
        stop.wait(2)
