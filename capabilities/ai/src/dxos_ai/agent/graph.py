# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, TypedDict

from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError

from dxos_ai.agent.context import (
    TOOLS,
    RuntimeCapabilities,
    fits,
    generation_messages,
)
from dxos_ai.agent.memory import Context, fit_memory
from dxos_ai.agent.prompts import assistant_prompt, recovery_prompt
from dxos_ai.agent.tools import AgentToolContext, ToolItem, ToolObservation
from dxos_ai.agent.tools.knowledge import knowledge_tool
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef

MAX_TOOL_CALLS = 2
_TOOL_NAME = knowledge_tool.name
_ALLOWED_TOOL_ARGS = frozenset({"query", "scope", "application_id"})


@dataclass(frozen=True)
class Turn:
    status: Literal["ANSWERED", "NO_EVIDENCE", "UNAVAILABLE"]
    mode: str
    answer: str | None = None
    citations: tuple[Evidence, ...] = ()
    sources: tuple[SourceRef, ...] = ()
    reason: str | None = None


class State(TypedDict, total=False):
    observations: list[ToolObservation]
    sources: tuple[SourceRef, ...]
    operation: dict
    tool_messages: list[AIMessage | ToolMessage]
    result: Turn
    recover_empty_search: bool


def _final_answer(result: ChatResult) -> tuple[str, str, list[str]] | None:
    if result.tool_calls:
        return None

    try:
        answer = json.loads(result.text or "")
    except (ValueError, TypeError):
        return None

    if not isinstance(answer, dict):
        return None

    mode = answer.get("mode")
    content = answer.get("answer")
    ids = answer.get("citation_ids", [])

    if mode not in ("GENERAL", "GROUNDED", "INSUFFICIENT"):
        return None

    if not isinstance(content, str):
        return None

    if mode == "GROUNDED":
        ids = (
            [item for item in ids if isinstance(item, str)]
            if isinstance(ids, list)
            else []
        )
    elif not isinstance(ids, list) or not all(
        isinstance(item, str) for item in ids
    ):
        return None

    return mode, content, ids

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
            return Turn("ANSWERED", mode, content)

    return Turn(
        "UNAVAILABLE",
        "INSUFFICIENT",
        reason="INVALID_MODEL_OUTPUT",
    )

def recover_turn(
    actor: Actor, key: str, query: str, capabilities: RuntimeCapabilities,
    reason: Literal["policy", "no_evidence"], require_time: Callable[[], None],
) -> Turn:
    return _generate_clean(
        actor, f"{key}:recovery", query, capabilities, recovery_prompt(reason), require_time,
    )


def decode_tool_call(call: dict) -> tuple[dict, ToolCall]:
    """Validate a provider tool-call envelope and adapt it to a LangChain ToolCall."""
    if not isinstance(call, dict):
        raise ValueError
    call_id = call.get("id")
    function = call.get("function")
    if (
        call.get("type") != "function"
        or not isinstance(call_id, str)
        or not call_id.strip()
        or len(call_id) > 128
        or not isinstance(function, dict)
        or function.get("name") != _TOOL_NAME
        or not isinstance(function.get("arguments"), str)
    ):
        raise ValueError
    try:
        args = json.loads(function["arguments"])
    except (TypeError, ValueError):
        raise ValueError from None
    if not isinstance(args, dict) or set(args) - _ALLOWED_TOOL_ARGS:
        raise ValueError
    return call, {
        "name": _TOOL_NAME,
        "args": args,
        "id": call_id,
        "type": "tool_call",
    }


def pack_for_generation(
    state: State, context: Context, query: str, capabilities: RuntimeCapabilities,
    tools: list[dict] | None,
) -> tuple[list[dict], dict[str, Evidence], tuple[SourceRef, ...], int]:
    observations = state["observations"]
    tool_messages = []
    for observation in observations:
        call = observation.call
        tool_messages.extend([
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call["id"], "content": "[]"},
        ])
    budget = capabilities.budget
    messages = generation_messages(query, observations=tool_messages)
    if not fits(messages, tools, budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")

    evidence: dict[str, Evidence] = {}
    packed_sources: list[SourceRef] = []
    packed = 0
    for observation, message in zip(
        reversed(observations), reversed(tool_messages[1::2]), strict=True,
    ):
        items: list[dict] = []
        for item in observation.items:
            previous = message["content"]
            message["content"] = json.dumps([*items, item.content], ensure_ascii=False)
            if fits(messages, tools, budget):
                items.append(item.content)
                packed += 1
                packed_sources.extend(item.sources)
                if item.citation is not None:
                    evidence[str(item.citation.citation_id)] = item.citation
            else:
                message["content"] = previous

    retained = fit_memory(context, query, tool_messages, tools, budget)
    sources = tuple(dict.fromkeys((
        *state["sources"], *retained.sources, *packed_sources,
    )))
    return generation_messages(query, retained.messages, tool_messages), evidence, sources, packed


def collect(state: State) -> dict:
    """Validate ToolNode output and append its trusted artifact to the observations."""
    operation = state.get("operation")
    messages = state.get("tool_messages", [])
    if (
        not isinstance(operation, dict)
        or not isinstance(messages, list)
        or len(messages) != 1
        or not isinstance(messages[0], ToolMessage)
        or messages[0].status != "success"
        or messages[0].tool_call_id != operation.get("id")
        or not isinstance(messages[0].artifact, tuple)
        or not all(isinstance(item, ToolItem) for item in messages[0].artifact)
    ):
        raise RuntimeError("INVALID_TOOL_RESULT")
    return {
        "observations": [*state["observations"], ToolObservation(
            operation, messages[0].artifact,
        )],
        "tool_messages": [],
        "operation": {},
    }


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
        tools = TOOLS if calls < MAX_TOOL_CALLS else None
        messages, evidence, sources, packed = pack_for_generation(
            state, context, query, capabilities, tools,
        )
        if any(observation.items for observation in observations) and not packed:
            return {"result": Turn(
                "UNAVAILABLE",
                "INSUFFICIENT",
                reason="MODEL_INPUT_TOO_LARGE",
            )}
        require_time()

        result = gateway.generate(messages, ProcessingContext(
            actor, f"{key}:generate:{calls}", sources=sources,
            expected_model_revision=revision, assistant=True, requires_knowledge=True,
        ), tools=tools)

        if result.tool_calls:
            if calls >= MAX_TOOL_CALLS or len(result.tool_calls) != 1:
                return {"result": Turn(
                    "UNAVAILABLE",
                    "INSUFFICIENT",
                    reason="INVALID_TOOL_CALL",
                )}
            try:
                operation, tool_call = decode_tool_call(result.tool_calls[0])
            except ValueError:
                return {"result": Turn(
                    "UNAVAILABLE",
                    "INSUFFICIENT",
                    reason="INVALID_TOOL_CALL",
                )}

            return {
                "operation": operation,
                "tool_messages": [AIMessage(content="", tool_calls=[tool_call])],
                "sources": sources,
            }

        answer = _final_answer(result)
        if answer is None:
            return {"result": Turn(
                "UNAVAILABLE",
                "INSUFFICIENT",
                reason="INVALID_MODEL_OUTPUT",
            )}

        mode, content, ids = answer
        empty_search = bool(observations) and not any(
            observation.items for observation in observations
        )

        if mode == "GENERAL" and content.strip() and not ids:
            if empty_search:
                return {"recover_empty_search": True}
            return {"result": Turn("ANSWERED", mode, content, sources=sources)}

        if mode == "INSUFFICIENT" and not ids:
            if evidence and content.strip():
                return {"result": Turn("ANSWERED", "GENERAL", content, sources=sources)}
            if not evidence and not content:
                return {"recover_empty_search": True}

        if mode == "GROUNDED" and content.strip() and evidence:
            citations = tuple(
                evidence[item]
                for item in dict.fromkeys(ids)
                if item in evidence
            )

            return {"result": Turn(
                status="ANSWERED",
                mode=mode,
                answer=content,
                citations=citations,
                sources=sources,
            )}

        return {"result": Turn(
            "UNAVAILABLE",
            "INSUFFICIENT",
            reason="INVALID_MODEL_OUTPUT",
        )}

    def next_step(state: State) -> Literal["tools", "__end__"]:
        if "result" in state or state.get("recover_empty_search"):
            return END
        return "tools" if state.get("tool_messages") else END

    graph = StateGraph(State, context_schema=AgentToolContext)
    graph.add_node("model", model)
    graph.add_node("tools", ToolNode(
        [knowledge_tool], messages_key="tool_messages", handle_tool_errors=False,
    ))
    graph.add_node("collect", collect)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", next_step)
    graph.add_edge("tools", "collect")
    graph.add_edge("collect", "model")
    try:
        state = graph.compile().invoke(
            {"observations": [], "sources": (), "tool_messages": []},
            context=AgentToolContext(actor, key, revision, require_time),
            # model/tools/collect twice, then the final model call.
            config={"recursion_limit": 12},
        )
    except ToolInvocationError:
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason="INVALID_TOOL_CALL")
    except ModelError as error:
        if str(error) == "MODEL_PROCESSING_DENIED":
            return recover_turn(actor, key, query, capabilities, "policy", require_time)
        return Turn("UNAVAILABLE", "INSUFFICIENT", reason=str(error))
    if state.get("recover_empty_search"):
        return recover_turn(actor, key, query, capabilities, "no_evidence", require_time)
    return state["result"]
