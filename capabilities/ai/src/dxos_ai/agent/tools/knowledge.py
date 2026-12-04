# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from typing import Any, Literal
from uuid import UUID

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy.orm import Session

from dxos_ai.agent.tools import AgentToolContext, ToolAvailability, ToolItem, ToolRegistration
from dxos_ai.database import engine
from dxos_ai.knowledge.access import can_read
from dxos_ai.knowledge.retrieval import Scope, resolve_citation, search_knowledge
from dxos_ai.models.gateway import ModelError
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
    scope: Literal["all", "personal", "application"] = "all"
    # Omission is allowed, but the wire type is string: an explicit null is rejected.
    application_id: str = Field(default=None)  # type: ignore[assignment]

    @field_validator("query")
    @classmethod
    def nonblank_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value

    @model_validator(mode="after")
    def valid_scope_pair(self):
        kind = {"all": "ALL", "personal": "PERSONAL", "application": "APP"}[self.scope]
        Scope(kind=kind, app_id=self.application_id)
        return self


def _wire_schema() -> dict:
    """Return the provider schema without server-side defaults or runtime fields."""
    schema = SearchKnowledgeArgs.model_json_schema()
    for name in ("scope", "application_id"):
        schema["properties"][name].pop("default", None)
    return schema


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
    - "all": search every source the caller may read. This is the default when scope is omitted.
    - "personal": search only the caller's personal library.
    - "application": search only one application's knowledge; set application_id to that
      application's ID.

    Results contain matching passages with opaque citation IDs. Cite those IDs only when the
    passage supports the answer.

    An empty result means no matching passages were found for that query and scope. It does not
    prove that the requested information does not exist. Try a different query, a broader scope,
    or another tool before concluding that evidence is unavailable.
    """
    args = SearchKnowledgeArgs.model_validate(kwargs)

    kind = {"all": "ALL", "personal": "PERSONAL", "application": "APP"}[args.scope]
    search_scope = Scope(kind=kind, app_id=args.application_id)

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

        rows = search_knowledge(
            context.actor,
            args.query,
            search_scope,
            operation_key=f"{context.key}:search:{calls}",
            limit=context.tool_retrieval_limit,
            sources=sources,
            strict_model_errors=True,
            before_model_call=context.require_time,
        )
    except ValidationError as error:
        # Argument errors are handled above; a validation error from trusted
        # state, capabilities or retrieval is an internal result error.
        raise RuntimeError("INVALID_TOOL_RESULT") from error

    items = tuple(
        ToolItem(
            content={
                "citation_id": str(row.citation_id),
                "title": row.title,
                "text": row.text,
            },
            sources=(row.source,),
            citation=row,
        )
        for row in rows
    )
    return json.dumps([item.content for item in items], ensure_ascii=False), items


def _available(availability: ToolAvailability) -> bool:
    return knowledge_available(availability.session, availability.model)


def _normalize_args(args: dict, context: AgentToolContext) -> dict:
    parsed = SearchKnowledgeArgs.model_validate(args)
    normalized = {
        "query": parsed.query, "scope": parsed.scope,
        "limit": context.tool_retrieval_limit,
    }
    if parsed.application_id is not None:
        normalized["application_id"] = parsed.application_id
    return normalized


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
                "citation_id": str(evidence.citation_id),
                "title": evidence.title,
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
    ledger_version="1",
    normalize_args=_normalize_args,
    result_refs=_result_refs,
    rehydrate=_rehydrate,
)
