# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cache, cached_property
from urllib.parse import urlsplit
from uuid import UUID

from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from sqlalchemy.orm import Session
from tiktoken import encoding_name_for_model

from dxos_ai.agent.prompts import assistant_prompt
from dxos_ai.agent.skill_registry import SkillConfigurationError, discover_skills
from dxos_ai.agent.tools import ToolAvailability, ToolRegistration, resolve_tools
from dxos_ai.knowledge.catalog import KnowledgeCatalog, build_knowledge_catalog
from dxos_ai.models.protocols import litellm_model, protocol_spec
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    ModelBinding,
    ModelPurpose,
    binding,
    model_lock,
    read_assistant_settings,
)
from dxos_ai.security.identity import Actor, holds_role
from dxos_ai.security.processing import knowledge_available

_WINDOW_RESERVE = 256
_BUNDLED_ENCODINGS = {"cl100k_base", "o200k_base"}
DEFAULT_TOOL_INLINE_RESULT_MAX_BYTES = 1024
DEFAULT_COMPACTION_TRIGGER_RATIO = 0.8
DEFAULT_COMPACTION_TARGET_RATIO = 0.5
DEFAULT_MAX_TOOL_CALLS_PER_TURN = 2
DEFAULT_RECURSION_LIMIT = 12
DEFAULT_TOOL_RETRIEVAL_LIMIT = 5


@dataclass(frozen=True)
class Budget:
    input_tokens: int
    input_chars: int
    model_revision: UUID
    model_name: str
    output_tokens: int = field(default=1024, kw_only=True)
    compaction_trigger_ratio: float = field(
        default=DEFAULT_COMPACTION_TRIGGER_RATIO, kw_only=True,
    )
    compaction_target_ratio: float = field(
        default=DEFAULT_COMPACTION_TARGET_RATIO, kw_only=True,
    )
    _encoding: str | None = field(default=None, kw_only=True, repr=False)


@dataclass(frozen=True)
class RuntimeCapabilities:
    budget: Budget
    tools: tuple[BaseTool, ...]
    memory_allowed: bool
    requires_knowledge: bool
    max_tool_calls_per_turn: int = DEFAULT_MAX_TOOL_CALLS_PER_TURN
    recursion_limit: int = DEFAULT_RECURSION_LIMIT
    tool_retrieval_limit: int = DEFAULT_TOOL_RETRIEVAL_LIMIT
    tool_inline_result_max_bytes: int = DEFAULT_TOOL_INLINE_RESULT_MAX_BYTES
    tool_registrations: tuple[ToolRegistration, ...] = ()
    knowledge_catalog: KnowledgeCatalog | None = None

    @cached_property
    def tool_schemas(self) -> list[dict] | None:
        return [convert_to_openai_tool(tool) for tool in self.tools] or None

    @cached_property
    def tool_names(self) -> frozenset[str]:
        return frozenset(tool.name for tool in self.tools)


def generation_messages(
    capabilities: RuntimeCapabilities, query: str,
    memory: Sequence[dict] = (), observations: Sequence[dict] = (),
) -> list[dict]:
    return [
        {
            "role": "system",
            "content": assistant_prompt(
                query, capabilities.tool_names, capabilities.knowledge_catalog,
            ),
        }, *memory,
        {"role": "user", "content": query}, *observations,
    ]


def load_capabilities(session: Session, actor: Actor) -> RuntimeCapabilities:
    from dxos_ai.models.gateway import ModelError

    model_lock(session, shared=True)
    if actor is None or not holds_role(session, actor, lock=True):
        raise ModelError("MODEL_PROCESSING_DENIED")
    try:
        settings = read_assistant_settings(session)
    except AssistantConfigurationError:
        raise ModelError("ASSISTANT_UNAVAILABLE") from None
    try:
        discover_skills()
    except SkillConfigurationError:
        raise ModelError("ASSISTANT_UNAVAILABLE") from None
    model = binding(session, ModelPurpose.LLM)
    if model is None:
        raise ModelError("MODEL_UNAVAILABLE")
    budget = budget_for(
        model, settings.working_context_limit,
        compaction_trigger_ratio=settings.compaction_trigger_ratio,
        compaction_target_ratio=settings.compaction_target_ratio,
    )
    registrations = resolve_tools(ToolAvailability(session, actor, model))
    tools = tuple(registration.tool for registration in registrations)
    # Existing hosted policy gates conversation memory even when it has no source references.
    memory_allowed = knowledge_available(session, model)
    catalog = (
        build_knowledge_catalog(session, actor)
        if any(registration.tool.name == "search_knowledge" for registration in registrations)
        else None
    )
    return RuntimeCapabilities(
        budget, tools=tools, memory_allowed=memory_allowed,
        requires_knowledge=memory_allowed or any(
            registration.requires_knowledge for registration in registrations
        ),
        max_tool_calls_per_turn=settings.max_tool_calls_per_turn,
        recursion_limit=settings.recursion_limit,
        tool_retrieval_limit=settings.tool_retrieval_limit,
        tool_inline_result_max_bytes=settings.tool_inline_result_max_bytes,
        tool_registrations=registrations,
        knowledge_catalog=catalog,
    )


@cache
def _model_catalog() -> dict:
    # Read once per process; the gateway owns the LiteLLM setup (offline cost map, no telemetry).
    from dxos_ai.models.gateway import litellm_sdk

    litellm_sdk()
    from litellm.utils import get_bundled_model_cost_map

    return get_bundled_model_cost_map()


def _direct_openai_endpoint(endpoint: str) -> bool:
    try:
        url = urlsplit(endpoint)
        return (
            url.scheme == "https" and url.hostname == "api.openai.com"
            and url.port in (None, 443) and url.path == "/v1"
            and url.username is None and url.password is None and not (url.query or url.fragment)
        )
    except ValueError:
        return False


def budget_for(
    model: ModelBinding, working_context_limit: int, *,
    compaction_trigger_ratio: float = DEFAULT_COMPACTION_TRIGGER_RATIO,
    compaction_target_ratio: float = DEFAULT_COMPACTION_TARGET_RATIO,
) -> Budget:
    limit = working_context_limit
    encoding = None
    # An OpenAI-compatible endpoint can serve a different model under the same name.
    if model.execution == "HOSTED" and _direct_openai_endpoint(model.endpoint):
        spec = protocol_spec(model.protocol)
        row = (
            _model_catalog().get(litellm_model(spec, model.name))
            or _model_catalog().get(model.name, {})
        )
        if row.get("litellm_provider") == spec.prefix and row.get("mode") == "chat":
            window = row.get("max_input_tokens")
            if type(window) is int and window > 0:
                # The input cap is also a conservative shared window when total is unspecified.
                limit = min(limit, window - model.output_tokens - _WINDOW_RESERVE)
            try:
                name = encoding_name_for_model(model.name)
            except KeyError:
                pass
            else:
                if name in _BUNDLED_ENCODINGS:
                    encoding = name
    return Budget(
        max(0, limit), model.input_chars, model.revision, model.name,
        output_tokens=model.output_tokens,
        compaction_trigger_ratio=compaction_trigger_ratio,
        compaction_target_ratio=compaction_target_ratio,
        _encoding=encoding,
    )


@cache
def _bundled_tokenizer(encoding: str):
    from litellm.litellm_core_utils.tokenizer import OpenAIEncoding

    return OpenAIEncoding.from_tiktoken(encoding)


def _count_tokens(serialized: str, encoding: str) -> int:
    # Use the bundled native codec directly, bypassing downloads and sampled counts.
    return _bundled_tokenizer(encoding).count(serialized)


def estimate_tokens(value: str, budget: Budget) -> int:
    tokens = 0
    if budget._encoding is not None:
        try:
            tokens = _count_tokens(value, budget._encoding)
        except Exception:
            pass
    return tokens if tokens > 0 else len(value.encode("utf-8", errors="backslashreplace"))


def measure_payload(
    messages: list[dict], tools: list[dict] | None, budget: Budget,
) -> tuple[int, int]:
    payload = {"messages": messages}
    if tools:
        payload["tools"] = tools
    serialized = json.dumps(payload, ensure_ascii=False)
    # Reserve for provider chat and schema framing on top of the serialized estimate.
    return estimate_tokens(serialized, budget) + 128 + 16 * len(messages), len(serialized)


def fits(messages: list[dict], tools: list[dict] | None, budget: Budget) -> bool:
    if budget.input_tokens <= 0 or budget.input_chars <= 0:
        return False
    tokens, chars = measure_payload(messages, tools, budget)
    return tokens <= budget.input_tokens and chars <= budget.input_chars


def needs_compaction(messages: list[dict], tools: list[dict] | None, budget: Budget) -> bool:
    tokens, chars = measure_payload(messages, tools, budget)
    trigger = budget.compaction_trigger_ratio
    return tokens >= budget.input_tokens * trigger or chars >= budget.input_chars * trigger


def compaction_target(budget: Budget) -> Budget:
    return replace(
        budget,
        input_tokens=int(budget.input_tokens * budget.compaction_target_ratio),
        input_chars=int(budget.input_chars * budget.compaction_target_ratio),
    )
