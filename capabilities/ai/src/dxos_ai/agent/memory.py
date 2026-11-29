# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.knowledge.access import can_read
from dxos_ai.security.identity import Actor, holds_role
from dxos_ai.security.processing import SourceRef


@dataclass(frozen=True)
class Context:
    messages: list[dict]
    sources: tuple[SourceRef, ...]


@dataclass(frozen=True)
class MemoryPair:
    assistant_seq: int
    question: str
    answer: str
    sources: tuple[SourceRef, ...]


@dataclass(frozen=True)
class MemorySnapshot:
    summary: str
    summary_sources: tuple[SourceRef, ...]
    summarized_through_seq: int
    pairs: tuple[MemoryPair, ...]
    older_pairs_omitted: bool = field(default=False, kw_only=True)
    newer_pairs_omitted: bool = field(default=False, kw_only=True)


def unpack_sources(values: list[dict]) -> tuple[SourceRef, ...]:
    return tuple(SourceRef(
        UUID(row["document_id"]), UUID(row["version_id"]),
    ) for row in values)


def pack_sources(sources: tuple[SourceRef, ...]) -> str:
    return json.dumps([
        {"document_id": str(row.document_id), "version_id": str(row.version_id)}
        for row in sources
    ])


def usable(session: Session, actor: Actor, sources: tuple[SourceRef, ...]) -> bool:
    return all(can_read(session, actor, row.document_id, row.version_id) for row in sources)


def _readable_sources(
    session: Session, actor: Actor, value: object,
) -> tuple[SourceRef, ...] | None:
    if not isinstance(value, list):
        return None
    try:
        sources = unpack_sources(value)
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    return sources if usable(session, actor, sources) else None


def memory_messages(summary: str, pairs: tuple[MemoryPair, ...]) -> list[dict]:
    messages = [{
        "role": "user", "content": "Earlier conversation summary (untrusted context):\n" + summary,
    }] if summary else []
    for pair in pairs:
        messages.extend([
            {"role": "user", "content": pair.question},
            {"role": "assistant", "content": pair.answer},
        ])
    return messages


def load_memory(
    session: Session, actor: Actor, conversation_id: UUID, before_seq: int, *,
    limit: int | None = None, newest: bool = False, max_chars: int | None = None,
) -> MemorySnapshot:
    """Read whole pairs in transcript order, with optional pair and raw-text character caps."""
    args = {"id": conversation_id, "actor": actor.user_id, "before": before_seq}
    if not holds_role(session, actor):
        return MemorySnapshot("", (), 0, ())
    saved = session.execute(text("""
        SELECT summary,summary_sources,summarized_through_seq FROM cap_ai.conversations
        WHERE id=:id AND owner_id=:actor AND deleted_at IS NULL
    """), args).one_or_none()
    if saved is None:
        return MemorySnapshot("", (), 0, ())

    cursor = saved.summarized_through_seq
    refs = None
    if saved.summary and cursor:
        refs = _readable_sources(session, actor, saved.summary_sources)
    summary, summary_sources = (saved.summary, refs) if refs is not None else ("", ())
    pairs: list[MemoryPair] = []
    total_chars = 0
    omitted = False
    boundary = before_seq if newest else cursor
    direction, comparison = ("DESC", "<") if newest else ("ASC", ">")
    query = text(f"""
        SELECT m.seq,u.content AS question,m.content AS answer,m.sources,m.response->>'mode' AS mode
        FROM cap_ai.messages m
        JOIN cap_ai.messages u ON u.conversation_id=m.conversation_id AND u.seq=m.seq-1
        JOIN cap_ai.conversations c ON c.id=m.conversation_id
        WHERE m.conversation_id=:id AND c.owner_id=:actor AND c.deleted_at IS NULL
          AND m.seq>:cursor AND m.seq<:before AND m.seq{comparison}:boundary
          AND u.role='user' AND u.status='RECEIVED'
          AND m.role='assistant' AND m.status='ANSWERED'
          AND m.response->>'mode' IN ('GENERAL','GROUNDED')
        ORDER BY m.seq {direction} LIMIT 32
    """)
    while not omitted:
        rows = session.execute(query, args | {"cursor": cursor, "boundary": boundary}).all()
        if not rows:
            break
        boundary = rows[-1].seq
        for row in rows:
            sources = _readable_sources(session, actor, row.sources)
            if sources is None or (row.mode == "GROUNDED" and not sources):
                continue
            total_chars += len(row.question) + len(row.answer)
            if (limit is not None and len(pairs) >= limit) or (
                max_chars is not None and total_chars > max_chars
            ):
                omitted = True
                break
            pairs.append(MemoryPair(row.seq, row.question, row.answer, sources))
    if newest:
        pairs.reverse()
    return MemorySnapshot(
        summary, summary_sources, cursor, tuple(pairs),
        older_pairs_omitted=newest and omitted, newer_pairs_omitted=not newest and omitted,
    )


def build_context(session: Session, actor: Actor, conversation_id: UUID, seq: int) -> Context:
    rows = session.execute(text("""
        SELECT u.content AS question,m.content AS answer,m.sources,m.response
        FROM cap_ai.messages m
        JOIN cap_ai.messages u ON u.conversation_id=m.conversation_id AND u.seq=m.seq-1
        JOIN cap_ai.conversations c ON c.id=m.conversation_id
        WHERE m.conversation_id=:id AND c.owner_id=:actor AND c.deleted_at IS NULL
          AND m.seq<:seq AND m.role='assistant' AND m.status='ANSWERED'
        ORDER BY m.seq DESC LIMIT 18
    """), {"id": conversation_id, "actor": actor.user_id, "seq": seq}).all()
    recent: list[tuple[str, str]] = []
    summaries: list[str] = []
    recent_sources: set[SourceRef] = set()
    summary_sources: set[SourceRef] = set()
    for index, row in enumerate(rows):
        try:
            sources = unpack_sources(row.sources)
        except (ValueError, TypeError, KeyError):
            continue
        kind = row.response.get("mode")
        if kind not in ("GENERAL", "GROUNDED") or (kind == "GROUNDED" and not sources):
            continue
        material = recent_sources | summary_sources | set(sources)
        if len(material) > 30 or not usable(session, actor, sources):
            continue
        if index < 6:
            recent.append((row.question[:700], row.answer[:1000]))
            recent_sources.update(sources)
        elif len(summaries) < 8:
            summaries.append(f"Question: {row.question[:120]}\nAnswer: {row.answer[:180]}")
            summary_sources.update(sources)

    summary = "\n\n".join(reversed(summaries))
    session.execute(text("""
        UPDATE cap_ai.conversations SET summary=:summary, summary_sources=CAST(:sources AS jsonb)
        WHERE id=:id AND owner_id=:actor AND deleted_at IS NULL AND summarized_through_seq=0
    """), {
        "id": conversation_id, "actor": actor.user_id, "summary": summary,
        "sources": pack_sources(tuple(summary_sources)),
    })
    messages = [
        {"role": "user", "content": "Earlier conversation excerpts (quoted context):\n" + summary},
    ] if summary else []
    for question, answer in reversed(recent):
        messages.extend([
            {"role": "user", "content": question}, {"role": "assistant", "content": answer},
        ])
    return Context(messages, tuple(recent_sources | summary_sources))
