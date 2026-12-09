# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import logging
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.agent.compaction import SummaryUpdate, compact, select_compaction_prefix
from dxos_ai.agent.context import (
    RuntimeCapabilities,
    fits,
    generation_messages,
    load_capabilities,
    needs_compaction,
)
from dxos_ai.agent.graph import Turn, recover_turn, run_agent
from dxos_ai.agent.memory import (
    COMPLETED_ASSISTANT,
    Context,
    assemble_context,
    load_memory,
    memory_messages,
    pack_sources,
    readable_sources,
    usable,
)
from dxos_ai.agent.title import DEFAULT_TITLE, DEFAULT_TITLES, generate_conversation_title
from dxos_ai.agent.tool_history import pack_exchanges
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import Evidence, resolve_citation
from dxos_ai.models.gateway import ModelError, model_timeout
from dxos_ai.models.registry import Input, model_lock
from dxos_ai.security.identity import Actor, SessionDep, holds_role, subject

router = APIRouter(prefix="/api/cap/ai/conversations")
NO_CONVERSATION = "Conversation unavailable"
logger = logging.getLogger(__name__)


def agent_actor(request: Request, session: SessionDep) -> Actor:
    user, expires = subject(request)
    actor = Actor(user, None, expires)
    if not holds_role(session, actor):
        raise HTTPException(403, "Current account required")
    return actor


AgentActor = Annotated[Actor, Depends(agent_actor)]


class ConversationInput(Input):
    title: str = Field(default=DEFAULT_TITLE, min_length=1, max_length=160)


class TurnInput(Input):
    query: str = Field(min_length=1, max_length=3000)


def get_conversation(session: Session, actor: Actor, conversation_id: UUID, *, lock=False):
    suffix = "FOR UPDATE" if lock else ""
    row = session.execute(text(f"""
        SELECT title FROM cap_ai.conversations
        WHERE id=:id AND owner_id=:owner AND deleted_at IS NULL
        {suffix}
    """), {"id": conversation_id, "owner": actor.user_id}).one_or_none()
    if not row:
        raise HTTPException(404, NO_CONVERSATION)
    return row.title


@router.get("")
def list_conversations(actor: AgentActor, session: SessionDep, cursor: UUID | None = None) -> dict:
    rows = session.execute(text("""
        SELECT id,title,created_at FROM cap_ai.conversations
        WHERE owner_id=:owner AND deleted_at IS NULL
          AND (CAST(:cursor AS uuid) IS NULL OR id<:cursor)
        ORDER BY id DESC LIMIT 51
    """), {"owner": actor.user_id, "cursor": cursor}).mappings().all()
    return {
        "conversations": [dict(row) for row in rows[:50]],
        "next_cursor": rows[49]["id"] if len(rows) > 50 else None,
    }


@router.post("", status_code=201)
def create_conversation(body: ConversationInput, actor: AgentActor, session: SessionDep) -> dict:
    if not holds_role(session, actor, lock=True):
        raise HTTPException(403, "Current account required")
    row = session.execute(text("""
        INSERT INTO cap_ai.conversations(owner_id,title) VALUES (:actor,:title)
        RETURNING id,title,created_at
    """), {"actor": actor.user_id, "title": body.title}).mappings().one()
    session.commit()
    return dict(row)


@router.get("/{conversation_id}")
def transcript(
    conversation_id: UUID, actor: AgentActor, session: SessionDep, after_seq: int = 0,
) -> dict:
    rows = session.execute(text("""
        SELECT c.title,m.id,m.seq,m.role,m.status,m.content,m.response
        FROM cap_ai.conversations c
        LEFT JOIN LATERAL (
            SELECT id,seq,role,status,content,response FROM cap_ai.messages
            WHERE conversation_id=c.id AND seq>:seq ORDER BY seq LIMIT 51
        ) m ON true
        WHERE c.id=:id AND c.owner_id=:owner AND c.deleted_at IS NULL
        ORDER BY m.seq
    """), {"id": conversation_id, "owner": actor.user_id, "seq": after_seq}).mappings().all()
    if not rows:
        raise HTTPException(404, NO_CONVERSATION)
    return {
        "title": rows[0]["title"],
        "messages": [
            {key: value for key, value in row.items() if key != "title"}
            for row in rows[:50] if row["id"] is not None
        ],
        "next_after_seq": rows[49]["seq"] if len(rows) > 50 else None,
    }


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: UUID, actor: AgentActor, session: SessionDep,
) -> Response:
    changed = session.execute(text("""
        UPDATE cap_ai.conversations SET deleted_at=clock_timestamp(),
            summary='',summary_sources='[]',summarized_through_seq=0
        WHERE id=:id AND owner_id=:owner AND deleted_at IS NULL
    """), {"id": conversation_id, "owner": actor.user_id})
    if not changed.rowcount:
        raise HTTPException(404, NO_CONVERSATION)
    session.commit()
    return Response(status_code=204)


def _section_path(provenance: object) -> str | None:
    """Flatten a provenance section path defensively; bad shapes yield no path."""
    if not isinstance(provenance, dict):
        return None
    parts = provenance.get("section_path")
    if not isinstance(parts, (list, tuple)):
        return None
    path = " > ".join(
        part.strip() for part in parts if isinstance(part, str) and part.strip()
    )
    return path or None


def _provenance_pages(provenance: object) -> list[int]:
    """Return positive page numbers defensively; bad shapes yield no pages."""
    if not isinstance(provenance, dict):
        return []
    pages = provenance.get("pages")
    if not isinstance(pages, (list, tuple)):
        return []
    return [
        page for page in pages
        if isinstance(page, int) and not isinstance(page, bool) and page > 0
    ]


def _citation_payload(
    conversation_id: UUID, message_seq: int, citations: tuple[Evidence, ...],
) -> list[dict]:
    payload = []
    for item in citations:
        url = (
            f"/api/cap/ai/conversations/{conversation_id}/citations/{item.citation_id}"
            f"?document_id={item.document_id}&message_seq={message_seq}"
            f"&version_id={item.version_id}"
        )
        path = _section_path(item.provenance)
        payload.append({
            "id": str(item.citation_id), "document_id": str(item.document_id),
            "title": item.title, "snippet": item.text[:500],
            "pages": _provenance_pages(item.provenance),
            "url": url, "section_path": path,
        })
    return payload


def store_turn(
    session: Session, conversation_id: UUID, seq: int, result: Turn,
) -> dict:
    citations = _citation_payload(conversation_id, seq + 1, result.citations)
    payload = jsonable_encoder({
        "status": result.status, "answer": result.answer,
        "reason": result.reason, "citations": citations, "message_seq": seq + 1,
    })
    session.execute(text("""
        UPDATE cap_ai.messages SET status='RECEIVED',lease_until=NULL
        WHERE conversation_id=:id AND seq=:seq
    """), {"id": conversation_id, "seq": seq})
    session.execute(text("""
        INSERT INTO cap_ai.messages(
            conversation_id,seq,role,content,status,response,sources,tool_exchanges
        )
        VALUES (:id,:seq,'assistant',:content,:status,
            CAST(:response AS jsonb),CAST(:sources AS jsonb),CAST(:tools AS jsonb))
    """), {
        "id": conversation_id, "seq": seq + 1, "content": result.answer or "",
        "status": result.status, "response": json.dumps(payload),
        "sources": pack_sources(result.sources),
        "tools": pack_exchanges(result.tool_exchanges),
    })
    ledger_ids = [
        exchange.ledger_id for exchange in result.tool_exchanges
        if exchange.ledger_id is not None
    ]
    if ledger_ids:
        session.execute(text("""
            UPDATE cap_ai.tool_calls SET turn_seq=:seq
            WHERE conversation_id=:id AND id=ANY(:ids) AND turn_seq IS NULL
        """), {"id": conversation_id, "seq": seq + 1, "ids": ledger_ids})
    return payload


def save_summary(
    session: Session, actor: Actor, conversation_id: UUID, active_user_seq: int,
    update: SummaryUpdate,
) -> bool:
    """Compare and update rolling memory inside the caller's short transaction."""
    if not 0 <= update.expected_seq < update.through_seq < active_user_seq:
        return False
    if not update.summary.strip():
        return False
    args = {
        "id": conversation_id, "actor": actor.user_id, "role": actor.role,
        "active": active_user_seq, "expected": update.expected_seq, "through": update.through_seq,
        "summary": update.summary, "sources": pack_sources(update.sources),
    }
    locked = session.scalar(text("""
        SELECT id FROM cap_ai.conversations WHERE id=:id AND owner_id=:actor
          AND deleted_at IS NULL AND summarized_through_seq=:expected FOR UPDATE
    """), args)
    if locked is None:
        return False
    if update.sources:
        model_lock(session, shared=True)
        session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtext('dxos.operator.publication'))
        """))
    if not holds_role(session, actor, lock=True):
        return False
    if update.sources:
        # Ingestion locks the document before changing its active version or chunks.
        session.execute(text("""
            SELECT id FROM cap_ai.documents WHERE id=ANY(:ids) ORDER BY id FOR SHARE
        """), {"ids": list({source.document_id for source in update.sources})})
        session.execute(text("""
            SELECT id FROM cap_ai.document_versions WHERE id=ANY(:ids) ORDER BY id FOR SHARE
        """), {"ids": list({source.version_id for source in update.sources})})
        if not session.scalar(text("""
            SELECT cap_ai.lock_summary_reader_roles(:actor,:role,CAST(:sources AS jsonb))
        """), args):
            return False
    return session.scalar(text(f"""
        UPDATE cap_ai.conversations SET summary=:summary,summary_sources=CAST(:sources AS jsonb),
            summarized_through_seq=:through
        WHERE id=:id AND owner_id=:actor AND deleted_at IS NULL AND summarized_through_seq=:expected
          AND EXISTS (
              SELECT FROM cap_ai.messages WHERE conversation_id=:id AND seq=:active
                AND role='user' AND status='RUNNING' AND lease_until>clock_timestamp()
          )
          AND EXISTS (
              SELECT FROM cap_ai.messages a
              JOIN cap_ai.messages u ON u.conversation_id=a.conversation_id AND u.seq=a.seq-1
              WHERE a.conversation_id=:id AND a.seq=:through
                AND {COMPLETED_ASSISTANT}
                AND u.role='user' AND u.status='RECEIVED'
          )
        RETURNING true
    """), args) is True


def save_background_summary(
    session: Session, actor: Actor, conversation_id: UUID, update: SummaryUpdate,
) -> bool:
    """CAS a completed background compaction without requiring an active turn."""
    if update.expected_seq < 0 or update.through_seq <= update.expected_seq:
        return False
    if not update.summary.strip():
        return False
    args = {
        "id": conversation_id, "actor": actor.user_id, "role": actor.role,
        "expected": update.expected_seq, "through": update.through_seq,
        "summary": update.summary, "sources": pack_sources(update.sources),
    }
    locked = session.scalar(text("""
        SELECT id FROM cap_ai.conversations WHERE id=:id AND owner_id=:actor
          AND deleted_at IS NULL AND summarized_through_seq=:expected FOR UPDATE
    """), args)
    if locked is None:
        return False
    if update.sources:
        model_lock(session, shared=True)
        session.execute(text("""
            SELECT pg_advisory_xact_lock_shared(hashtext('dxos.operator.publication'))
        """))
    if not holds_role(session, actor, lock=True):
        return False
    if update.sources:
        session.execute(text("""
            SELECT id FROM cap_ai.documents WHERE id=ANY(:ids) ORDER BY id FOR SHARE
        """), {"ids": list({source.document_id for source in update.sources})})
        session.execute(text("""
            SELECT id FROM cap_ai.document_versions WHERE id=ANY(:ids) ORDER BY id FOR SHARE
        """), {"ids": list({source.version_id for source in update.sources})})
        if not session.scalar(text("""
            SELECT cap_ai.lock_summary_reader_roles(:actor,:role,CAST(:sources AS jsonb))
        """), args):
            return False
    return session.scalar(text(f"""
        UPDATE cap_ai.conversations SET summary=:summary,summary_sources=CAST(:sources AS jsonb),
            summarized_through_seq=:through
        WHERE id=:id AND owner_id=:actor AND deleted_at IS NULL
          AND summarized_through_seq=:expected
          AND EXISTS (
              SELECT FROM cap_ai.messages a
              JOIN cap_ai.messages u ON u.conversation_id=a.conversation_id AND u.seq=a.seq-1
              WHERE a.conversation_id=:id AND a.seq=:through
                AND {COMPLETED_ASSISTANT}
                AND u.role='user' AND u.status='RECEIVED'
          )
        RETURNING true
    """), args) is True


def lease_allows(session: Session, conversation_id: UUID, seq: int, seconds: float) -> bool:
    with session.begin():
        return session.scalar(text("""
            SELECT EXISTS (
                SELECT FROM cap_ai.messages m JOIN cap_ai.conversations c ON c.id=m.conversation_id
                WHERE c.id=:id AND c.deleted_at IS NULL AND m.seq=:seq AND m.status='RUNNING'
                  AND m.lease_until>clock_timestamp()+:seconds*interval '1 second'
            )
        """), {"id": conversation_id, "seq": seq, "seconds": seconds}) is True


def compact_conversation(actor: Actor, conversation_id: UUID) -> None:
    """Compact an eligible prefix after the response, guarded by a per-conversation lock."""
    lock_key = f"dxos.ai.compaction:{conversation_id}"
    try:
        with Session(engine()) as session:
            acquired = session.scalar(
                text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"),
                {"key": lock_key},
            )
            session.commit()
            if not acquired:
                return
            try:
                with session.begin():
                    capabilities = load_capabilities(session, actor)
                if not capabilities.memory_allowed:
                    return
                bounds = {
                    "limit": max(1, capabilities.budget.input_tokens // 32),
                    "max_chars": capabilities.budget.input_chars,
                }
                with session.begin():
                    query = session.scalar(text("""
                        SELECT content FROM cap_ai.messages
                        WHERE conversation_id=:id AND role='user'
                        ORDER BY seq DESC LIMIT 1
                    """), {"id": conversation_id}) or ""
                    before = session.scalar(text("""
                        SELECT COALESCE(max(seq),0)+1 FROM cap_ai.messages
                        WHERE conversation_id=:id
                    """), {"id": conversation_id})
                    newest = load_memory(
                        session, actor, conversation_id, before, newest=True, **bounds,
                    )
                pressure = newest.older_pairs_omitted or needs_compaction(
                    generation_messages(
                        capabilities, query,
                        memory_messages(newest.summary, newest.pairs),
                    ),
                    capabilities.tool_schemas, capabilities.budget,
                )
                if not pressure:
                    return
                with session.begin():
                    oldest = load_memory(session, actor, conversation_id, before, **bounds)
                prefix = select_compaction_prefix(oldest, query, capabilities)
                if not prefix:
                    return
                key = f"compact:{conversation_id}:{uuid4()}"
                try:
                    update = compact(actor, key, oldest, prefix, capabilities)
                except ModelError as error:
                    logger.warning("Conversation compaction stopped: %s", str(error))
                    return
                if update is None:
                    return
                with session.begin():
                    saved = save_background_summary(session, actor, conversation_id, update)
                    if not saved:
                        logger.warning(
                            "Background conversation summary rejected",
                            extra={
                                "conversation_id": str(conversation_id),
                                "expected_through_seq": update.expected_seq,
                                "through_seq": update.through_seq,
                            },
                        )
            finally:
                session.rollback()
                session.execute(
                    text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"),
                    {"key": lock_key},
                )
                session.commit()
    except Exception:
        logger.warning("Background conversation compaction failed", exc_info=True)


def prepare_context(
    session: Session, actor: Actor, conversation_id: UUID, active_user_seq: int, key: str,
    query: str, capabilities: RuntimeCapabilities,
) -> tuple[Context, bool]:
    """Return the fitted context and whether background compaction is warranted."""
    if not capabilities.memory_allowed:
        return Context(), False
    budget = capabilities.budget
    tools = capabilities.tool_schemas
    if not fits(generation_messages(capabilities, query), tools, budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")
    # Each pair adds at least two messages' worth of framing to the token estimate.
    bounds = {"limit": max(1, budget.input_tokens // 32), "max_chars": budget.input_chars}
    with session.begin():
        newest = load_memory(
            session, actor, conversation_id, active_user_seq, newest=True, **bounds,
        )
    pressure = newest.older_pairs_omitted or needs_compaction(
        generation_messages(capabilities, query, memory_messages(newest.summary, newest.pairs)),
        tools, budget,
    )
    return assemble_context(newest, query, capabilities), pressure


def reply(
    session: Session, actor: Actor, conversation_id: UUID, client_turn_id: UUID, query: str,
    *, background_tasks: BackgroundTasks | None = None,
) -> dict:
    original_title = get_conversation(session, actor, conversation_id, lock=True)
    args = {"id": conversation_id, "key": client_turn_id, "query": query}
    pending = session.execute(text("""
        SELECT seq,lease_until<=clock_timestamp() AS expired FROM cap_ai.messages
        WHERE conversation_id=:id AND status='RUNNING'
    """), args).one_or_none()
    if pending is not None and pending.expired:
        store_turn(session, conversation_id, pending.seq, Turn(
            "UNAVAILABLE", reason="MODEL_CALL_UNCERTAIN",
        ))
        pending = None
    previous = session.execute(text("""
        SELECT u.content,a.response,a.sources FROM cap_ai.messages u
        LEFT JOIN cap_ai.messages a ON a.conversation_id=u.conversation_id AND a.seq=u.seq+1
        WHERE u.conversation_id=:id AND u.client_turn_id=:key
    """), args).one_or_none()
    if previous is not None:
        if previous.content != query:
            raise HTTPException(409, "Turn identity already used")
        if previous.response is None:
            raise HTTPException(409, "Turn is pending")
        payload = previous.response
        sources = (
            readable_sources(session, actor, previous.sources)
            if holds_role(session, actor, lock=True) else None
        )
        if (
            sources is None
            or not isinstance(payload, dict)
            or (not sources and (payload.get("mode") == "GROUNDED" or payload.get("citations")))
        ):
            payload = {
                "status": "UNAVAILABLE", "answer": None,
                "citations": [], "reason": "AUTHORIZATION_CHANGED",
            }
        session.commit()
        return payload
    if pending is not None:
        raise HTTPException(409, "Turn is pending")

    seq = session.scalar(text("""
        INSERT INTO cap_ai.messages(
            conversation_id,seq,role,content,status,client_turn_id,lease_until
        )
        SELECT :id,COALESCE(max(seq),0)+1,'user',:query,'RUNNING',:key,
            clock_timestamp()+interval '200 seconds'
        FROM cap_ai.messages WHERE conversation_id=:id RETURNING seq
    """), args)
    session.commit()

    key = f"turn:{conversation_id}:{client_turn_id}"

    def require_time():
        if not lease_allows(session, conversation_id, seq, model_timeout()):
            raise ModelError("MODEL_UNAVAILABLE")

    try:
        capabilities = None
        pending_compaction = False
        with session.begin():
            capabilities = load_capabilities(session, actor)
        try:
            context, pending_compaction = prepare_context(
                session, actor, conversation_id, seq, key, query, capabilities,
            )
        except ModelError as error:
            if str(error) != "MODEL_PROCESSING_DENIED":
                raise
            result = recover_turn(actor, key, query, capabilities, require_time)
        else:
            result = run_agent(
                actor, key, query, context, capabilities=capabilities,
                require_time=require_time, conversation_id=conversation_id,
            )
    except ModelError as error:
        result = Turn("UNAVAILABLE", reason=str(error))
    except Exception:
        result = Turn("UNAVAILABLE", reason="ASSISTANT_UNAVAILABLE")

    title = get_conversation(session, actor, conversation_id, lock=True)
    active = session.scalar(text("""
        SELECT status='RUNNING' AND lease_until>clock_timestamp()
        FROM cap_ai.messages WHERE conversation_id=:id AND seq=:seq
    """), {"id": conversation_id, "seq": seq})
    if not active:
        raise HTTPException(409, "Turn has expired")
    if not holds_role(session, actor, lock=True) or not usable(session, actor, result.sources):
        result = Turn("UNAVAILABLE", reason="AUTHORIZATION_CHANGED")
    payload = store_turn(session, conversation_id, seq, result)
    session.commit()
    if (
        background_tasks is not None
        and pending_compaction
        and capabilities is not None
        and capabilities.memory_allowed
        and result.status == "ANSWERED"
    ):
        try:
            background_tasks.add_task(compact_conversation, actor, conversation_id)
        except Exception:
            logger.warning("Compaction task could not be scheduled")
    if (
        background_tasks is not None
        and seq == 1
        and original_title in DEFAULT_TITLES
        and title in DEFAULT_TITLES
        and result.status == "ANSWERED"
    ):
        try:
            background_tasks.add_task(
                generate_conversation_title, actor, conversation_id, query,
                capabilities.budget.model_revision,
            )
        except Exception:
            logger.warning("Conversation title task could not be scheduled")
    return payload


@router.post("/{conversation_id}/messages")
def send(
    conversation_id: UUID, body: TurnInput, request: Request,
    actor: AgentActor, session: SessionDep, background_tasks: BackgroundTasks,
) -> dict:
    keys = request.headers.getlist("idempotency-key")
    try:
        if len(keys) != 1:
            raise ValueError
        key = UUID(keys[0])
    except ValueError:
        raise HTTPException(422, "A client turn ID is required") from None
    return reply(
        session, actor, conversation_id, key, body.query, background_tasks=background_tasks,
    )


@router.get("/{conversation_id}/citations/{citation_id}")
def preview(
    conversation_id: UUID, citation_id: UUID, document_id: UUID, version_id: UUID,
    message_seq: int, actor: AgentActor, session: SessionDep,
) -> dict:
    payload = session.scalar(text("""
        SELECT m.response FROM cap_ai.messages m
        JOIN cap_ai.conversations c ON c.id=m.conversation_id
        WHERE c.id=:id AND c.owner_id=:owner AND c.deleted_at IS NULL AND m.seq=:seq
    """), {"id": conversation_id, "owner": actor.user_id, "seq": message_seq})
    citations = payload.get("citations", []) if payload else []
    if not any(row["id"] == str(citation_id) for row in citations):
        raise HTTPException(404, "Citation unavailable")
    item = resolve_citation(
        session, actor, citation_id, document_id=document_id, version_id=version_id,
    )
    if item is None:
        raise HTTPException(404, "Citation unavailable")
    # The original is served per role; name one this account can read it with.
    read_role = session.scalar(text("SELECT cap_ai.source_read_role(:actor,:doc,:ver)"), {
        "actor": actor.user_id, "doc": item.document_id, "ver": item.version_id,
    })
    return item.hit() | {"read_role": read_role}
