# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Data-driven provider protocols for the Model Gateway.

The registry replaces the hard-coded protocol ``Literal`` and the purpose
``if`` branches. A protocol names the LiteLLM prefix, the transport shape, the
purposes it can serve, and the tunable request parameters an administrator may
set on a model revision.
"""

import json
from dataclasses import dataclass
from typing import Literal

ProtocolClient = Literal["openai", "http_handler"]

# Tunable parameters only; messages, input, query, and documents are the
# gateway's own payload keys and must never be supplied as model defaults.
_CHAT_PARAMS = frozenset({
    "temperature", "top_p", "stop", "seed", "presence_penalty",
    "frequency_penalty", "response_format", "logit_bias",
})
_REASONING_CHAT_PARAMS = _CHAT_PARAMS | {"reasoning_effort"}
_OLLAMA_CHAT_PARAMS = frozenset({
    "temperature", "top_p", "stop", "seed", "frequency_penalty",
    "response_format", "reasoning_effort",
})
_ANTHROPIC_CHAT_PARAMS = frozenset({"temperature", "top_p", "stop", "response_format"})
_GEMINI_CHAT_PARAMS = frozenset({
    "temperature", "top_p", "stop", "seed", "presence_penalty",
    "frequency_penalty", "response_format",
})
_NVIDIA_CHAT_PARAMS = frozenset({
    "temperature", "top_p", "stop", "seed", "presence_penalty",
    "frequency_penalty", "response_format",
})
_EMBEDDING_PARAMS = frozenset({"dimensions", "encoding_format", "truncate"})
_RERANK_PARAMS = frozenset({
    "top_n", "return_documents", "rank_fields", "max_chunks_per_doc", "max_tokens_per_doc",
})
_CAPABILITY_KEYS = frozenset({"tools", "vision", "json", "rerank", "embedding"})
_MAX_PARAMS_BYTES = 4096
_MAX_CAPABILITIES_BYTES = 2048


@dataclass(frozen=True)
class ProtocolSpec:
    prefix: str
    client: ProtocolClient
    purposes: frozenset[str]
    default_base: str | None
    allowed_params: frozenset[str]
    required_params: frozenset[str]


def _spec(
    prefix: str, client: ProtocolClient, purposes: set[str], default_base: str | None,
    *, params: frozenset[str] = frozenset(),
) -> ProtocolSpec:
    return ProtocolSpec(
        prefix=prefix,
        client=client,
        purposes=frozenset(purposes),
        default_base=default_base,
        allowed_params=params,
        # Protocols may add required model settings in a later migration; none
        # are required today beyond the gateway's own payload keys.
        required_params=frozenset(),
    )


PROTOCOLS: dict[str, ProtocolSpec] = {
    "openai": _spec(
        "openai", "openai", {"LLM", "EMBEDDING", "VLM"},
        "https://api.openai.com/v1", params=_CHAT_PARAMS | _EMBEDDING_PARAMS,
    ),
    "groq": _spec(
        "groq", "http_handler", {"LLM", "VLM"},
        "https://api.groq.com/openai/v1", params=_CHAT_PARAMS,
    ),
    "deepseek": _spec(
        "deepseek", "http_handler", {"LLM"},
        "https://api.deepseek.com/v1", params=_REASONING_CHAT_PARAMS,
    ),
    # The native adapter opens module-level requests for custom model metadata.
    "ollama": _spec(
        "openai", "openai", {"LLM", "VLM"},
        "http://localhost:11434/v1", params=_OLLAMA_CHAT_PARAMS,
    ),
    "vllm": _spec(
        "hosted_vllm", "http_handler", {"LLM", "EMBEDDING", "VLM"},
        None, params=_REASONING_CHAT_PARAMS | _EMBEDDING_PARAMS | _RERANK_PARAMS,
    ),
    "huggingface": _spec(
        "openai", "openai", {"LLM"},
        "https://router.huggingface.co/v1", params=_CHAT_PARAMS,
    ),
    "nvidia_nim": _spec(
        "nvidia_nim", "openai", {"LLM", "EMBEDDING", "VLM", "RERANKER"},
        "https://integrate.api.nvidia.com/v1",
        params=_NVIDIA_CHAT_PARAMS | _EMBEDDING_PARAMS | _RERANK_PARAMS,
    ),
    "anthropic": _spec(
        "anthropic", "http_handler", {"LLM", "VLM"},
        "https://api.anthropic.com", params=_ANTHROPIC_CHAT_PARAMS,
    ),
    "gemini": _spec(
        "gemini", "http_handler", {"LLM", "EMBEDDING", "VLM"},
        "https://generativelanguage.googleapis.com",
        params=_GEMINI_CHAT_PARAMS | _EMBEDDING_PARAMS,
    ),
    "cohere": _spec(
        "cohere", "http_handler", {"EMBEDDING", "RERANKER"},
        "https://api.cohere.com", params=_EMBEDDING_PARAMS | _RERANK_PARAMS,
    ),
    "jina_ai": _spec(
        "jina_ai", "http_handler", {"EMBEDDING"},
        "https://api.jina.ai/v1", params=_EMBEDDING_PARAMS,
    ),
    "infinity": _spec(
        "infinity", "http_handler", {"EMBEDDING", "RERANKER"},
        None, params=_EMBEDDING_PARAMS | _RERANK_PARAMS,
    ),
}


def protocol_spec(name: str) -> ProtocolSpec:
    try:
        return PROTOCOLS[name]
    except KeyError:
        raise ValueError(f"unknown model protocol: {name}") from None


def supports_purpose(protocol: str, purpose: object) -> bool:
    value = getattr(purpose, "value", purpose)
    return value in protocol_spec(protocol).purposes


def litellm_model(spec: ProtocolSpec, name: str) -> str:
    """Namespace a model id with its LiteLLM provider prefix.

    The prefix is LiteLLM's provider tag; everything after the first segment is
    the provider's own model id, which may itself contain slashes (for example
    ``meta-llama/Llama-3-8B``). Never deduplicate: a name such as
    ``openai/gpt-oss-120b`` is a distinct model id on a gateway that namespaces
    its models.
    """
    return f"{spec.prefix}/{name}"


def protocol_list() -> list[dict]:
    return [
        {
            "name": name,
            "prefix": spec.prefix,
            "client": spec.client,
            "purposes": sorted(spec.purposes),
            "default_base": spec.default_base,
            "allowed_params": sorted(spec.allowed_params),
            "required_params": sorted(spec.required_params),
        }
        for name, spec in sorted(PROTOCOLS.items())
    ]


def _scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _valid_value(value: object) -> bool:
    """A scalar, a list of scalars, or one flat object of scalars/lists."""
    if _scalar(value):
        return True
    if isinstance(value, (list, tuple)):
        return all(_scalar(item) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(key, str) and (
                _scalar(item)
                or (isinstance(item, (list, tuple)) and all(_scalar(entry) for entry in item))
            )
            for key, item in value.items()
        )
    return False


def _bounded_size(value: dict, limit: int, what: str) -> None:
    size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
    if size > limit:
        raise ValueError(f"{what} is too large ({size} bytes, limit {limit})")


def validate_model_params(spec: ProtocolSpec, params: dict, purpose: object) -> dict:
    if not isinstance(params, dict):
        raise ValueError("model params must be an object")
    purpose_name = getattr(purpose, "value", purpose)
    params_by_purpose = {
        "LLM": _CHAT_PARAMS,
        "VLM": _CHAT_PARAMS,
        "EMBEDDING": _EMBEDDING_PARAMS,
        "RERANKER": _RERANK_PARAMS,
    }
    if purpose_name not in params_by_purpose:
        raise ValueError(f"unknown model purpose: {purpose_name}")
    allowed_params = spec.allowed_params & params_by_purpose[purpose_name]
    _bounded_size(params, _MAX_PARAMS_BYTES, "model params")
    for key, value in params.items():
        if not isinstance(key, str) or key not in allowed_params:
            raise ValueError(f"model parameter not allowed for {spec.prefix}: {key}")
        if not _valid_value(value):
            raise ValueError(
                f"model parameter {key} must be a scalar, a flat list, or one flat object"
            )
    return dict(params)


def validate_capabilities(capabilities: dict) -> dict:
    if not isinstance(capabilities, dict):
        raise ValueError("model capabilities must be an object")
    _bounded_size(capabilities, _MAX_CAPABILITIES_BYTES, "model capabilities")
    for key, value in capabilities.items():
        if key not in _CAPABILITY_KEYS:
            raise ValueError(f"unknown model capability: {key}")
        if not isinstance(value, bool):
            raise ValueError(f"model capability {key} must be a boolean")
    return dict(capabilities)


def model_catalog() -> dict:
    from dxos_ai.models.gateway import litellm_sdk

    litellm_sdk()
    from litellm.utils import get_bundled_model_cost_map

    return get_bundled_model_cost_map()


def derive_capabilities(
    spec: ProtocolSpec, name: str, explicit: dict, *, endpoint: str | None = None,
) -> dict:
    """Merge declared capabilities over what LiteLLM's bundled catalog knows."""
    capabilities = validate_capabilities(explicit)
    catalog = model_catalog()
    row = catalog.get(litellm_model(spec, name))
    if (
        row is None and spec.prefix == "openai"
        and spec.default_base == PROTOCOLS["openai"].default_base
        and endpoint == spec.default_base
    ):
        candidate = catalog.get(name)
        if candidate and candidate.get("litellm_provider") == spec.prefix:
            row = candidate
    row = row or {}
    if "tools" not in capabilities and isinstance(row.get("supports_function_calling"), bool):
        capabilities["tools"] = row["supports_function_calling"]
    if "vision" not in capabilities and isinstance(row.get("supports_vision"), bool):
        capabilities["vision"] = row["supports_vision"]
    return capabilities
