# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Development-only clean rebuild of the derived knowledge index.

Alembic revision ``0013`` makes readiness require ``cap_ai.current_index_profile()``,
so chunks written by an older representation stay unavailable instead of silently
being misread. Rebuilding them is an explicit operator action, never part of an
ordinary upgrade: it deletes derived rows, so it runs with the migration database
identity in one fenced maintenance window.

Usage, from inside the AI deployment with the API, worker and dispatcher stopped::

    AI_MIGRATION_DATABASE_URL=postgres://<admin>@<host>/<db> \\
        python -m dxos_ai.knowledge.rebuild --confirm <db> --dry-run
    AI_MIGRATION_DATABASE_URL=postgres://<admin>@<host>/<db> \\
        python -m dxos_ai.knowledge.rebuild --confirm <db>

Prerequisites and limits are documented in ``docs/reference/rag/native-metadata.md``
and ``docs/tasks/administer/ai-models.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from dxos_ai.database import postgres_url

ALLOW_DESTRUCTIVE_ENV = "AI_ALLOW_DESTRUCTIVE_RESET"
DATABASE_URL_ENV = "AI_MIGRATION_DATABASE_URL"
# The metadata fence every model writer takes shared (``models.registry.model_lock``).
# The reset takes it exclusively inside each per-version transaction, so a worker that
# already claimed or is writing finishes before derived rows disappear, and a writer
# that starts afterwards waits for the version it targets to be reset.
MODEL_FENCE = "dxos.ai.models"
# Runtime logins must never perform a rebuild: they lack the delete privilege, and
# this check fails before a row is touched when one is used by mistake.
PROTECTED_ROLES = frozenset({
    "dxos_ai_api", "dxos_ai_worker", "dxos_ai_dispatcher", "dxos_ai_broker",
})

SCOPE = """
SELECT d.id AS document_id,v.id AS version_id,v.status,v.chunk_count,
    cap_ai.embedding_attempt_uncertain(j.id) AS uncertain
FROM cap_ai.documents d
JOIN cap_ai.document_versions v ON v.id=d.desired_version
LEFT JOIN cap_ai.ingestion_jobs j ON j.version_id=v.id
WHERE cap_ai.source_current(d.id,v.id)
ORDER BY d.id
"""


class ResetRefused(RuntimeError):
    """The reset guard rejected the target database, confirmation or identity."""


def _guard(session: Session, confirm: str) -> str:
    name = session.scalar(text("SELECT current_database()"))
    if not name:
        raise ResetRefused("Cannot determine the current database name")
    if not name.endswith("_test") and os.environ.get(ALLOW_DESTRUCTIVE_ENV) != "1":
        raise ResetRefused(
            f"Refusing to reset {name!r}: the database name does not end in '_test' "
            f"and {ALLOW_DESTRUCTIVE_ENV} is not 1"
        )
    if confirm != name:
        raise ResetRefused(
            f"Confirmation {confirm!r} does not match the current database {name!r}"
        )
    role = session.scalar(text("SELECT current_user"))
    if role in PROTECTED_ROLES:
        raise ResetRefused(
            f"Refusing to reset as runtime role {role!r}; use the migration identity"
        )
    return name


def _reset_version(session: Session, version_id, document_id) -> int:
    """Delete and requeue the derived index of one current version.

    Runs inside the caller's transaction. It first takes the model-metadata fence
    exclusively: every worker write path holds it shared for the duration of its
    transaction, so an in-flight claim or embedding write completes before any
    derived row is deleted and a later worker write waits for this reset to commit.
    The lock is requested before the deletes, which keeps a single lock order and
    cannot deadlock with the shared holders.

    Only derived rows are removed. The document, the version, originals, grants, the
    model registry, the model operation ledger, conversations and replay protection
    are untouched.
    """
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:fence))"), {
        "fence": MODEL_FENCE,
    })
    deleted = session.execute(text(
        "DELETE FROM cap_ai.document_chunks WHERE version_id=:ver"
    ), {"ver": version_id}).rowcount
    session.execute(text("""
        UPDATE cap_ai.document_versions
        SET chunk_count=NULL,indexed_embedding_revision=NULL,index_profile=NULL,
            figure_status=NULL,status='PENDING',
            summary=NULL,topics='[]'::jsonb,metadata_status='PENDING'
        WHERE id=:ver
    """), {"ver": version_id})
    # An original download resolves COALESCE(active_version,desired_version), so the
    # verified bytes stay reachable while the version is not active for search.
    # Only clear the pointer to the version being reset; a different active version
    # (for example an older READY generation) must stay searchable.
    session.execute(text("""
        UPDATE cap_ai.documents SET active_version=NULL WHERE id=:doc AND active_version=:ver
    """), {"doc": document_id, "ver": version_id})
    session.execute(text(
        "DELETE FROM cap_ai.ingestion_jobs WHERE version_id=:ver"
    ), {"ver": version_id})
    # A fresh job id puts every old ledger key (they are job-id scoped) out of reach,
    # so a previously uncertain or completed batch can never be replayed here.
    session.execute(text("""
        INSERT INTO cap_ai.ingestion_jobs(
            id,version_id,state,attempts,publish_attempts,next_dispatch_at,
            dispatched_at,lease_token,lease_until,delegation_hash,error_code,
            target_embedding_revision,embedding_attempt
        ) VALUES (
            :job,:ver,'PENDING',0,0,now(),NULL,NULL,NULL,NULL,NULL,NULL,0
        )
    """), {"job": uuid4(), "ver": version_id})
    return deleted


def reset_development_index(
    session: Session, *, confirm: str, accept_uncertain: bool = False,
    dry_run: bool = False,
) -> dict:
    """Rebuild the derived index of every current desired version in this database.

    Refuses a database whose name does not end in ``_test`` unless the operator sets
    ``AI_ALLOW_DESTRUCTIVE_RESET=1``, and always requires ``confirm`` to equal the
    database name. ``dry_run`` reports the scope and changes nothing. A version whose
    previous embedding attempt is unresolved stays blocked unless the caller accepts
    that uncertainty explicitly: it is never silently retried and its ledger is kept.

    ``session`` only supplies the bind: the reset reads the scope and commits every
    version in its own session/connection, so a transaction the caller still owns is
    neither committed nor rolled back here.
    """
    bind = session.get_bind()
    engine = bind.engine if isinstance(bind, Connection) else bind
    with Session(engine) as own:
        with own.begin():
            name = _guard(own, confirm)
            rows = [
                (row.document_id, row.version_id, row.uncertain)
                for row in own.execute(text(SCOPE))
            ]
        summary = {
            "database": name,
            "dry_run": dry_run,
            "documents": len({row[0] for row in rows}),
            "versions": len(rows),
            "reset_versions": [],
            "blocked_uncertain": [],
            "accepted_uncertain": [],
            "chunks_deleted": 0,
            "jobs_created": 0,
        }
        targets = []
        for document_id, version_id, uncertain in rows:
            if uncertain and not accept_uncertain:
                summary["blocked_uncertain"].append(str(version_id))
                continue
            if uncertain:
                summary["accepted_uncertain"].append(str(version_id))
            summary["reset_versions"].append(str(version_id))
            targets.append((document_id, version_id))
        if dry_run:
            with own.begin():
                summary["jobs_created"] = len(targets)
                summary["chunks_deleted"] = own.scalar(text("""
                    SELECT count(*) FROM cap_ai.document_chunks
                    WHERE version_id = ANY(CAST(:versions AS uuid[]))
                """), {"versions": [version for _, version in targets]}) or 0
            return summary
        # Each version gets its own transaction on this private session, so one
        # failure leaves the previous versions committed and the caller untouched.
        for document_id, version_id in targets:
            with own.begin():
                summary["chunks_deleted"] += _reset_version(
                    own, version_id, document_id,
                )
                summary["jobs_created"] += 1
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m dxos_ai.knowledge.rebuild",
        description="Development-only rebuild of the derived knowledge index.",
    )
    parser.add_argument(
        "--confirm", required=True, metavar="DATABASE",
        help="the exact current database name, as a deliberate confirmation",
    )
    parser.add_argument(
        "--accept-uncertain", action="store_true",
        help="also rebuild versions whose last embedding attempt is unresolved",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="report the scope without changing anything",
    )
    args = parser.parse_args(argv)
    dsn = os.environ.get(DATABASE_URL_ENV)
    if not dsn:
        parser.error(f"{DATABASE_URL_ENV} is required")
    engine = create_engine(postgres_url(dsn), hide_parameters=True)
    try:
        with Session(engine) as session:
            summary = reset_development_index(
                session, confirm=args.confirm, accept_uncertain=args.accept_uncertain,
                dry_run=args.dry_run,
            )
    except ResetRefused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 2
    finally:
        engine.dispose()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
