# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Declared capability gates and the resolved revision on a chat result.

A model revision may declare capabilities it does not have; the gateway refuses
the request before it opens a ledger entry or sends anything. An undeclared
capability is unknown, so the provider remains the final authority.
"""

import contextlib
from types import SimpleNamespace
from uuid import uuid4

import pytest

from dxos_ai.models import gateway
from dxos_ai.models.gateway import ModelError, ModelGateway
from dxos_ai.models.registry import ModelBinding, ModelPurpose
from dxos_ai.security.processing import ProcessingContext


def bound(purpose=ModelPurpose.LLM, capabilities=None):
    return ModelBinding(
        revision=uuid4(), purpose=purpose,
        dimension=2 if purpose == ModelPurpose.EMBEDDING else None, name="fake",
        input_chars=24000, output_tokens=16, endpoint="https://models.test.invalid/v1",
        execution="HOSTED", protocol="openai", api_key_ciphertext=None,
        capabilities=capabilities or {},
    )


@pytest.fixture
def offline(monkeypatch):
    events = {"invoke": 0, "finish": [], "model": None}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def begin(self):
            return contextlib.nullcontext()

        def scalar(self, *args, **kwargs):
            return True

        def execute(self, *args, **kwargs):
            return None

    def invoke(model, payload, before_send):
        events["invoke"] += 1
        before_send()
        return gateway.ProviderResult(gateway.ChatResult("ok", [], 1, 1), 1, 1)

    def finish(key, state, input_tokens=None, output_tokens=None):
        events["finish"].append(state)

    monkeypatch.setattr(gateway, "Session", lambda *args, **kwargs: FakeSession())
    monkeypatch.setattr(gateway, "engine", lambda: None)
    monkeypatch.setattr(gateway, "binding", lambda *args, **kwargs: events["model"])
    monkeypatch.setattr(gateway, "fallback_bindings", lambda *args, **kwargs: [])
    monkeypatch.setattr(gateway, "model_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(gateway, "may_process", lambda *args, **kwargs: True)
    monkeypatch.setattr(gateway, "finish", finish)
    monkeypatch.setattr(gateway, "invoke", invoke)
    return SimpleNamespace(
        events=events, bind=lambda model: events.update(model=model),
    )


def run(offline, purpose=ModelPurpose.LLM, tools=None, capabilities=None):
    offline.bind(bound(purpose, capabilities))
    context = ProcessingContext(None, str(uuid4()), query=False)
    if purpose == ModelPurpose.VLM:
        return ModelGateway().vision(b"opaque test image", "describe", context)
    return ModelGateway().generate(
        [{"role": "user", "content": "hi"}], context, tools=tools,
    )


TOOLS = [{"type": "function", "function": {"name": "lookup", "parameters": {}}}]


def test_tools_are_refused_when_the_model_declares_no_tool_support(offline):
    with pytest.raises(ModelError, match="MODEL_CAPABILITY_UNSUPPORTED"):
        run(offline, tools=TOOLS, capabilities={"tools": False})
    assert offline.events["invoke"] == 0
    # Fail fast: no ledger entry is opened for a request the model cannot serve.
    assert offline.events["finish"] == []


def test_tools_reach_a_model_that_declares_tool_support(offline):
    result = run(offline, tools=TOOLS, capabilities={"tools": True})
    assert result.text == "ok"
    assert offline.events["invoke"] == 1


def test_an_undeclared_tool_capability_is_left_to_the_provider(offline):
    result = run(offline, tools=TOOLS, capabilities={})
    assert result.text == "ok"
    assert offline.events["invoke"] == 1


def test_no_tools_are_allowed_even_when_the_model_declares_none(offline):
    result = run(offline, tools=None, capabilities={"tools": False})
    assert result.text == "ok"


def test_vision_is_refused_when_the_model_declares_no_vision_support(offline):
    with pytest.raises(ModelError, match="MODEL_CAPABILITY_UNSUPPORTED"):
        run(offline, purpose=ModelPurpose.VLM, capabilities={"vision": False})
    assert offline.events["invoke"] == 0


def test_vision_reaches_a_model_that_declares_vision_support(offline):
    result = run(offline, purpose=ModelPurpose.VLM, capabilities={"vision": True})
    assert result.text == "ok"
    assert offline.events["invoke"] == 1


def test_chat_result_carries_the_resolved_revision(offline):
    model = bound(ModelPurpose.LLM, {"tools": True})
    offline.bind(model)
    result = ModelGateway().generate(
        [{"role": "user", "content": "hi"}],
        ProcessingContext(None, str(uuid4()), query=False),
    )
    assert result.revision == model.revision
