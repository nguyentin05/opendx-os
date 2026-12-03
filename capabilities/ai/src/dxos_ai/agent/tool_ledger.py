# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.agent.tools import ToolItem, ToolRegistration
from dxos_ai.security.identity import Actor

LEDGER_TTL_SECONDS = 3600


def args_hash(normalized_args: dict) -> str:
    serialized = json.dumps(
        normalized_args, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return sha256(serialized.encode("utf-8")).hexdigest()


def lookup(
    session: Session, actor: Actor, conversation_id: UUID,
    registration: ToolRegistration, normalized_args: dict,
) -> tuple[UUID, tuple[ToolItem, ...]] | None:
    """Reuse one exact-match ledger entry after live revalidation."""
    if registration.ledger_version is None or registration.rehydrate is None:
        return None
    row = session.execute(text("""
        SELECT id, result_refs FROM cap_ai.tool_calls
        WHERE conversation_id=:conversation AND tool_name=:tool
          AND args_hash=:hash AND tool_version=:version
          AND status='SUCCEEDED' AND expires_at > clock_timestamp()
        ORDER BY created_at DESC LIMIT 1
    """), {
        "conversation": conversation_id, "tool": registration.tool.name,
        "hash": args_hash(normalized_args), "version": registration.ledger_version,
    }).mappings().one_or_none()
    if row is None or not isinstance(row["result_refs"], list):
        return None
    items = registration.rehydrate(session, actor, row["result_refs"])
    if items is None:
        return None
    return row["id"], items


def record(
    session: Session, conversation_id: UUID, tool_call_id: str,
    registration: ToolRegistration, normalized_args: dict, items: tuple[ToolItem, ...],
) -> UUID | None:
    """Persist metadata for one successful live execution."""
    if registration.ledger_version is None or registration.result_refs is None:
        return None
    refs = registration.result_refs(items)
    if refs is None:
        return None
    sources = tuple(dict.fromkeys(
        source for item in items for source in item.sources
    ))
    source_ids = [
        {"document_id": str(source.document_id), "version_id": str(source.version_id)}
        for source in sources
    ]
    return session.scalar(text("""
        INSERT INTO cap_ai.tool_calls(
            conversation_id, tool_call_id, tool_name, tool_version,
            normalized_args, args_hash, result_refs, source_ids, status, expires_at
        ) VALUES (
            :conversation, :call_id, :tool, :version,
            CAST(:args AS jsonb), :hash, CAST(:refs AS jsonb), CAST(:sources AS jsonb),
            'SUCCEEDED', clock_timestamp() + make_interval(secs => :ttl)
        ) RETURNING id
    """), {
        "conversation": conversation_id, "call_id": tool_call_id,
        "tool": registration.tool.name, "version": registration.ledger_version,
        "args": json.dumps(normalized_args, ensure_ascii=False),
        "hash": args_hash(normalized_args),
        "refs": json.dumps(refs, ensure_ascii=False),
        "sources": json.dumps(source_ids, ensure_ascii=False),
        "ttl": LEDGER_TTL_SECONDS,
    })
