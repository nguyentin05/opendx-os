# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from uuid import UUID

from langchain_core.tools import BaseTool
from sqlalchemy.orm import Session

from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import EmbeddingResult
from dxos_ai.models.registry import ModelBinding
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import SourceRef


@dataclass(frozen=True)
class ToolItem:
    """One model-visible tool result item plus its trusted server-side metadata."""

    content: dict
    sources: tuple[SourceRef, ...] = ()
    citation: Evidence | None = None


@dataclass(frozen=True)
class ToolObservation:
    """A completed tool call and the trusted items it produced."""

    call: dict
    items: tuple[ToolItem, ...]
    error: dict | None = None
    ledger_id: UUID | None = None
    content: str | None = None


@dataclass(frozen=True)
class AgentToolContext:
    """Server-owned values injected into tools through LangGraph runtime context."""

    actor: Actor
    key: str
    revision: UUID
    require_time: Callable[[], None]
    tool_retrieval_limit: int
    # One turn's pre-retrieval embeddings, keyed by the stripped query, with the
    # sources they were produced under. Never persisted or reused across turns.
    query_embeddings: dict[str, tuple[EmbeddingResult, frozenset[SourceRef]]] = field(
        default_factory=dict,
    )


@dataclass(frozen=True)
class ToolAvailability:
    """Trusted state passed to a tool's availability predicate."""

    session: Session
    actor: Actor
    model: ModelBinding


@dataclass(frozen=True)
class ToolRegistration:
    """One tool with its declarative availability and ledger metadata."""

    tool: BaseTool
    available: Callable[[ToolAvailability], bool]
    requires_knowledge: bool = False
    ledger_version: str | None = None
    normalize_args: Callable[[dict, AgentToolContext], dict] | None = None
    result_refs: Callable[[tuple[ToolItem, ...]], list[dict] | None] | None = None
    rehydrate: (
        Callable[[Session, Actor, list[dict]], tuple[ToolItem, ...] | None] | None
    ) = None
    content_when_empty: bool = False


def resolve_tools(
    availability: ToolAvailability,
    registrations: Iterable[ToolRegistration] | None = None,
) -> tuple[ToolRegistration, ...]:
    source = registered_tools() if registrations is None else registrations
    return tuple(
        registration for registration in source if registration.available(availability)
    )


def registered_tools() -> tuple[ToolRegistration, ...]:
    # Imported lazily so the knowledge module can import this package during its own load.
    from dxos_ai.agent.tools.knowledge import knowledge_registration

    return (knowledge_registration,)
