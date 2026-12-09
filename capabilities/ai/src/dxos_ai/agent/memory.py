# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.agent.context import RuntimeCapabilities, fits, generation_messages
from dxos_ai.agent.tool_history import ToolExchange, provider_messages, unpack_exchanges
from dxos_ai.knowledge.access import can_read
from dxos_ai.security.identity import Actor, holds_role
from dxos_ai.security.processing import SourceRef

# Only historical rows use mode. A grounded legacy response needs recorded provenance.
COMPLETED_ASSISTANT = """
    a.role='assistant' AND a.status='ANSWERED' AND a.content ~ '[^[:space:]]'
    AND jsonb_typeof(a.sources)='array'
    AND (
        a.sources<>'[]'::jsonb OR a.response->'citations' IS NULL
        OR a.response->'citations' IN ('[]'::jsonb, 'null'::jsonb)
    )
    AND CASE WHEN a.response ? 'mode' THEN
        a.response->>'mode'='GENERAL'
        OR (a.response->>'mode'='GROUNDED' AND a.sources<>'[]'::jsonb)
    ELSE
        a.response->>'status'='ANSWERED'
        AND jsonb_typeof(a.response->'answer')='string'
        AND a.response->>'answer'=a.content
    END
"""

NO_ANSWER = "[không có câu trả lời: {code}]"
SAFE_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
# A stored answer keeps its normalized citation links for the UI. Replayed to the model
# they teach it to copy chunk UUIDs instead of writing [S1] refs for the new evidence.
CITATION_LINK = re.compile(r"[ \t]?\[[^\]\n]*\]\(#cite-[0-9a-fA-F-]{36}\)")


@dataclass(frozen=True)
class MemoryPair:
    assistant_seq: int
    question: str
    answer: str
    sources: tuple[SourceRef, ...]
    tools: tuple[ToolExchange, ...] = ()
    completed: bool = True


@dataclass(frozen=True)
class Context:
    summary: str = ""
    summary_sources: tuple[SourceRef, ...] = ()
    pairs: tuple[MemoryPair, ...] = ()

    @property
    def messages(self) -> list[dict]:
        return memory_messages(self.summary, self.pairs)

    @property
    def sources(self) -> tuple[SourceRef, ...]:
        return tuple(dict.fromkeys((
            *self.summary_sources, *(source for pair in self.pairs for source in pair.sources),
        )))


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


def readable_sources(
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
        messages.append({"role": "user", "content": pair.question})
        messages.extend(provider_messages(pair.tools))
        messages.append({"role": "assistant", "content": CITATION_LINK.sub("", pair.answer)})
    return messages


def failed_answer(response: object, status: object) -> str:
    """A safe placeholder that preserves continuity without exposing failed output."""
    reason = response.get("reason") if isinstance(response, dict) else None
    for candidate in (reason, status):
        if isinstance(candidate, str) and SAFE_CODE.fullmatch(candidate):
            return NO_ANSWER.format(code=candidate)
    return NO_ANSWER.format(code="UNAVAILABLE")


def records_grounding(response: object) -> bool:
    if not isinstance(response, dict):
        return False
    return bool(response.get("citations")) or response.get("mode") == "GROUNDED"


def _is_completed_assistant(
    row: object, content: object, row_sources: tuple[SourceRef, ...],
) -> bool:
    """Mirror COMPLETED_ASSISTANT so MemoryPair.completed matches the SQL save gate."""
    if row.status != "ANSWERED" or not isinstance(content, str) or not content.strip():
        return False
    response = row.response
    if not isinstance(response, dict):
        return False
    citations = response.get("citations")
    if not row_sources and citations not in (None, []):
        return False
    if "mode" in response:
        mode = response.get("mode")
        return mode == "GENERAL" or (mode == "GROUNDED" and bool(row_sources))
    return (
        response.get("status") == "ANSWERED"
        and isinstance(response.get("answer"), str)
        and response.get("answer") == content
    )


def pair_from_row(session: Session, actor: Actor, row: object) -> MemoryPair | None:
    exchanges = unpack_exchanges(row.tool_exchanges)
    if exchanges is None:
        return None
    sources = readable_sources(session, actor, row.sources)
    if sources is None:
        return None
    if not all(usable(session, actor, exchange.sources) for exchange in exchanges):
        return None
    content = row.answer
    if isinstance(content, str) and content.strip():
        # A grounded reply may only be replayed while its recorded provenance is readable.
        if records_grounding(row.response) and not sources:
            return None
        answer = content
    else:
        answer = failed_answer(row.response, row.status)
    return MemoryPair(
        row.assistant_seq, row.question, answer,
        tuple(dict.fromkeys((
            *sources, *(source for exchange in exchanges for source in exchange.sources),
        ))),
        exchanges,
        completed=_is_completed_assistant(row, content, sources),
    )


def load_memory(
    session: Session, actor: Actor, conversation_id: UUID, before_seq: int, *,
    limit: int | None = None, newest: bool = False, max_chars: int | None = None,
) -> MemorySnapshot:
    """Read a strict oldest prefix or as many newest whole turns as the caps allow."""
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
        refs = readable_sources(session, actor, saved.summary_sources)
    summary, summary_sources = (saved.summary, refs) if refs is not None else ("", ())
    pairs: list[MemoryPair] = []
    total_chars = 0
    omitted = False
    boundary = before_seq if newest else cursor
    direction, comparison = ("DESC", "<") if newest else ("ASC", ">")
    page_size = 32
    # Allow an extra page for unusable pairs without scanning an unbounded prefix.
    pages_left = (limit + page_size - 1) // page_size + 1 if limit is not None else None
    query = text(f"""
        SELECT a.seq AS assistant_seq,a.status,a.content AS answer,a.sources,a.response,
            a.tool_exchanges,u.content AS question
        FROM cap_ai.messages a
        JOIN cap_ai.messages u ON u.conversation_id=a.conversation_id AND u.seq=a.seq-1
        JOIN cap_ai.conversations c ON c.id=a.conversation_id
        WHERE a.conversation_id=:id AND c.owner_id=:actor AND c.deleted_at IS NULL
          AND a.seq>:cursor AND a.seq<:before AND a.seq{comparison}:boundary
          AND u.role='user' AND a.role='assistant'
        ORDER BY a.seq {direction} LIMIT :page_size
    """)
    while True:
        if pages_left == 0:
            omitted = True
            break
        rows = session.execute(
            query, args | {"cursor": cursor, "boundary": boundary, "page_size": page_size},
        ).all()
        if not rows:
            break
        if pages_left is not None:
            pages_left -= 1
        boundary = rows[-1].assistant_seq
        for row in rows:
            pair = pair_from_row(session, actor, row)
            if pair is None:
                continue
            if limit is not None and len(pairs) >= limit:
                omitted = True
                break
            chars = len(row.question) + len(pair.answer) + sum(
                exchange.size for exchange in pair.tools
            )
            if max_chars is not None and total_chars + chars > max_chars:
                omitted = True
                if newest:
                    continue
                break
            total_chars += chars
            pairs.append(pair)
        else:
            if len(rows) < page_size:
                break
            continue
        break
    if newest:
        pairs.reverse()
    return MemorySnapshot(
        summary, summary_sources, cursor, tuple(pairs),
        older_pairs_omitted=newest and omitted, newer_pairs_omitted=not newest and omitted,
    )


def fit_memory(
    context: Context, capabilities: RuntimeCapabilities, query: str,
    observations: Sequence[dict], tools: list[dict] | None,
) -> Context:
    budget = capabilities.budget
    messages = generation_messages(capabilities, query, context.messages, observations)
    if fits(messages, tools, budget):
        return context
    pairs = ()
    # Each candidate adds one whole turn, so a tool call is never split from its result.
    for pair in reversed(context.pairs):
        candidate = (pair, *pairs)
        messages = generation_messages(
            capabilities, query, memory_messages("", candidate), observations,
        )
        if fits(messages, tools, budget):
            pairs = candidate
    if context.summary and fits(
        generation_messages(
            capabilities, query, memory_messages(context.summary, pairs), observations,
        ),
        tools, budget,
    ):
        return Context(context.summary, context.summary_sources, pairs)
    return Context(pairs=pairs)


def assemble_context(
    snapshot: MemorySnapshot, query: str, capabilities: RuntimeCapabilities,
) -> Context:
    return fit_memory(
        Context(snapshot.summary, snapshot.summary_sources, snapshot.pairs),
        capabilities, query, (), capabilities.tool_schemas,
    )
