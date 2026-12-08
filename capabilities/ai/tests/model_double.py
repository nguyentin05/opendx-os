# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Drive ModelGateway without a network by answering each guarded HTTP attempt.

The gateway now dispatches through ``litellm.Router`` and runs every individual HTTP
attempt through ``_GuardedTransport``. A test that used to replace ``gateway.invoke``
with a ``(model, payload, before_send) -> ProviderResult`` double keeps that shape:

- ``install(monkeypatch, double)`` answers each attempt's transport from the double.
  A double that raises ``ModelError`` is a pre-send refusal (the operation stays
  unsent); any other exception is an ambiguous post-send failure (UNCERTAIN).
- ``before_admission(monkeypatch, change)`` runs ``change(state)`` between admission
  and the send, before the shared lock, so the per-attempt fence re-reads live policy.
"""

from __future__ import annotations

import httpx2

from dxos_ai.models import gateway
from dxos_ai.models.gateway import (
    ChatResult,
    EmbeddingResult,
    ModelError,
    ProviderResult,
)


def _chat_payload(binding, result: ChatResult) -> dict:
    message: dict = {"role": "assistant", "content": result.text}
    if result.tool_calls:
        message["tool_calls"] = [_tool_call(call) for call in result.tool_calls]
    payload = {
        "id": "chatcmpl-test", "object": "chat.completion", "model": binding.name,
        "choices": [{
            "index": 0,
            "finish_reason": "tool_calls" if result.tool_calls else "stop",
            "message": message,
        }],
    }
    # Omit usage entirely when the double reports no tokens, so the parsed response
    # keeps ``None`` rather than 0 (compaction treats ``0`` tokens as an invalid count).
    if result.input_tokens is not None or result.output_tokens is not None:
        payload["usage"] = {
            "prompt_tokens": result.input_tokens,
            "completion_tokens": result.output_tokens,
            "total_tokens": (result.input_tokens or 0) + (result.output_tokens or 0),
        }
    return payload


def _tool_call(call: dict) -> dict:
    """A wire-shaped tool call; tests pass bare ``{"id": ...}`` markers."""
    function = call.get("function") or {"name": "search_knowledge", "arguments": "{}"}
    return {
        "id": call.get("id") or "call-1",
        "type": call.get("type") or "function",
        "function": function,
    }


def _embedding_payload(binding, result: EmbeddingResult) -> dict:
    return {
        "object": "list", "model": binding.name,
        "data": [
            {"index": index, "embedding": vector, "object": "embedding"}
            for index, vector in enumerate(result.vectors)
        ],
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


def to_response(binding, result: ProviderResult) -> httpx2.Response:
    if isinstance(result.value, EmbeddingResult):
        return httpx2.Response(200, json=_embedding_payload(binding, result.value))
    if isinstance(result.value, ChatResult):
        return httpx2.Response(200, json=_chat_payload(binding, result.value))
    raise AssertionError(f"unsupported transport result: {result.value!r}")


def install(monkeypatch, double) -> None:
    """Answer each attempt from ``double(model, payload, before_send) -> ProviderResult``.

    The double keeps the old ``invoke`` contract:
    - returning a ``ProviderResult`` is a success;
    - raising before it calls ``before_send()`` is a pre-send refusal (unsent);
    - raising after ``before_send()`` is an ambiguous post-send failure (UNCERTAIN).
    """
    def hook(binding, state, request):
        sent = {"called": False}

        def before_send():
            sent["called"] = True

        try:
            result = double(binding, state.payload, before_send)
        except ModelError as exc:
            # A pre-send refusal: nothing left the process.
            state.sent = False
            return gateway._synthetic_response(str(exc))
        except Exception as exc:
            if not sent["called"]:
                # Raised before the request would have been sent: keep it unsent.
                state.sent = False
                return gateway._synthetic_response("MODEL_UNAVAILABLE")
            raise gateway.litellm_sdk().Timeout(
                "test transport failure", llm_provider="openai", model=binding.name,
            ) from exc
        return to_response(binding, result)

    # The RERANKER path keeps the direct ``invoke`` seam; the others go through the hook.
    monkeypatch.setattr(gateway, "invoke", double)
    monkeypatch.setattr(gateway, "_send_hook", hook)


def before_admission(monkeypatch, change) -> None:
    """Run ``change(state)`` between admission and the send, before the shared lock."""
    monkeypatch.setattr(gateway, "_pre_send_hook", change)
