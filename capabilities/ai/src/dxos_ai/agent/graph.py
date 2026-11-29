# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from dataclasses import dataclass
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy.orm import Session

from dxos_ai.agent.context import RuntimeCapabilities, load_capabilities
from dxos_ai.agent.memory import Context
from dxos_ai.agent.prompts import assistant_prompt, recovery_prompt
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import Evidence, Scope, search_knowledge
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef

MAX_SEARCHES = 2
TOOLS = [{
    "type": "function",
    "function": {
        "name": "search_knowledge",
        "description": "Search sources the current caller may read.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 500},
                "scope": {"type": "string", "enum": ["all", "personal", "application"]},
                "application_id": {"type": "string"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
}]


@dataclass(frozen=True)
class Turn:
    status: Literal["ANSWERED", "NO_EVIDENCE", "UNAVAILABLE"]
    mode: str
    answer: str | None = None
    citations: tuple[Evidence, ...] = ()
    sources: tuple[SourceRef, ...] = ()
    reason: str | None = None


class State(TypedDict, total=False):
    messages: list[dict]
    evidence: dict[str, Evidence]
    calls: int
    operation: dict
    result: Turn
    recover_empty_search: bool


def _final_answer(result: ChatResult) -> tuple[str, str, list[str]] | None:
    if result.tool_calls:
        return None
    try:
        answer = json.loads(result.text or "")
        mode, content, ids = answer["mode"], answer["answer"], answer["citation_ids"]
    except (KeyError, ValueError, TypeError):
        return None
    if (
        isinstance(mode, str) and isinstance(content, str) and isinstance(ids, list)
        and all(isinstance(item, str) for item in ids)
    ):
        return mode, content, ids
    return None


def _generate_clean(
    actor: Actor, operation_key: str, query: str, capabilities: RuntimeCapabilities, prompt: str,
) -> Turn:
    try:
        result = ModelGateway().generate([
            {"role": "system", "content": prompt},
            {"role": "user", "content": query},
        ], ProcessingContext(
            actor, operation_key,
            expected_model_revision=capabilities.budget.model_revision, assistant=True,
        ))
    except ModelError as error:
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason=str(error))
    answer = _final_answer(result)
    if answer is not None:
        mode, content, ids = answer
        if mode == "GENERAL" and content.strip() and not ids:
            return Turn("ANSWERED", mode, content[:8000])
    return Turn("NO_EVIDENCE", "INSUFFICIENT")


def recover_turn(
    actor: Actor, key: str, query: str, capabilities: RuntimeCapabilities,
    reason: Literal["policy", "no_evidence"],
) -> Turn:
    return _generate_clean(actor, f"{key}:recovery", query, capabilities, recovery_prompt(reason))


def run_agent(
    actor: Actor, key: str, query: str, context: Context, *, capabilities: RuntimeCapabilities,
) -> Turn:
    if not capabilities.knowledge_available:
        return _generate_clean(
            actor, f"{key}:generate:0", query, capabilities, assistant_prompt(False),
        )
    gateway = ModelGateway()
    revision = capabilities.budget.model_revision

    def model(state: State) -> dict:
        calls = state["calls"]
        evidence = state["evidence"]
        retrieved = tuple(row.source for row in evidence.values())
        sources = tuple(dict.fromkeys((*context.sources, *retrieved)))
        result = gateway.generate(state["messages"], ProcessingContext(
            actor, f"{key}:generate:{calls}", sources=sources,
            expected_model_revision=revision, assistant=True,
        ), tools=TOOLS if calls < MAX_SEARCHES else None)

        if result.tool_calls and calls < MAX_SEARCHES:
            if len(result.tool_calls) != 1:
                return {"result": Turn("NO_EVIDENCE", "INSUFFICIENT")}
            return {"operation": result.tool_calls[0]}
        answer = _final_answer(result)
        if answer is not None:
            mode, content, ids = answer
            if mode == "GENERAL" and content.strip() and not ids:
                if calls == 0:
                    return {"result": Turn("ANSWERED", mode, content[:8000], sources=sources)}
                if not evidence:
                    return {"recover_empty_search": True}
            if mode == "INSUFFICIENT" and not content and not ids and calls and not evidence:
                return {"recover_empty_search": True}
            if (
                mode == "GROUNDED" and content.strip() and 0 < len(ids) <= 8
                and len(set(ids)) == len(ids) and all(item in evidence for item in ids)
            ):
                return {"result": Turn(
                    "ANSWERED", mode, content[:8000],
                    tuple(evidence[item] for item in ids), sources,
                )}
        return {"result": Turn("NO_EVIDENCE", "INSUFFICIENT")}

    def search(state: State) -> dict:
        operation = state["operation"]
        index = state["calls"]
        evidence = state["evidence"].copy()
        try:
            call_id = operation["id"]
            function = operation["function"]
            args = json.loads(function["arguments"])
            if (
                not isinstance(call_id, str) or not call_id.strip() or len(call_id) > 128
                or operation["type"] != "function"
                or function["name"] != "search_knowledge"
                or not isinstance(args, dict)
                or set(args) - {"query", "scope", "application_id"}
            ):
                raise ValueError
            text = args["query"]
            if not isinstance(text, str) or not 0 < len(text.strip()) <= 500:
                raise ValueError
            kind = {"all": "ALL", "personal": "PERSONAL", "application": "APP"}[
                args.get("scope", "all")
            ]
            scope = Scope(kind=kind, app_id=args.get("application_id"))
        except (KeyError, ValueError, TypeError, ValidationError):
            return {"result": Turn("NO_EVIDENCE", "INSUFFICIENT")}

        with Session(engine()) as session:
            current = load_capabilities(session, actor)
        if current.budget.model_revision != revision:
            raise ModelError("MODEL_UNAVAILABLE")
        if not current.knowledge_available:
            raise ModelError("MODEL_PROCESSING_DENIED")

        rows = search_knowledge(
            actor, text, scope, operation_key=f"{key}:search:{index}", limit=5,
            sources=tuple(dict.fromkeys(
                (*context.sources, *(row.source for row in evidence.values())),
            )),
            strict_model_errors=True,
        )
        hits = []
        for row in rows:
            evidence[str(row.citation_id)] = row
            hits.append({
                "citation_id": str(row.citation_id), "title": row.title[:180],
                "text": row.text[:1100],
            })
        messages = [
            *state["messages"],
            {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": call_id, "type": "function", "function": function}],
            },
            {"role": "tool", "tool_call_id": call_id, "content": json.dumps(hits)},
        ]
        return {"messages": messages, "evidence": evidence, "calls": index + 1}

    def next_step(state: State) -> Literal["search", "__end__"]:
        return END if "result" in state or state.get("recover_empty_search") else "search"

    def after_search(state: State) -> Literal["model", "__end__"]:
        return END if "result" in state else "model"

    graph = StateGraph(State)
    graph.add_node("model", model)
    graph.add_node("search", search)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", next_step)
    graph.add_conditional_edges("search", after_search)
    try:
        state = graph.compile().invoke({
            "messages": [
                {"role": "system", "content": assistant_prompt(True)}, *context.messages,
                {"role": "user", "content": query},
            ],
            "evidence": {}, "calls": 0,
        }, config={"recursion_limit": 8})
    except ModelError as error:
        if str(error) == "MODEL_PROCESSING_DENIED":
            return recover_turn(actor, key, query, capabilities, "policy")
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason=str(error))
    if state.get("recover_empty_search"):
        return recover_turn(actor, key, query, capabilities, "no_evidence")
    return state["result"]
