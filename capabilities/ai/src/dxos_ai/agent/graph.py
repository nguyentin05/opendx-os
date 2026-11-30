# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError
from sqlalchemy.orm import Session

from dxos_ai.agent.context import (
    TOOLS,
    RuntimeCapabilities,
    fits,
    generation_messages,
    load_capabilities,
)
from dxos_ai.agent.memory import Context, fit_memory
from dxos_ai.agent.prompts import assistant_prompt, recovery_prompt
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import Evidence, Scope, search_knowledge
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef

MAX_SEARCHES = 2


@dataclass(frozen=True)
class Turn:
    status: Literal["ANSWERED", "NO_EVIDENCE", "UNAVAILABLE"]
    mode: str
    answer: str | None = None
    citations: tuple[Evidence, ...] = ()
    sources: tuple[SourceRef, ...] = ()
    reason: str | None = None


class State(TypedDict, total=False):
    observations: list[tuple[dict, list[Evidence]]]
    sources: tuple[SourceRef, ...]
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
    require_time: Callable[[], None],
) -> Turn:
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": query}]
    if not fits(messages, None, capabilities.budget):
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason="MODEL_INPUT_TOO_LARGE")
    try:
        require_time()
        result = ModelGateway().generate(messages, ProcessingContext(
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
    reason: Literal["policy", "no_evidence"], require_time: Callable[[], None],
) -> Turn:
    return _generate_clean(
        actor, f"{key}:recovery", query, capabilities, recovery_prompt(reason), require_time,
    )


def pack_for_generation(
    state: State, context: Context, query: str, capabilities: RuntimeCapabilities,
    tools: list[dict] | None,
) -> tuple[list[dict], dict[str, Evidence], tuple[SourceRef, ...]]:
    observations = state["observations"]
    tool_messages = []
    for call, _ in observations:
        tool_messages.extend([
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call["id"], "content": "[]"},
        ])
    budget = capabilities.budget
    messages = generation_messages(query, observations=tool_messages)
    if not fits(messages, tools, budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")

    evidence: dict[str, Evidence] = {}
    for (_, rows), observation in zip(
        reversed(observations), reversed(tool_messages[1::2]), strict=True,
    ):
        hits = []
        for row in rows:
            citation_id = str(row.citation_id)
            hit = {"citation_id": citation_id, "title": row.title, "text": row.text}
            previous = observation["content"]
            observation["content"] = json.dumps([*hits, hit], ensure_ascii=False)
            if fits(messages, tools, budget):
                hits.append(hit)
                evidence[citation_id] = row
            else:
                observation["content"] = previous

    retained = fit_memory(context, query, tool_messages, tools, budget)
    sources = tuple(dict.fromkeys((
        *state["sources"], *retained.sources, *(row.source for row in evidence.values()),
    )))
    return generation_messages(query, retained.messages, tool_messages), evidence, sources


def run_agent(
    actor: Actor, key: str, query: str, context: Context, *, capabilities: RuntimeCapabilities,
    require_time: Callable[[], None],
) -> Turn:
    if not capabilities.knowledge_available:
        return _generate_clean(
            actor, f"{key}:generate:0", query, capabilities, assistant_prompt(False), require_time,
        )
    gateway = ModelGateway()
    revision = capabilities.budget.model_revision

    def model(state: State) -> dict:
        observations = state["observations"]
        calls = len(observations)
        tools = TOOLS if calls < MAX_SEARCHES else None
        messages, evidence, sources = pack_for_generation(
            state, context, query, capabilities, tools,
        )
        require_time()
        result = gateway.generate(messages, ProcessingContext(
            actor, f"{key}:generate:{calls}", sources=sources,
            expected_model_revision=revision, assistant=True, requires_knowledge=True,
        ), tools=tools)

        if result.tool_calls and calls < MAX_SEARCHES:
            if len(result.tool_calls) != 1:
                return {"result": Turn("NO_EVIDENCE", "INSUFFICIENT")}
            return {"operation": result.tool_calls[0], "sources": sources}
        answer = _final_answer(result)
        if answer is not None:
            mode, content, ids = answer
            empty_search = bool(observations) and not any(rows for _, rows in observations)
            if mode == "GENERAL" and content.strip() and not ids:
                if calls == 0:
                    return {"result": Turn("ANSWERED", mode, content[:8000], sources=sources)}
                if empty_search:
                    return {"recover_empty_search": True}
            if mode == "INSUFFICIENT" and not content and not ids and empty_search:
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
        observations = state["observations"]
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
            if not isinstance(text, str) or len(text) > 500 or not text.strip():
                raise ValueError
            if "application_id" in args and not isinstance(args["application_id"], str):
                raise ValueError
            kind = {"all": "ALL", "personal": "PERSONAL", "application": "APP"}[
                args.get("scope", "all")
            ]
            scope = Scope(kind=kind, app_id=args.get("application_id"))
        except (KeyError, ValueError, TypeError, ValidationError):
            return {"result": Turn("NO_EVIDENCE", "INSUFFICIENT")}

        require_time()
        with Session(engine()) as session:
            current = load_capabilities(session, actor)
        if current.budget.model_revision != revision:
            raise ModelError("MODEL_UNAVAILABLE")
        if not current.knowledge_available:
            raise ModelError("MODEL_PROCESSING_DENIED")

        rows = search_knowledge(
            actor, text, scope, operation_key=f"{key}:search:{len(observations)}", limit=5,
            sources=state["sources"], strict_model_errors=True, before_model_call=require_time,
        )
        call = {"id": call_id, "type": "function", "function": function}
        return {"observations": [*observations, (call, rows)]}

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
            "observations": [], "sources": (),
        }, config={"recursion_limit": 8})
    except ModelError as error:
        if str(error) == "MODEL_PROCESSING_DENIED":
            return recover_turn(actor, key, query, capabilities, "policy", require_time)
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason=str(error))
    if state.get("recover_empty_search"):
        return recover_turn(actor, key, query, capabilities, "no_evidence", require_time)
    return state["result"]
