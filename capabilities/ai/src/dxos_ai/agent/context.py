# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy.orm import Session
from tiktoken import encoding_name_for_model

from dxos_ai.agent.prompts import assistant_prompt
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    ModelBinding,
    ModelPurpose,
    ProcessingConfigurationError,
    binding,
    model_lock,
    read_assistant_settings,
    read_processing_settings,
)
from dxos_ai.security.identity import Actor, holds_role

_WINDOW_RESERVE = 256
_BUNDLED_ENCODINGS = {"cl100k_base", "o200k_base"}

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
class Budget:
    input_tokens: int
    input_chars: int
    model_revision: UUID
    model_name: str
    output_tokens: int = field(default=1024, kw_only=True)
    _encoding: str | None = field(default=None, kw_only=True, repr=False)


@dataclass(frozen=True)
class RuntimeCapabilities:
    budget: Budget
    knowledge_available: bool


def generation_messages(
    query: str, memory: Sequence[dict] = (), observations: Sequence[dict] = (),
) -> list[dict]:
    return [
        {"role": "system", "content": assistant_prompt(True)}, *memory,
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
    model = binding(session, ModelPurpose.LLM)
    if model is None:
        raise ModelError("MODEL_UNAVAILABLE")
    budget = budget_for(model, settings.working_context_limit)
    if model.execution == "LOCAL":
        return RuntimeCapabilities(budget, True)
    try:
        policy = read_processing_settings(session)
    except ProcessingConfigurationError:
        return RuntimeCapabilities(budget, False)
    knowledge_available = policy.allow_hosted_personal or policy.allow_hosted_application
    return RuntimeCapabilities(budget, knowledge_available)


def _model_catalog() -> dict:
    # LiteLLM loads its cost map during import, even when only using its tokenizer.
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_MODE"] = "PRODUCTION"
    import litellm
    from litellm.utils import get_bundled_model_cost_map

    litellm.telemetry = False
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


def budget_for(model: ModelBinding, working_context_limit: int) -> Budget:
    limit = working_context_limit
    encoding = None
    # An OpenAI-compatible endpoint can serve a different model under the same name.
    if (
        model.execution == "HOSTED" and model.protocol == "openai"
        and _direct_openai_endpoint(model.endpoint)
    ):
        row = _model_catalog().get(model.name, {})
        if row.get("litellm_provider") == "openai" and row.get("mode") == "chat":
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
        output_tokens=model.output_tokens, _encoding=encoding,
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
    return tokens * 5 >= budget.input_tokens * 4 or chars * 5 >= budget.input_chars * 4


def compaction_target(budget: Budget) -> Budget:
    return replace(
        budget, input_tokens=budget.input_tokens // 2, input_chars=budget.input_chars // 2,
    )
