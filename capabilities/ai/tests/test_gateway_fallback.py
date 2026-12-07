# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Ordered ledger-backed fallback.

A call advances to the next candidate only after the provider proved it did not
process the request. An ambiguous send, a policy refusal, a budget refusal, or a
pinned revision never falls back.
"""

import contextlib
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import httpx
import litellm
import pytest

from dxos_ai.models import gateway
from dxos_ai.models.egress import EgressDenied
from dxos_ai.models.gateway import ModelError, ModelGateway
from dxos_ai.models.registry import ModelBinding, ModelPurpose, ledger_key
from dxos_ai.security.processing import ProcessingContext

TOOLS = [{"type": "function", "function": {"name": "lookup", "parameters": {}}}]


def model(purpose=ModelPurpose.LLM, execution="HOSTED", capabilities=None, name="fake"):
    return ModelBinding(
        revision=uuid4(), purpose=purpose,
        dimension=2 if purpose == ModelPurpose.EMBEDDING else None, name=name,
        input_chars=24000, output_tokens=16, endpoint="https://models.test.invalid/v1",
        execution=execution, protocol="openai", api_key_ciphertext=None,
        capabilities=capabilities or {},
    )


def rejection(kind=litellm.BadRequestError, status=400):
    request = httpx.Request("POST", "https://models.test.invalid/v1/chat/completions")
    response = httpx.Response(status, request=request, json={"error": {"message": "no"}})
    return kind("rejected", llm_provider="openai", model="m", response=response)


def chat(text="ok"):
    return gateway.ProviderResult(gateway.ChatResult(text, [], 1, 1), 1, 1)


@pytest.fixture
def offline(monkeypatch):
    state = {
        "primary": model(), "fallbacks": [], "policy": True,
        "replies": {}, "invoked": [], "finish": [], "sleep": [],
    }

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

    def invoke(current, payload, before_send):
        before_send()
        state["invoked"].append(current.revision)
        reply = state["replies"].get(current.revision)
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            return reply(current, payload)
        return reply or chat()

    def finish(key, status, input_tokens=None, output_tokens=None):
        state["finish"].append((key, status))

    monkeypatch.setattr(gateway, "Session", lambda *args, **kwargs: FakeSession())
    monkeypatch.setattr(gateway, "engine", lambda: None)
    monkeypatch.setattr(gateway, "binding", lambda *args, **kwargs: state["primary"])
    monkeypatch.setattr(
        gateway, "fallback_bindings", lambda *args, **kwargs: state["fallbacks"],
    )
    monkeypatch.setattr(gateway, "model_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        gateway, "may_process", lambda session, current, context: state["policy"],
    )
    monkeypatch.setattr(gateway, "finish", finish)
    monkeypatch.setattr(gateway.time, "sleep", state["sleep"].append)
    monkeypatch.setattr(gateway, "retry_delay", lambda attempt: 0.0)
    monkeypatch.setattr(gateway, "invoke", invoke)
    return SimpleNamespace(state=state, monkeypatch=monkeypatch)


def run(offline, *, pinned=None, tools=None):
    context = ProcessingContext(
        None, "operation", query=False, expected_model_revision=pinned,
    )
    return ModelGateway().generate(
        [{"role": "user", "content": "hi"}], context, tools=tools,
    )


def key(position):
    return ledger_key(ModelPurpose.LLM, "operation", position)


def test_primary_ledger_key_keeps_the_legacy_identity():
    assert key(0) == sha256(b"LLM:operation").hexdigest()
    assert key(1) == sha256(b"LLM:operation:1").hexdigest()


def test_a_rejected_primary_falls_through_to_the_secondary(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    offline.state["replies"][primary.revision] = rejection()

    result = run(offline)

    assert result.text == "ok"
    assert result.revision == secondary.revision
    assert offline.state["invoked"] == [primary.revision, secondary.revision]
    assert offline.state["finish"] == [
        (key(0), "FAILED_UNSENT"), (key(1), "SUCCEEDED"),
    ]


def test_an_uncertain_primary_never_falls_back(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    offline.state["replies"][primary.revision] = httpx.ConnectError("reset")

    with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
        run(offline)

    assert offline.state["invoked"] == [primary.revision]
    assert offline.state["finish"] == [(key(0), "UNCERTAIN")]


def test_a_wrapped_egress_denial_is_unsent_and_never_falls_back(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]

    def deny_connection(current, payload, before_send):
        before_send()
        offline.state["invoked"].append(current.revision)
        try:
            raise EgressDenied("model egress denied")
        except EgressDenied as error:
            raise httpx.ConnectError("connect denied") from error

    offline.monkeypatch.setattr(gateway, "invoke", deny_connection)

    with pytest.raises(ModelError, match="MODEL_DESTINATION_DENIED"):
        run(offline)

    assert offline.state["invoked"] == [primary.revision]
    assert offline.state["finish"] == [(key(0), "FAILED_UNSENT")]


def test_egress_denial_after_an_allowed_connection_is_uncertain(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    denials = []

    def deny_after_connection(current, payload, before_send):
        before_send()
        offline.state["invoked"].append(current.revision)
        denied = EgressDenied("model egress denied", previous_connection=True)
        denials.append(denied)
        assert denied.previous_connection is True
        try:
            raise denied
        except EgressDenied as error:
            raise httpx.ConnectError("connect denied") from error

    offline.monkeypatch.setattr(gateway, "invoke", deny_after_connection)

    with pytest.raises(ModelError, match="MODEL_CALL_UNCERTAIN"):
        run(offline)

    assert offline.state["invoked"] == [primary.revision]
    assert offline.state["finish"] == [(key(0), "UNCERTAIN")]
    assert denials and denials[0].previous_connection


def test_a_policy_refusal_never_falls_back(offline):
    offline.state["fallbacks"] = [model()]
    offline.state["policy"] = False

    with pytest.raises(ModelError, match="MODEL_PROCESSING_DENIED"):
        run(offline)

    assert offline.state["invoked"] == []
    assert offline.state["finish"] == []


def test_a_pinned_revision_never_falls_back(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    offline.state["replies"][primary.revision] = rejection()

    with pytest.raises(ModelError, match="MODEL_UNAVAILABLE"):
        run(offline, pinned=primary.revision)

    assert offline.state["invoked"] == [primary.revision]


def test_a_retry_exhausted_primary_falls_back(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    offline.state["replies"][primary.revision] = rejection(
        litellm.InternalServerError, 503,
    )

    result = run(offline)

    assert result.revision == secondary.revision
    assert offline.state["invoked"] == [
        primary.revision, primary.revision, primary.revision, secondary.revision,
    ]
    assert offline.state["finish"] == [
        (key(0), "FAILED_UNSENT"), (key(1), "SUCCEEDED"),
    ]


def test_a_capability_mismatch_falls_back_without_opening_a_ledger_entry(offline):
    primary = model(capabilities={"tools": False}, name="no-tools")
    secondary = model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]

    result = run(offline, tools=TOOLS)

    assert result.revision == secondary.revision
    assert offline.state["invoked"] == [secondary.revision]
    assert offline.state["finish"] == [(key(1), "SUCCEEDED")]


def test_a_fallback_in_another_execution_tier_is_skipped(offline):
    primary, hosted, local = model(), model(), model(execution="LOCAL")
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [local, hosted]
    offline.state["replies"][primary.revision] = rejection()

    result = run(offline)

    assert result.revision == hosted.revision
    assert offline.state["invoked"] == [primary.revision, hosted.revision]


def test_the_shared_deadline_stops_before_the_next_candidate(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    clock = SimpleNamespace(now=0.0)
    offline.monkeypatch.setattr(gateway.time, "monotonic", lambda: clock.now)
    offline.monkeypatch.setattr(gateway, "model_timeout", lambda: 1.0)

    def slow_rejection(current, payload):
        clock.now = 2.0
        raise rejection()

    offline.state["replies"][primary.revision] = slow_rejection

    with pytest.raises(ModelError, match="MODEL_UNAVAILABLE"):
        run(offline)

    assert offline.state["invoked"] == [primary.revision]


def test_two_rejections_report_the_last_provider_error(offline):
    primary, secondary = model(), model()
    offline.state["primary"] = primary
    offline.state["fallbacks"] = [secondary]
    offline.state["replies"][primary.revision] = rejection()
    offline.state["replies"][secondary.revision] = rejection(
        litellm.ContextWindowExceededError, 400,
    )

    with pytest.raises(ModelError, match="MODEL_INPUT_TOO_LARGE"):
        run(offline)

    assert offline.state["invoked"] == [primary.revision, secondary.revision]
    assert offline.state["finish"] == [
        (key(0), "FAILED_UNSENT"), (key(1), "FAILED_UNSENT"),
    ]
