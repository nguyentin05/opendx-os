# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""The data-driven protocol registry that replaces hard-coded provider branches."""

from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from dxos_ai.models import protocols
from dxos_ai.models.protocols import (
    PROTOCOLS,
    ProtocolSpec,
    derive_capabilities,
    litellm_model,
    protocol_list,
    protocol_spec,
    supports_purpose,
    validate_capabilities,
    validate_model_params,
)
from dxos_ai.models.registry import ModelPurpose, ProviderInput


def test_unknown_protocol_is_rejected():
    with pytest.raises(ValueError, match="unknown model protocol"):
        protocol_spec("not-a-protocol")


def test_every_protocol_has_a_nonempty_prefix():
    prefixes = [spec.prefix for spec in PROTOCOLS.values()]
    assert all(prefixes)


def test_every_protocol_has_at_least_one_purpose():
    assert all(spec.purposes for spec in PROTOCOLS.values())
    for name, spec in PROTOCOLS.items():
        assert spec.purposes <= {purpose.value for purpose in ModelPurpose}, name


@pytest.mark.parametrize(("protocol", "purpose", "expected"), [
    ("openai", ModelPurpose.LLM, True),
    ("openai", ModelPurpose.EMBEDDING, True),
    ("openai", ModelPurpose.VLM, True),
    ("huggingface", ModelPurpose.LLM, True),
    ("huggingface", ModelPurpose.EMBEDDING, False),
    ("ollama", ModelPurpose.EMBEDDING, False),
    ("cohere", ModelPurpose.RERANKER, True),
    ("cohere", ModelPurpose.EMBEDDING, False),
    ("cohere", ModelPurpose.LLM, False),
    ("infinity", ModelPurpose.RERANKER, True),
    ("infinity", ModelPurpose.EMBEDDING, True),
    ("nvidia_nim", ModelPurpose.RERANKER, True),
    ("vllm", ModelPurpose.RERANKER, False),
    ("anthropic", ModelPurpose.LLM, True),
    ("anthropic", ModelPurpose.EMBEDDING, False),
    ("gemini", ModelPurpose.VLM, True),
    ("gemini", ModelPurpose.RERANKER, False),
    ("deepseek", ModelPurpose.RERANKER, False),
])
def test_purpose_matrix(protocol, purpose, expected):
    assert supports_purpose(protocol, purpose) is expected


def test_litellm_model_keeps_the_provider_namespace():
    spec = protocol_spec("openai")
    assert litellm_model(spec, "gpt-4o") == "openai/gpt-4o"
    assert litellm_model(protocol_spec("vllm"), "meta-llama/Llama-3-8B") == (
        "hosted_vllm/meta-llama/Llama-3-8B"
    )
    # A slash in the model id is part of the provider's model name.
    assert litellm_model(protocol_spec("groq"), "openai/gpt-oss-120b") == (
        "groq/openai/gpt-oss-120b"
    )
    assert litellm_model(spec, "openai/gpt-4o") == "openai/openai/gpt-4o"


def test_protocol_list_exposes_the_admin_shape():
    rows = protocol_list()
    assert {row["name"] for row in rows} == set(PROTOCOLS)
    row = next(item for item in rows if item["name"] == "cohere")
    assert row["purposes"] == ["RERANKER"]
    assert row["default_base"] == "https://api.cohere.com"
    assert row["client"] == "http_handler"
    assert "top_n" in row["allowed_params"]
    gemini = next(item for item in rows if item["name"] == "gemini")
    assert gemini["default_base"] == "https://generativelanguage.googleapis.com/v1beta"


def test_protocol_clients_and_unverified_purposes_are_explicit():
    for name in ("groq", "deepseek", "vllm"):
        assert protocol_spec(name).client == "http_handler"
    assert protocol_spec("ollama").client == "openai"
    assert protocol_spec("ollama").default_base == "http://localhost:11434/v1"
    assert protocol_spec("huggingface").prefix == "openai"
    assert protocol_spec("huggingface").client == "openai"
    assert protocol_spec("huggingface").purposes == frozenset({"LLM"})
    assert "EMBEDDING" not in protocol_spec("ollama").purposes


def test_model_params_are_restricted_to_the_model_purpose():
    with pytest.raises(ValueError, match="temperature"):
        validate_model_params(protocol_spec("openai"), {"temperature": 0.2}, "EMBEDDING")
    assert validate_model_params(
        protocol_spec("openai"), {"dimensions": 768}, "EMBEDDING",
    ) == {"dimensions": 768}
    with pytest.raises(ValueError, match="dimensions"):
        validate_model_params(protocol_spec("cohere"), {"dimensions": 768}, "RERANKER")


def test_model_params_accept_bounded_scalars_and_flat_objects():
    spec = protocol_spec("openai")
    assert validate_model_params(spec, {}, "LLM") == {}
    accepted = {"temperature": 0.2, "stop": ["END"], "response_format": {"type": "json_object"}}
    assert validate_model_params(spec, accepted, "LLM") == accepted


@pytest.mark.parametrize("params", [
    {"unknown_option": True},
    {"temperature": {"nested": {"too": "deep"}}},
    {"temperature": [[1]]},
    {"messages": [{"role": "user"}]},
])
def test_model_params_reject_unknown_or_too_deep_values(params):
    with pytest.raises(ValueError):
        validate_model_params(protocol_spec("openai"), params, "LLM")


def test_model_params_reject_an_oversized_object():
    spec = protocol_spec("openai")
    with pytest.raises(ValueError, match="too large"):
        validate_model_params(spec, {"stop": ["x" * 4096]}, "LLM")


def test_model_params_reject_rerank_options_on_a_chat_protocol():
    with pytest.raises(ValueError, match="top_n"):
        validate_model_params(protocol_spec("openai"), {"top_n": 3}, "LLM")
    assert validate_model_params(protocol_spec("cohere"), {"top_n": 3}, "RERANKER") == {"top_n": 3}
    assert validate_model_params(
        protocol_spec("nvidia_nim"), {"top_n": 3}, "RERANKER"
    ) == {"top_n": 3}


@pytest.mark.parametrize("param", ["logit_bias", "presence_penalty", "seed"])
def test_anthropic_rejects_unsupported_chat_params(param):
    with pytest.raises(ValueError, match=param):
        validate_model_params(protocol_spec("anthropic"), {param: 1}, "LLM")


def test_max_tokens_cannot_be_configured_as_a_model_default():
    with pytest.raises(ValueError, match="max_tokens"):
        validate_model_params(protocol_spec("openai"), {"max_tokens": 32}, "LLM")


def test_capabilities_are_boolean_and_bounded():
    assert validate_capabilities({"tools": True, "vision": False}) == {
        "tools": True, "vision": False,
    }
    with pytest.raises(ValueError):
        validate_capabilities({"tools": "yes"})
    with pytest.raises(ValueError):
        validate_capabilities({"unknown": True})
    with pytest.raises(ValueError):
        validate_capabilities({"vision": True, "x": "y" * 4096})


def test_derive_capabilities_merges_the_catalog_under_explicit_values(monkeypatch):
    monkeypatch.setattr(protocols, "model_catalog", lambda: {
        "openai/gpt-test": {
            "supports_function_calling": True,
            "supports_vision": True,
        },
    })
    spec = protocol_spec("openai")
    assert derive_capabilities(spec, "gpt-test", {}) == {"tools": True, "vision": True}
    assert derive_capabilities(spec, "gpt-test", {"vision": False}) == {
        "tools": True, "vision": False,
    }
    assert derive_capabilities(spec, "unknown-model", {"tools": False}) == {"tools": False}


def test_derive_capabilities_does_not_match_an_unqualified_model_name(monkeypatch):
    monkeypatch.setattr(protocols, "model_catalog", lambda: {
        "gpt-test": {"litellm_provider": "openai", "supports_vision": False},
    })
    assert derive_capabilities(protocol_spec("openai"), "gpt-test", {}) == {}
    ollama = protocol_spec("ollama")
    assert derive_capabilities(
        ollama, "gpt-test", {}, endpoint=ollama.default_base,
    ) == {}


def test_derive_capabilities_uses_bare_openai_catalog_only_for_default_endpoint(monkeypatch):
    monkeypatch.setattr(protocols, "model_catalog", lambda: {
        "gpt-test": {"litellm_provider": "openai", "supports_vision": True},
    })
    spec = protocol_spec("openai")
    assert derive_capabilities(
        spec, "gpt-test", {}, endpoint=spec.default_base,
    ) == {"vision": True}
    assert derive_capabilities(
        spec, "gpt-test", {}, endpoint="https://models.example/v1",
    ) == {}


def test_slot_execution_change_with_existing_fallbacks_returns_409(monkeypatch):
    from dxos_ai.models import registry

    class Session:
        committed = False

        def execute(self, *args, **kwargs):
            return self

        def scalars(self):
            return iter(["HOSTED"])

        def commit(self):
            self.committed = True

    session = Session()
    monkeypatch.setattr(registry, "write_access", lambda *args: None)
    monkeypatch.setattr(registry, "binding", lambda *args: type("Model", (), {
        "execution": "LOCAL",
    })())
    monkeypatch.setattr(registry, "fresh_probe", lambda *args: True)
    monkeypatch.setattr(registry, "audit", lambda *args, **kwargs: None)

    with pytest.raises(HTTPException) as error:
        registry.select_model(
            ModelPurpose.LLM, registry.SlotInput(revision=uuid4()), None, session,
        )
    assert error.value.status_code == 409
    assert session.committed is False


def test_provider_input_accepts_only_registered_protocols():
    accepted = ProviderInput.model_validate({
        "name": "p", "execution": "HOSTED", "endpoint": "https://example.test/v1",
        "protocol": "anthropic",
    })
    assert accepted.protocol == "anthropic"
    with pytest.raises(ValidationError):
        ProviderInput.model_validate({
            "name": "p", "execution": "HOSTED", "endpoint": "https://example.test/v1",
            "protocol": "not-a-protocol",
        })


def test_protocol_spec_is_frozen():
    spec = ProtocolSpec(
        prefix="x", client="openai", purposes=frozenset({"LLM"}), default_base=None,
        allowed_params=frozenset(), required_params=frozenset(),
    )
    with pytest.raises(Exception):
        spec.prefix = "y"
