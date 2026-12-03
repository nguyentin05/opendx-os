# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, TypedDict

from langchain_core.messages import AIMessage, ToolCall, ToolMessage
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.prebuilt.tool_node import ToolInvocationError

from dxos_ai.agent.context import RuntimeCapabilities, fits, generation_messages
from dxos_ai.agent.memory import Context, fit_memory
from dxos_ai.agent.prompts import query_only_prompt
from dxos_ai.agent.tool_history import ToolExchange, exchange_from_observation
from dxos_ai.agent.tools import AgentToolContext, ToolItem, ToolObservation
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef


@dataclass(frozen=True)
class Turn:
    status: Literal["ANSWERED", "UNAVAILABLE"]
    answer: str | None = None
    citations: tuple[Evidence, ...] = ()
    sources: tuple[SourceRef, ...] = ()
    reason: str | None = None
    tool_exchanges: tuple[ToolExchange, ...] = ()


class State(TypedDict, total=False):
    observations: list[ToolObservation]
    sources: tuple[SourceRef, ...]
    operation: dict
    tool_messages: list[AIMessage | ToolMessage]
    result: Turn


def _final_answer(
    result: ChatResult, evidence: dict[str, Evidence] | None = None,
    sources: tuple[SourceRef, ...] = (),
) -> Turn:
    invalid = Turn("UNAVAILABLE", reason="INVALID_MODEL_OUTPUT")
    if result.tool_calls:
        return invalid

    try:
        answer = json.loads(result.text or "")
    except (ValueError, TypeError, RecursionError):
        return invalid

    if not isinstance(answer, dict) or answer.keys() - {"answer", "citation_ids"}:
        return invalid

    content = answer.get("answer")
    ids = answer.get("citation_ids", [])
    if not isinstance(content, str) or not content.strip() or "\x00" in content:
        return invalid
    try:
        content.encode("utf-8")
    except UnicodeEncodeError:
        return invalid
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        return invalid

    citations = tuple(
        evidence[item] for item in dict.fromkeys(ids) if evidence and item in evidence
    )
    return Turn("ANSWERED", answer=content, citations=citations, sources=sources)


def _generate_clean(
    actor: Actor, operation_key: str, query: str, capabilities: RuntimeCapabilities,
    require_time: Callable[[], None],
) -> Turn:
    messages = [
        {"role": "system", "content": query_only_prompt()},
        {"role": "user", "content": query},
    ]
    if not fits(messages, None, capabilities.budget):
        return Turn("UNAVAILABLE", reason="MODEL_INPUT_TOO_LARGE")
    try:
        require_time()
        result = ModelGateway().generate(messages, ProcessingContext(
            actor, operation_key,
            expected_model_revision=capabilities.budget.model_revision, assistant=True,
        ))
    except ModelError as error:
        return Turn("UNAVAILABLE", reason=str(error))

    if result.tool_calls:
        return Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")
    return _final_answer(result)


def recover_turn(
    actor: Actor, key: str, query: str, capabilities: RuntimeCapabilities,
    require_time: Callable[[], None],
) -> Turn:
    return _generate_clean(
        actor, f"{key}:recovery", query, capabilities, require_time,
    )


def decode_tool_call(call: dict, tool_names: frozenset[str]) -> tuple[dict, ToolCall]:
    """Validate a provider tool-call envelope and adapt it to a LangChain ToolCall."""
    if not isinstance(call, dict):
        raise ValueError
    call_id = call.get("id")
    function = call.get("function")
    if not isinstance(function, dict):
        raise ValueError
    name = function.get("name")
    if (
        call.get("type") != "function"
        or not isinstance(call_id, str)
        or not call_id.strip()
        or len(call_id) > 128
        or not isinstance(name, str)
        or name not in tool_names
        or not isinstance(function.get("arguments"), str)
    ):
        raise ValueError
    try:
        args = json.loads(function["arguments"])
    except (TypeError, ValueError, RecursionError):
        raise ValueError from None
    if not isinstance(args, dict):
        raise ValueError
    return call, {
        "name": name,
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
    messages = generation_messages(capabilities, query, observations=tool_messages)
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

    retained = fit_memory(context, capabilities, query, tool_messages, tools)
    sources = tuple(dict.fromkeys((
        *state["sources"], *retained.sources, *packed_sources,
    )))
    messages = generation_messages(capabilities, query, retained.messages, tool_messages)
    return messages, evidence, sources, packed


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
    if not capabilities.tools and not capabilities.memory_allowed:
        return _generate_clean(
            actor, f"{key}:generate:0", query, capabilities, require_time,
        )
    if not capabilities.memory_allowed:
        context = Context()
    gateway = ModelGateway()
    revision = capabilities.budget.model_revision

    def model(state: State) -> dict:
        observations = state["observations"]
        calls = len(observations)
        tools = (
            capabilities.tool_schemas
            if calls < capabilities.max_tool_calls_per_turn else None
        )
        messages, evidence, sources, packed = pack_for_generation(
            state, context, query, capabilities, tools,
        )
        if any(observation.items for observation in observations) and not packed:
            return {"result": Turn(
                "UNAVAILABLE",
                reason="MODEL_INPUT_TOO_LARGE",
            )}
        require_time()

        result = gateway.generate(messages, ProcessingContext(
            actor, f"{key}:generate:{calls}", sources=sources,
            expected_model_revision=revision, assistant=True,
            requires_knowledge=capabilities.requires_knowledge,
        ), tools=tools)

        if result.tool_calls:
            if not tools or len(result.tool_calls) != 1:
                return {"result": Turn(
                    "UNAVAILABLE",
                    reason="INVALID_TOOL_CALL",
                )}
            try:
                operation, tool_call = decode_tool_call(
                    result.tool_calls[0], capabilities.tool_names,
                )
            except ValueError:
                return {"result": Turn(
                    "UNAVAILABLE",
                    reason="INVALID_TOOL_CALL",
                )}

            return {
                "operation": operation,
                "tool_messages": [AIMessage(content="", tool_calls=[tool_call])],
                "sources": sources,
            }

        return {"result": _final_answer(result, evidence, sources)}

    def next_step(state: State) -> Literal["tools", "__end__"]:
        return END if "result" in state else "tools"

    graph = StateGraph(State, context_schema=AgentToolContext)
    graph.add_node("model", model)
    graph.add_edge(START, "model")
    if capabilities.tools:
        graph.add_node("tools", ToolNode(
            capabilities.tools, messages_key="tool_messages", handle_tool_errors=False,
        ))
        graph.add_node("collect", collect)
        graph.add_conditional_edges("model", next_step)
        graph.add_edge("tools", "collect")
        graph.add_edge("collect", "model")
    else:
        graph.add_edge("model", END)
    try:
        state = graph.compile().invoke(
            {"observations": [], "sources": (), "tool_messages": []},
            context=AgentToolContext(
                actor, key, revision, require_time, capabilities.tool_retrieval_limit,
            ),
            config={"recursion_limit": capabilities.recursion_limit},
        )
    except GraphRecursionError:
        return Turn("UNAVAILABLE", reason="TOOL_CALL_LIMIT")
    except ToolInvocationError:
        return Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")
    except ModelError as error:
        if str(error) == "MODEL_PROCESSING_DENIED":
            return recover_turn(actor, key, query, capabilities, require_time)
        return Turn("UNAVAILABLE", reason=str(error))
    result = state["result"]
    if result.status == "ANSWERED" and state.get("observations"):
        try:
            exchanges = tuple(
                exchange_from_observation(observation, capabilities.tool_inline_result_max_bytes)
                for observation in state["observations"]
            )
        except (ValueError, TypeError, KeyError):
            exchanges = ()
        result = replace(result, tool_exchanges=exchanges)
    return result
