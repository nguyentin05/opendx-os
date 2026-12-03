# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from dxos_ai.knowledge.retrieval import Evidence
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


@dataclass(frozen=True)
class AgentToolContext:
    """Server-owned values injected into tools through LangGraph runtime context."""

    actor: Actor
    key: str
    revision: UUID
    require_time: Callable[[], None]
