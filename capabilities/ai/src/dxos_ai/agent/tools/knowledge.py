# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from typing import Any
from uuid import UUID

from langchain_core.tools import ToolException, tool
from langgraph.prebuilt import ToolRuntime
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)
from sqlalchemy.orm import Session

from dxos_ai.agent.tools import AgentToolContext, ToolAvailability, ToolItem, ToolRegistration
from dxos_ai.database import engine
from dxos_ai.knowledge.access import can_read
from dxos_ai.knowledge.catalog import (
    KnowledgeCatalog,
    build_knowledge_catalog,
    parse_scope_id,
)
from dxos_ai.knowledge.retrieval import Scope, resolve_citation, search_knowledge
from dxos_ai.models.gateway import EmbeddingResult, ModelError
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    ModelPurpose,
    binding,
    model_lock,
    read_assistant_settings,
)
from dxos_ai.security.identity import Actor, holds_role
from dxos_ai.security.processing import SourceRef, knowledge_available


class SearchKnowledgeArgs(BaseModel):
    """Strict model-facing arguments for the knowledge search tool."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        json_schema_extra={"additionalProperties": False},
    )

    query: str = Field(min_length=1, max_length=500)
    scopes: list[str] = Field(max_length=32)

    @field_validator("query")
    @classmethod
    def nonblank_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


def _wire_schema() -> dict:
    """Return the provider schema without server-side defaults or runtime fields."""
    return SearchKnowledgeArgs.model_json_schema()


# LangChain validates an injected `runtime` argument against a Pydantic
# args_schema, so use the strict model's JSON schema on the wire. Collect the
# model arguments in **kwargs and validate them explicitly; this also rejects
# extra keys through the model instead of Python argument binding.
@tool(
    "search_knowledge",
    args_schema=_wire_schema(),
    response_format="content_and_artifact",
)
def knowledge_tool(
    runtime: ToolRuntime[AgentToolContext, Any],
    **kwargs: Any,
) -> tuple[str, tuple[ToolItem, ...]]:
    """
    Search current organizational knowledge that the current caller may read.

    Use this tool when the answer depends on internal documents, records, procedures, policies,
    or the caller's personal library. Do not use it for general knowledge or for actions that
    another tool handles.

    Search query: provide a concise, specific query of 1-500 characters. Use the key terms from
    the request rather than a full conversation or instructions.

    Scope:
    - Pass one or more scope IDs from the knowledge catalog in the system prompt.
    - "personal" selects the caller's personal library.
    - "app_<application_id>" selects one application's knowledge.
    - Never invent a scope ID. If no scope is listed, do not call this tool.

    Results identify their scope and document title before the matching passage, with an opaque
    citation ID. Cite those IDs only when the passage supports the answer.

    An empty result names the scopes searched and the authorized scopes left untried. It does
    not prove that the requested information does not exist. Try a different query or an
    untried scope before concluding that evidence is unavailable.
    """
    args = SearchKnowledgeArgs.model_validate(kwargs)

    try:
        context = runtime.context
        state = runtime.state
        sources: tuple[SourceRef, ...] = tuple(state.get("sources", ()))
        calls = len(state.get("observations", ()))

        context.require_time()
        with Session(engine()) as session:
            model_lock(session, shared=True)
            if not holds_role(session, context.actor, lock=True):
                raise ModelError("MODEL_PROCESSING_DENIED")
            try:
                read_assistant_settings(session)
            except AssistantConfigurationError:
                raise ModelError("ASSISTANT_UNAVAILABLE") from None
            model = binding(session, ModelPurpose.LLM)
            if model is None or model.revision != context.revision:
                raise ModelError("MODEL_UNAVAILABLE")
            if not knowledge_available(session, model):
                raise ModelError("MODEL_PROCESSING_DENIED")
            catalog = build_knowledge_catalog(session, context.actor)

        requested = sorted(set(args.scopes))
        if not requested or not set(requested) <= set(catalog.valid_scopes):
            raise ToolException(scope_rejection(catalog, requested))
        search_scopes = tuple(
            Scope(kind=kind, app_id=app_id)
            for kind, app_id in (parse_scope_id(scope_id) for scope_id in requested)
        )
        precomputed = cached_query_embedding(
            context.query_embeddings, args.query, sources,
        )

        rows = search_knowledge(
            context.actor,
            args.query,
            scopes=search_scopes,
            operation_key=f"{context.key}:search:{calls}",
            limit=context.tool_retrieval_limit,
            sources=sources,
            strict_model_errors=True,
            before_model_call=context.require_time,
            precomputed_embedding=precomputed,
        )
    except ValidationError as error:
        # Argument errors are handled above; a validation error from trusted
        # state, capabilities or retrieval is an internal result error.
        raise RuntimeError("INVALID_TOOL_RESULT") from error

    if not rows:
        unsearched = [
            scope for scope in catalog.valid_scopes if scope not in set(requested)
        ]
        return empty_result(requested, unsearched), ()

    items = tuple(
        ToolItem(
            content={
                "scope": row.scope_id,
                "title": row.title,
                "citation_id": str(row.citation_id),
                "text": row.text,
            },
            sources=(row.source,),
            citation=row,
        )
        for row in rows
    )
    return json.dumps([item.content for item in items], ensure_ascii=False), items


def scope_rejection(catalog: KnowledgeCatalog, requested: list[str]) -> str:
    """Describe a fail-closed scope rejection with the exact live scope IDs."""
    valid = catalog.valid_scopes
    if not requested:
        detail = "At least one scope ID is required."
    else:
        unknown = sorted(set(requested) - set(valid))
        detail = f"Unknown or unauthorized scopes: [{', '.join(unknown)}]."
    if valid:
        detail += f" Valid scopes: [{', '.join(valid)}]."
    else:
        detail += " No knowledge scopes are authorized for this caller."
    return f"SCOPE_REJECTED: {detail}"


def empty_result(searched: list[str], unsearched: list[str]) -> str:
    """Return the model-visible guidance for an authorized search with no matches."""
    return (
        f"Không có kết quả trong [{', '.join(searched)}]. "
        f"Chưa thử: [{', '.join(unsearched)}]."
    )


def cached_query_embedding(
    cache: dict[str, tuple[EmbeddingResult, frozenset[SourceRef]]],
    query: str, sources: tuple[SourceRef, ...],
) -> EmbeddingResult | None:
    """Reuse a turn embedding only when its policy sources cover this call."""
    cached = cache.get(query.strip())
    if cached is None:
        return None
    embedding, allowed_sources = cached
    if not set(sources) <= allowed_sources:
        return None
    return embedding


def _available(availability: ToolAvailability) -> bool:
    return knowledge_available(availability.session, availability.model)


def _normalize_args(args: dict, context: AgentToolContext) -> dict:
    parsed = SearchKnowledgeArgs.model_validate(args)
    return {
        "query": parsed.query,
        "scopes": sorted(set(parsed.scopes)),
        "limit": context.tool_retrieval_limit,
    }


def _result_refs(items: tuple[ToolItem, ...]) -> list[dict] | None:
    if not items:
        return None
    refs = []
    for item in items:
        if item.citation is None:
            return None
        refs.append({
            "citation_id": str(item.citation.citation_id),
            "document_id": str(item.citation.document_id),
            "version_id": str(item.citation.version_id),
        })
    return refs


def _rehydrate(
    session: Session, actor: Actor, refs: list[dict],
) -> tuple[ToolItem, ...] | None:
    items = []
    for ref in refs:
        if not isinstance(ref, dict):
            return None
        try:
            citation_id = UUID(ref["citation_id"])
            document_id = UUID(ref["document_id"])
            version_id = UUID(ref["version_id"])
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
        if not can_read(session, actor, document_id, version_id):
            return None
        evidence = resolve_citation(
            session, actor, citation_id,
            document_id=document_id, version_id=version_id,
        )
        if evidence is None:
            return None
        items.append(ToolItem(
            content={
                "scope": evidence.scope_id,
                "title": evidence.title,
                "citation_id": str(evidence.citation_id),
                "text": evidence.text,
            },
            sources=(evidence.source,),
            citation=evidence,
        ))
    return tuple(items)


knowledge_registration = ToolRegistration(
    tool=knowledge_tool,
    available=_available,
    requires_knowledge=True,
    ledger_version="2",
    normalize_args=_normalize_args,
    result_refs=_result_refs,
    rehydrate=_rehydrate,
    content_when_empty=True,
)
