# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal, TypedDict
from uuid import UUID

from langchain_core.messages import ToolCall, ToolMessage
from langchain_core.tools import ToolException
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolRuntime
from pydantic import ValidationError
from sqlalchemy.orm import Session

from dxos_ai.agent import tool_ledger
from dxos_ai.agent.context import RuntimeCapabilities, fits, generation_messages
from dxos_ai.agent.memory import Context, fit_memory
from dxos_ai.agent.prompts import query_only_prompt
from dxos_ai.agent.skill_registry import discover_skills
from dxos_ai.agent.tool_history import ToolExchange, exchange_from_observation
from dxos_ai.agent.tools import (
    AgentToolContext,
    ToolItem,
    ToolObservation,
    ToolRegistration,
)
from dxos_ai.database import engine
from dxos_ai.knowledge.catalog import KnowledgeHint
from dxos_ai.knowledge.retrieval import Evidence, pre_retrieve_hints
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
    operations: list[dict]
    tool_calls: list[ToolCall]
    kb_hints: tuple[KnowledgeHint, ...]
    result: Turn


def hint_query(query: str) -> str:
    """Strip one leading skill command before embedding a pre-retrieval query."""
    cleaned = query.strip()
    head, _, rest = cleaned.partition(" ")
    if any(skill.spec.trigger.command == head for skill in discover_skills()):
        return rest.strip()
    return cleaned


def prepare_knowledge(
    state: State, query: str, *, actor: Actor, key: str,
    capabilities: RuntimeCapabilities, tool_context: AgentToolContext,
    require_time: Callable[[], None],
) -> dict:
    """Embed once and cache metadata-only hints for this turn."""
    catalog = capabilities.knowledge_catalog
    cleaned = hint_query(query)
    if (
        catalog is None
        or not catalog.valid_scopes
        or "search_knowledge" not in capabilities.tool_names
        or sum(not char.isspace() for char in cleaned) < 3
    ):
        return {"kb_hints": ()}
    hints, embedding = pre_retrieve_hints(
        actor, cleaned, operation_key=key, catalog_sources=catalog.sources,
        before_model_call=require_time,
    )
    if embedding is not None:
        tool_context.query_embeddings[query.strip()] = (
            embedding, frozenset(catalog.sources),
        )
    return {"kb_hints": hints}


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
    hints = state.get("kb_hints", ())
    tool_messages = []
    for observation in observations:
        call = observation.call
        if observation.error is not None:
            content = json.dumps(observation.error, ensure_ascii=False)
        elif observation.content is not None and not observation.items:
            content = observation.content
        else:
            content = "[]"
        tool_messages.extend([
            {"role": "assistant", "content": None, "tool_calls": [call]},
            {"role": "tool", "tool_call_id": call["id"], "content": content},
        ])
    budget = capabilities.budget
    messages = generation_messages(
        capabilities, query, observations=tool_messages, hints=hints,
    )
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

    retained = fit_memory(context, capabilities, query, tool_messages, tools, hints)
    sources = tuple(dict.fromkeys((
        *state["sources"], *retained.sources, *packed_sources,
    )))
    messages = generation_messages(
        capabilities, query, retained.messages, tool_messages, hints,
    )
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


def _catalog_processing_sources(
    capabilities: RuntimeCapabilities, sources: tuple[SourceRef, ...],
    hints: tuple[KnowledgeHint, ...] = (),
) -> tuple[SourceRef, ...]:
    """Attach catalog and hint metadata sources without changing turn provenance."""
    catalog = capabilities.knowledge_catalog
    return tuple(dict.fromkeys((
        *(catalog.sources if catalog is not None else ()),
        *(hint.source for hint in hints),
        *sources,
    )))


def run_agent(
    actor: Actor, key: str, query: str, context: Context, *, capabilities: RuntimeCapabilities,
    require_time: Callable[[], None], conversation_id: UUID | None = None,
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
    tool_context = AgentToolContext(
        actor, key, revision, require_time, capabilities.tool_retrieval_limit,
    )

    def registration_for(name: str) -> ToolRegistration | None:
        return next(
            (item for item in capabilities.tool_registrations if item.tool.name == name),
            None,
        )

    def normalized_args(registration: ToolRegistration | None, args: dict) -> dict | None:
        if registration is None or registration.ledger_version is None:
            return None
        try:
            if registration.normalize_args is not None:
                return registration.normalize_args(args, tool_context)
        except (ValidationError, ValueError, TypeError):
            return None
        return dict(args)

    def reused(
        registration: ToolRegistration | None, normalized: dict | None,
    ) -> tuple[UUID, tuple[ToolItem, ...]] | None:
        if conversation_id is None or registration is None or normalized is None:
            return None
        try:
            with Session(engine()) as ledger, ledger.begin():
                return tool_ledger.lookup(
                    ledger, actor, conversation_id, registration, normalized,
                )
        except Exception:
            logger.warning("tool_ledger_lookup_failed tool=%s", registration.tool.name)
            return None

    def record(
        registration: ToolRegistration | None, tool_call: ToolCall,
        normalized: dict | None, items: tuple[ToolItem, ...],
    ) -> UUID | None:
        if conversation_id is None or registration is None or normalized is None:
            return None
        try:
            with Session(engine()) as ledger, ledger.begin():
                return tool_ledger.record(
                    ledger, conversation_id, tool_call["id"], registration, normalized, items,
                )
        except Exception:
            logger.warning("tool_ledger_record_failed tool=%s", registration.tool.name)
            return None

    def invoke_tool(
        state: State, operation: dict, tool_call: ToolCall, tool,
        registration: ToolRegistration | None,
    ) -> ToolObservation:
        normalized = normalized_args(registration, tool_call["args"])
        hit = reused(registration, normalized)
        if hit is not None:
            ledger_id, items = hit
            return ToolObservation(operation, items, ledger_id=ledger_id)

        runtime = ToolRuntime(
            state=state,
            context=tool_context,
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
            return ToolObservation(
                operation, (), error=_tool_error_payload(tool_call["name"], error),
            )

        if isinstance(message, ToolMessage) and message.status == "error":
            detail = (
                message.content if isinstance(message.content, str)
                else json.dumps(message.content, ensure_ascii=False)
            )
            return ToolObservation(
                operation, (), error=_error_payload(tool_call["name"], detail),
            )

        if (
            not isinstance(message, ToolMessage)
            or message.status != "success"
            or message.tool_call_id != tool_call["id"]
            or not isinstance(message.artifact, tuple)
            or not all(isinstance(item, ToolItem) for item in message.artifact)
        ):
            raise RuntimeError("INVALID_TOOL_RESULT")
        ledger_id = record(registration, tool_call, normalized, message.artifact)
        content = (
            message.content
            if isinstance(message.content, str)
            and not message.artifact
            and registration is not None
            and registration.content_when_empty
            else None
        )
        return ToolObservation(
            operation, message.artifact, ledger_id=ledger_id, content=content,
        )

    def prepare(state: State) -> dict:
        return prepare_knowledge(
            state, query, actor=actor, key=key, capabilities=capabilities,
            tool_context=tool_context, require_time=require_time,
        )

    def model(state: State) -> dict:
        observations = state["observations"]
        calls = len(observations)
        hints = state.get("kb_hints", ())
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
            actor, f"{key}:generate:{calls}",
            sources=_catalog_processing_sources(capabilities, sources, hints),
            expected_model_revision=revision, assistant=True,
            requires_knowledge=capabilities.requires_knowledge,
        ), tools=tools)

        if result.tool_calls:
            if not tools or calls >= capabilities.max_tool_calls_per_turn:
                return {"result": Turn(
                    "UNAVAILABLE",
                    reason="INVALID_TOOL_CALL",
                )}
            remaining = capabilities.max_tool_calls_per_turn - calls
            operations: list[dict] = []
            tool_calls: list[ToolCall] = []
            seen_ids: set[str] = set()
            for call in result.tool_calls[:remaining]:
                try:
                    operation, tool_call = decode_tool_call(call, capabilities.tool_names)
                except ValueError:
                    return {"result": Turn(
                        "UNAVAILABLE",
                        reason="INVALID_TOOL_CALL",
                    )}
                if (
                    not isinstance(tool_call.get("id"), str)
                    or not tool_call["id"]
                    or not isinstance(tool_call.get("args"), dict)
                    or tool_call["id"] in seen_ids
                ):
                    return {"result": Turn(
                        "UNAVAILABLE",
                        reason="INVALID_TOOL_CALL",
                    )}
                seen_ids.add(tool_call["id"])
                operations.append(operation)
                tool_calls.append(tool_call)

            return {
                "operations": operations,
                "tool_calls": tool_calls,
                "sources": sources,
            }

        return {"result": _final_answer(result, evidence, sources)}

    def execute_tool(state: State) -> dict:
        operations = state.get("operations")
        tool_calls = state.get("tool_calls")
        observations = list(state["observations"])
        invalid = {
            "observations": observations,
            "operations": [],
            "tool_calls": [],
            "result": Turn("UNAVAILABLE", reason="INVALID_TOOL_CALL"),
        }
        if (
            not isinstance(operations, list)
            or not isinstance(tool_calls, list)
            or len(operations) != len(tool_calls)
        ):
            return invalid
        for operation, tool_call in zip(operations, tool_calls, strict=True):
            if len(observations) >= capabilities.max_tool_calls_per_turn:
                break
            if (
                not isinstance(operation, dict)
                or not isinstance(tool_call, dict)
                or not isinstance(tool_call.get("id"), str)
                or not tool_call["id"]
                or not isinstance(tool_call.get("args"), dict)
            ):
                return invalid
            name = tool_call.get("name")
            if not isinstance(name, str) or name not in capabilities.tool_names:
                return invalid
            tool = next(
                (candidate for candidate in capabilities.tools
                 if candidate.name == name),
                None,
            )
            if tool is None:
                return invalid
            require_time()
            observation = invoke_tool(
                state, operation, tool_call, tool, registration_for(name),
            )
            observations.append(observation)
            executed.append(observation)
        return {
            "observations": observations,
            "operations": [],
            "tool_calls": [],
        }

    def next_step(state: State) -> Literal["execute_tool", "model", "__end__"]:
        if "result" in state:
            return END
        if state.get("tool_calls"):
            return "execute_tool"
        return "model"

    graph = StateGraph(State)
    graph.add_node("prepare_knowledge", prepare)
    graph.add_node("model", model)
    graph.add_edge(START, "prepare_knowledge")
    graph.add_edge("prepare_knowledge", "model")
    if capabilities.tools:
        graph.add_node("execute_tool", execute_tool)
        graph.add_conditional_edges("model", next_step)
        graph.add_conditional_edges("execute_tool", next_step)
    else:
        graph.add_edge("model", END)
    try:
        state = graph.compile().invoke(
            {"observations": [], "sources": (), "kb_hints": ()},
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
