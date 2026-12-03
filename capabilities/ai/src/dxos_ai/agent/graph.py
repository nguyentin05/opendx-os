# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, TypedDict

from langchain_core.messages import ToolCall, ToolMessage
from langchain_core.tools import ToolException
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolRuntime
from pydantic import ValidationError

from dxos_ai.agent.context import RuntimeCapabilities, fits, generation_messages
from dxos_ai.agent.memory import Context, fit_memory
from dxos_ai.agent.prompts import query_only_prompt
from dxos_ai.agent.tool_history import ToolExchange, exchange_from_observation
from dxos_ai.agent.tools import AgentToolContext, ToolItem, ToolObservation
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext, SourceRef

logger = logging.getLogger(__name__)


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
    tool_call: ToolCall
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
        content = (
            json.dumps(observation.error, ensure_ascii=False)
            if observation.error is not None else "[]"
        )
        tool_messages.extend([
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call["id"], "content": content},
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


def _error_payload(tool_name: str, detail: str) -> dict:
    detail = detail.replace("\x00", "").strip()
    detail = detail.encode("utf-8", errors="replace").decode("utf-8")[:500]
    return {
        "error": "TOOL_EXECUTION_ERROR",
        "tool": tool_name,
        "detail": detail or "TOOL_EXECUTION_ERROR",
    }


def _tool_error_payload(tool_name: str, error: Exception) -> dict:
    if isinstance(error, ValidationError):
        detail = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors(include_url=False)
        )
    else:
        detail = str(error)
    return _error_payload(tool_name, detail)


def _collected_exchanges(
    state: State, capabilities: RuntimeCapabilities,
) -> tuple[ToolExchange, ...]:
    exchanges = []
    for observation in state.get("observations") or ():
        try:
            exchanges.append(exchange_from_observation(
                observation, capabilities.tool_inline_result_max_bytes,
                is_error=observation.error is not None,
            ))
        except (ValueError, TypeError, KeyError) as error:
            call = observation.call if isinstance(observation.call, dict) else {}
            function = call.get("function")
            tool_name = function.get("name") if isinstance(function, dict) else None
            logger.warning(
                "tool_exchange_skipped call_id=%s tool=%s reason=%s",
                call.get("id"), tool_name, type(error).__name__,
            )
    return tuple(exchanges)


def _with_exchanges(
    turn: Turn, observations: list[ToolObservation], capabilities: RuntimeCapabilities,
) -> Turn:
    exchanges = _collected_exchanges({"observations": observations}, capabilities)
    return replace(turn, tool_exchanges=exchanges) if exchanges else turn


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
    executed: list[ToolObservation] = []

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
            if not tools or calls >= capabilities.max_tool_calls_per_turn:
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
                "tool_call": tool_call,
                "sources": sources,
            }

        return {"result": _final_answer(result, evidence, sources)}

    def execute_tool(state: State) -> dict:
        operation = state.get("operation")
        tool_call = state.get("tool_call")
        observations = state["observations"]
        if (
            not isinstance(operation, dict)
            or not isinstance(tool_call, dict)
            or not isinstance(tool_call.get("name"), str)
            or tool_call["name"] not in capabilities.tool_names
            or len(observations) >= capabilities.max_tool_calls_per_turn
        ):
            return {"result": Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")}
        tool = next(
            (candidate for candidate in capabilities.tools
             if candidate.name == tool_call["name"]),
            None,
        )
        if tool is None:
            return {"result": Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL")}

        runtime = ToolRuntime(
            state=state,
            context=AgentToolContext(
                actor, key, revision, require_time, capabilities.tool_retrieval_limit,
            ),
            config={},
            # Registry tools do not stream; no writer is required.
            stream_writer=None,
            tool_call_id=tool_call["id"],
            store=None,
            tools=list(capabilities.tools),
        )
        injected = getattr(tool, "_injected_args_keys", frozenset())
        args = {
            name: value for name, value in tool_call["args"].items()
            if name not in injected
        }
        if "runtime" in injected:
            args["runtime"] = runtime
        try:
            message = tool.invoke(
                {
                    "name": tool_call["name"],
                    "args": args,
                    "id": tool_call["id"],
                    "type": "tool_call",
                },
                config={},
            )
        except (ValidationError, ToolException) as error:
            observation = ToolObservation(
                operation, (), error=_tool_error_payload(tool_call["name"], error),
            )
            executed.append(observation)
            return {
                "observations": [*observations, observation],
                "operation": {},
                "tool_call": {},
            }

        if isinstance(message, ToolMessage) and message.status == "error":
            detail = (
                message.content if isinstance(message.content, str)
                else json.dumps(message.content, ensure_ascii=False)
            )
            observation = ToolObservation(
                operation, (), error=_error_payload(tool_call["name"], detail),
            )
            executed.append(observation)
            return {
                "observations": [*observations, observation],
                "operation": {},
                "tool_call": {},
            }

        if (
            not isinstance(message, ToolMessage)
            or message.status != "success"
            or message.tool_call_id != tool_call["id"]
            or not isinstance(message.artifact, tuple)
            or not all(isinstance(item, ToolItem) for item in message.artifact)
        ):
            raise RuntimeError("INVALID_TOOL_RESULT")
        observation = ToolObservation(operation, message.artifact)
        executed.append(observation)
        return {
            "observations": [*observations, observation],
            "operation": {},
            "tool_call": {},
        }

    def next_step(state: State) -> Literal["execute_tool", "model", "__end__"]:
        if "result" in state:
            return END
        if state.get("tool_call"):
            return "execute_tool"
        return "model"

    graph = StateGraph(State)
    graph.add_node("model", model)
    graph.add_edge(START, "model")
    if capabilities.tools:
        graph.add_node("execute_tool", execute_tool)
        graph.add_conditional_edges("model", next_step)
        graph.add_conditional_edges("execute_tool", next_step)
    else:
        graph.add_edge("model", END)
    try:
        state = graph.compile().invoke(
            {"observations": [], "sources": ()},
            config={"recursion_limit": capabilities.recursion_limit},
        )
    except GraphRecursionError:
        return _with_exchanges(
            Turn("UNAVAILABLE", reason="TOOL_CALL_LIMIT"), executed, capabilities,
        )
    except ModelError as error:
        if str(error) == "MODEL_PROCESSING_DENIED":
            recovered = recover_turn(actor, key, query, capabilities, require_time)
            return _with_exchanges(recovered, executed, capabilities)
        return _with_exchanges(
            Turn("UNAVAILABLE", reason=str(error)), executed, capabilities,
        )
    return _with_exchanges(
        state["result"], state.get("observations", []), capabilities,
    )
