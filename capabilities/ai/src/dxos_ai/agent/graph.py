# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import logging
import re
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
from dxos_ai.agent.tool_history import ToolExchange, exchange_from_observation
from dxos_ai.agent.tools import (
    AgentToolContext,
    ToolItem,
    ToolObservation,
    ToolRegistration,
)
from dxos_ai.database import engine
from dxos_ai.knowledge.retrieval import Evidence
from dxos_ai.models.gateway import ChatResult, ModelError, ModelGateway
from dxos_ai.models.gateway import attempt_guard as gateway_attempt_guard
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


INLINE_CITATION = re.compile(r"#cite-([0-9a-fA-F-]{36})")
FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING = re.compile(r"^ {0,3}#{1,6}(\s|$)")
UUID_PATTERN = r"[0-9a-fA-F-]{36}"
# Models sometimes style a ref inside its brackets, e.g. [**S1**] in a bold table.
SHORT_REF = r"(?:\*{1,2}|_{1,2})?[Ss][0-9]+(?:\*{1,2}|_{1,2})?"
MARKER = re.compile(
    rf"\[[^\]\n]*\]\(#cite-(?P<link>{UUID_PATTERN})\)"
    rf"|\[#cite-(?P<bracket>{UUID_PATTERN})\]"
    rf"|\(#cite-(?P<paren>{UUID_PATTERN})\)"
    rf"|#cite-(?P<bare>{UUID_PATTERN})"
    rf"|\[(?P<list>{SHORT_REF}(?:[ \t]*[,;][ \t]*{SHORT_REF})+)\]"
    rf"|\[(?P<single>{SHORT_REF})\]"
)
MARKER_SEPARATOR = re.compile(r"[ \t,;]*")


def _strip_fenced_code(content: str) -> str:
    """Drop CommonMark-style fenced code blocks, including unclosed fences."""
    kept: list[str] = []
    fence: tuple[str, int] | None = None
    for line in content.split("\n"):
        marker = FENCE_OPEN.match(line)
        if fence is None:
            if marker is not None:
                fence = (marker.group(1)[0], len(marker.group(1)))
                kept.append("")
            else:
                kept.append(line)
            continue
        if (
            marker is not None
            and marker.group(1)[0] == fence[0]
            and len(marker.group(1)) >= fence[1]
            and not line[marker.end():].strip()
        ):
            fence = None
        kept.append("")
    return "\n".join(kept)


def _closing_backticks(content: str, start: int, size: int) -> int | None:
    position = start
    while position < len(content):
        position = content.find("`", position)
        if position == -1:
            return None
        end = position
        while end < len(content) and content[end] == "`":
            end += 1
        if end - position == size:
            return position
        position = end
    return None


def _strip_inline_code(content: str) -> str:
    """Drop code spans, which may use any backtick-run length and span lines."""
    kept: list[str] = []
    index = 0
    while index < len(content):
        if content[index] != "`":
            kept.append(content[index])
            index += 1
            continue
        run_end = index
        while run_end < len(content) and content[run_end] == "`":
            run_end += 1
        size = run_end - index
        close = _closing_backticks(content, run_end, size)
        if close is None:
            kept.append(content[index:run_end])
            index = run_end
        else:
            kept.append(" ")
            index = close + size
    return "".join(kept)


def _code_mask(content: str) -> list[bool]:
    """Flag characters inside fenced blocks or inline code spans."""
    mask = [False] * len(content)
    offset = 0
    fence: tuple[str, int] | None = None
    for line in content.split("\n"):
        start = offset
        end = start + len(line)
        marker = FENCE_OPEN.match(line)
        if fence is None:
            if marker is not None:
                fence = (marker.group(1)[0], len(marker.group(1)))
                for index in range(start, end):
                    mask[index] = True
        else:
            for index in range(start, end):
                mask[index] = True
            if (
                marker is not None
                and marker.group(1)[0] == fence[0]
                and len(marker.group(1)) >= fence[1]
                and not line[marker.end():].strip()
            ):
                fence = None
        offset = end + 1
    working = list(content)
    for index, flagged in enumerate(mask):
        if flagged and working[index] != "\n":
            working[index] = " "
    working_text = "".join(working)
    index = 0
    while index < len(working_text):
        if working_text[index] != "`":
            index += 1
            continue
        run_end = index
        while run_end < len(working_text) and working_text[run_end] == "`":
            run_end += 1
        size = run_end - index
        close = _closing_backticks(working_text, run_end, size)
        if close is None:
            index = run_end
            continue
        for position in range(index, close + size):
            mask[position] = True
        index = close + size
    return mask


def _resolve(evidence: dict[str, Evidence], key: object) -> Evidence | None:
    if not isinstance(key, str):
        return None
    if key[:1] in ("S", "s") and key[1:].isdigit():
        return evidence.get(key.upper())
    return evidence.get(key.lower())


def _marker_keys(marker: re.Match) -> list[str]:
    for name in ("link", "bracket", "paren", "bare"):
        value = marker.group(name)
        if value is not None:
            return [value]
    listed = marker.group("list")
    if listed is not None:
        return [part.strip(" \t*_") for part in re.split(r"[,;]", listed)]
    return [marker.group("single").strip("*_")]


def normalize_citations(
    content: str, evidence: dict[str, Evidence], extra_ids: list[str],
) -> tuple[str, tuple[Evidence, ...]]:
    """Rewrite every citation form to ``[n](#cite-<id>)`` in first-use order."""
    try:
        return _rewrite_citations(content, evidence, extra_ids)
    except (TypeError, RecursionError):
        requested = [*extra_ids, *_inline_citation_ids(content)]
        citations: list[Evidence] = []
        seen: set[str] = set()
        for key in dict.fromkeys(requested):
            item = _resolve(evidence, key)
            if item is None:
                continue
            citation_id = str(item.citation_id)
            if citation_id not in seen:
                seen.add(citation_id)
                citations.append(item)
        return content, tuple(citations)


def _rewrite_citations(
    content: str, evidence: dict[str, Evidence], extra_ids: list[str],
) -> tuple[str, tuple[Evidence, ...]]:
    length = len(content)
    mask = _code_mask(content)
    masked = "".join(
        " " if mask[index] and content[index] != "\n" else content[index]
        for index in range(length)
    )
    out: list[str] = []
    numbers: dict[str, int] = {}
    ordered: list[Evidence] = []
    heading_evidence: list[Evidence] = []
    heading_ids: set[str] = set()
    pos = 0

    def trim_space() -> None:
        while out:
            tail = out[-1]
            stripped = tail.rstrip(" \t")
            if stripped == tail:
                return
            if stripped:
                out[-1] = stripped
                return
            out.pop()

    def drop_last(char: str) -> None:
        while out and not out[-1]:
            out.pop()
        if out and out[-1].endswith(char):
            out[-1] = out[-1][:-1]

    while pos < length:
        marker = MARKER.search(masked, pos)
        if marker is None:
            out.append(content[pos:])
            break
        markers = [marker]
        group_end = marker.end()
        while True:
            separator = MARKER_SEPARATOR.match(masked, group_end)
            next_start = separator.end()
            following = MARKER.match(masked, next_start)
            if following is None:
                break
            markers.append(following)
            group_end = following.end()
        if marker.start() > pos:
            out.append(content[pos:marker.start()])
        pos = group_end

        line_start = content.rfind("\n", 0, marker.start()) + 1
        line_end = content.find("\n", group_end)
        if line_end == -1:
            line_end = length
        heading = HEADING.match(masked[line_start:line_end]) is not None

        resolved: list[Evidence] = []
        seen: set[str] = set()
        for current in markers:
            for key in _marker_keys(current):
                item = _resolve(evidence, key)
                if item is None:
                    continue
                citation_id = str(item.citation_id)
                if citation_id in seen:
                    continue
                seen.add(citation_id)
                resolved.append(item)

        trim_space()
        if heading:
            for item in resolved:
                citation_id = str(item.citation_id)
                if citation_id not in heading_ids:
                    heading_ids.add(citation_id)
                    heading_evidence.append(item)
            continue
        if not resolved:
            continue

        before = marker.start()
        j = before
        while j > line_start and content[j - 1] in " \t":
            j -= 1
        trailing = content[group_end:line_end]
        relocated = (
            j > line_start
            and content[j - 1] in ".!?"
            and not trailing.strip(" \t")
        )
        parts: list[str] = []
        for item in resolved:
            citation_id = str(item.citation_id)
            if citation_id not in numbers:
                numbers[citation_id] = len(ordered) + 1
                ordered.append(item)
            parts.append(f"[{numbers[citation_id]}](#cite-{citation_id})")
        canonical = "".join(parts)
        starts_line = not content[line_start:before].strip(" \t")
        if relocated:
            drop_last(content[j - 1])
            out.append(
                ("" if starts_line else " ") + canonical + content[j - 1],
            )
            pos = line_end
        else:
            out.append(("" if starts_line else " ") + canonical)

    citations: list[Evidence] = []
    present: set[str] = set()
    for item in (*ordered, *heading_evidence):
        citation_id = str(item.citation_id)
        if citation_id not in present:
            present.add(citation_id)
            citations.append(item)
    for key in extra_ids:
        item = _resolve(evidence, key)
        if item is None:
            continue
        citation_id = str(item.citation_id)
        if citation_id not in present:
            present.add(citation_id)
            citations.append(item)
    return "".join(out), tuple(citations)


def _inline_citation_ids(content: str) -> list[str]:
    """Best-effort extraction of inline citation links from non-code text."""
    try:
        prose = _strip_fenced_code(content)
        prose = _strip_inline_code(prose)
        return INLINE_CITATION.findall(prose)
    except (TypeError, RecursionError):
        return []


class _InvalidAnswer(Exception):
    """A legacy JSON envelope is present but malformed."""


def _parse_final_text(text: str) -> tuple[str, list[str]]:
    """Return the answer and legacy citation IDs from provider text.

    Plain Markdown is returned verbatim. A legacy ``{"answer", "citation_ids"}``
    envelope is unwrapped for backward compatibility only when it looks like one.
    """
    if text.lstrip().startswith("{"):
        try:
            payload = json.loads(text)
        except (ValueError, TypeError, RecursionError):
            payload = None
        if isinstance(payload, dict) and (
            "answer" in payload or "citation_ids" in payload
        ):
            content = payload.get("answer")
            ids = payload.get("citation_ids", [])
            if not isinstance(content, str):
                raise _InvalidAnswer
            if not isinstance(ids, list) or not all(
                isinstance(item, str) for item in ids
            ):
                raise _InvalidAnswer
            return content, ids
    return text, []



class State(TypedDict, total=False):
    observations: list[ToolObservation]
    sources: tuple[SourceRef, ...]
    operations: list[dict]
    tool_calls: list[ToolCall]
    result: Turn


def _final_answer(
    result: ChatResult, evidence: dict[str, Evidence] | None = None,
    sources: tuple[SourceRef, ...] = (),
) -> Turn:
    invalid = Turn("UNAVAILABLE", reason="INVALID_MODEL_OUTPUT")
    if result.tool_calls:
        return invalid

    text = result.text
    if not isinstance(text, str):
        return invalid
    try:
        content, ids = _parse_final_text(text)
    except _InvalidAnswer:
        return invalid

    if not content.strip() or "\x00" in content:
        return invalid
    try:
        content.encode("utf-8")
    except UnicodeEncodeError:
        return invalid

    content, citations = normalize_citations(content, evidence or {}, ids)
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
        token = gateway_attempt_guard.set(require_time)
        try:
            result = ModelGateway().generate(messages, ProcessingContext(
                actor, operation_key,
                expected_model_revision=capabilities.budget.model_revision, assistant=True,
            ))
        finally:
            gateway_attempt_guard.reset(token)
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
    messages = generation_messages(capabilities, query, observations=tool_messages)
    if not fits(messages, tools, budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")

    refs: dict[str, str] = {}
    for observation in observations:
        for item in observation.items:
            if item.citation is not None:
                citation_id = str(item.citation.citation_id)
                if citation_id not in refs:
                    refs[citation_id] = f"S{len(refs) + 1}"

    evidence: dict[str, Evidence] = {}
    packed_sources: list[SourceRef] = []
    packed = 0
    for observation, message in zip(
        reversed(observations), reversed(tool_messages[1::2]), strict=True,
    ):
        items: list[dict] = []
        for item in observation.items:
            citation_id = (
                str(item.citation.citation_id) if item.citation is not None else None
            )
            shown = item.content
            if citation_id is not None:
                shown = {
                    key: value for key, value in item.content.items()
                    if key != "citation_id"
                }
                shown["ref"] = refs[citation_id]
            previous = message["content"]
            message["content"] = json.dumps([*items, shown], ensure_ascii=False)
            if fits(messages, tools, budget):
                items.append(shown)
                packed += 1
                packed_sources.extend(item.sources)
                if citation_id is not None:
                    evidence[citation_id] = item.citation
                    evidence[refs[citation_id]] = item.citation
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


def _catalog_processing_sources(
    capabilities: RuntimeCapabilities, sources: tuple[SourceRef, ...],
) -> tuple[SourceRef, ...]:
    """Attach catalog metadata sources to a model call without changing turn provenance."""
    catalog = capabilities.knowledge_catalog
    return tuple(dict.fromkeys((*(catalog.sources if catalog is not None else ()), *sources)))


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
                return registration.normalize_args(args, AgentToolContext(
                    actor, key, revision, require_time, capabilities.tool_retrieval_limit,
                ))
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

        token = gateway_attempt_guard.set(require_time)
        try:
            result = gateway.generate(messages, ProcessingContext(
                actor, f"{key}:generate:{calls}",
                sources=_catalog_processing_sources(capabilities, sources),
                expected_model_revision=revision, assistant=True,
                requires_knowledge=capabilities.requires_knowledge,
            ), tools=tools)
        finally:
            gateway_attempt_guard.reset(token)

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
