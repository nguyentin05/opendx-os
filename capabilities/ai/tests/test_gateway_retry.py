# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Offline retry behaviour of the Model Gateway.

Only provider *rejections* are retried: a response proved the provider answered
without processing the call. Timeouts and connection failures stay ambiguous and
are never resent. No database, network, or live endpoint is touched here.
"""

import contextlib
from types import SimpleNamespace
from uuid import uuid4

import httpx
import litellm
import pytest

from dxos_ai.models import gateway
from dxos_ai.models.gateway import ModelError, ModelGateway
from dxos_ai.models.registry import DeploymentBinding, ModelBinding, ModelPurpose, ModelRevision
from dxos_ai.security.processing import ProcessingContext


def _request():
    return httpx.Request("POST", "https://models.test.invalid/v1/chat/completions")


def response(status):
    return httpx.Response(status, request=_request())


def rejection(kind, status, message="rejected", code=None):
    body = {"error": {"message": message}}
    if code is not None:
        body["error"]["code"] = code
    resp = httpx.Response(status, request=_request(), json=body)
    if kind is litellm.ContextWindowExceededError:
        return kind(message, "m", "openai", response=resp)
    if kind is litellm.ContentPolicyViolationError:
        return kind(message, "m", "openai", response=resp)
    return kind(message, llm_provider="openai", model="m", response=resp)


def model(purpose=ModelPurpose.LLM):
    return ModelBinding(
        revision=uuid4(), purpose=purpose,
        dimension=2 if purpose == ModelPurpose.EMBEDDING else None, name="fake",
        input_chars=24000, output_tokens=16, endpoint="https://models.test.invalid/v1",
        execution="HOSTED", protocol="openai", api_key_ciphertext=None,
    )


def chat(text):
    return gateway.ProviderResult(gateway.ChatResult(text, [], 1, 1), 1, 1)


@pytest.fixture
def offline(monkeypatch):
    """Drive ModelGateway.call without a database or network."""
    events = {"finish": [], "sleep": [], "invoke": 0, "replies": []}
    bound = model()
    revision = ModelRevision(
        revision=bound.revision, purpose=bound.purpose, dimension=bound.dimension,
        name=bound.name, input_chars=bound.input_chars, output_tokens=bound.output_tokens,
    )
    deployment = DeploymentBinding(
        deployment_id=uuid4(), provider_id=uuid4(), endpoint=bound.endpoint,
        execution=bound.execution, protocol=bound.protocol,
        api_key_ciphertext=bound.api_key_ciphertext,
        weight=1, priority=0, rpm=None, tpm=None,
    )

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

    class FakeRouter:
        def get_available_deployment(self, model=None, request_kwargs=None):
            return {
                "model_info": {"id": str(deployment.deployment_id)},
                "litellm_params": {"api_base": deployment.endpoint},
            }

        def deployment_callback_on_failure(self, *args, **kwargs):
            return False

    def finish(key, state, input_tokens=None, output_tokens=None):
        events["finish"].append(state)

    def invoke(current, payload, before_send):
        events["invoke"] += 1
        before_send()
        reply = events["replies"].pop(0) if events["replies"] else chat("ok")
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(gateway, "Session", lambda *args, **kwargs: FakeSession())
    monkeypatch.setattr(gateway, "engine", lambda: None)
    monkeypatch.setattr(gateway, "bindings", lambda *args, **kwargs: (revision, [deployment]))
    monkeypatch.setattr(
        gateway, "eligible_deployments", lambda *args, **kwargs: [deployment],
    )
    monkeypatch.setattr(gateway, "model_lock", lambda *args, **kwargs: None)
    monkeypatch.setattr(gateway, "may_process", lambda *args, **kwargs: True)
    monkeypatch.setattr(gateway, "_router_for", lambda *args, **kwargs: FakeRouter())
    monkeypatch.setattr(gateway, "finish", finish)
    monkeypatch.setattr(gateway.time, "sleep", events["sleep"].append)
    monkeypatch.setattr(gateway, "invoke", invoke)
    return SimpleNamespace(events=events, bound=bound)


def run(offline, *replies, **kwargs):
    offline.events["replies"] = list(replies)
    return ModelGateway().generate(
        [{"role": "user", "content": "hi"}],
        ProcessingContext(None, str(uuid4()), query=False), **kwargs,
    )


def transient(kind=litellm.InternalServerError, status=500):
    return rejection(kind, status)


def test_num_retries_is_zero_on_every_litellm_call(monkeypatch):
    seen = {}

    class FakeLitellm:
        def completion(self, **kwargs):
            seen["completion"] = kwargs
            message = SimpleNamespace(content="hi", tool_calls=None)
            return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)

        def embedding(self, **kwargs):
            seen["embedding"] = kwargs
            return SimpleNamespace(data=[{"index": 0, "embedding": [1.0, 0.0]}], usage=None)

    monkeypatch.setattr(gateway, "litellm_sdk", lambda: FakeLitellm())
    monkeypatch.setattr(gateway, "resolve_destination", lambda binding: "192.0.2.1")
    monkeypatch.setattr(gateway, "fernet", lambda: None)
    monkeypatch.setattr(gateway, "destination_guard", lambda *args: (lambda request: None))

    gateway.invoke(model(), {"messages": [{"role": "user", "content": "hi"}]}, lambda: None)
    gateway.invoke(model(ModelPurpose.EMBEDDING), {"input": ["x"]}, lambda: None)

    assert seen["completion"]["num_retries"] == 0
    assert seen["embedding"]["num_retries"] == 0
    assert seen["completion"]["fallbacks"] == []


@pytest.mark.parametrize("error", [
    rejection(litellm.RateLimitError, 429),
    rejection(litellm.ServiceUnavailableError, 503),
    rejection(litellm.InternalServerError, 500),
    rejection(litellm.BadGatewayError, 502),
])
def test_transient_rejection_retries_then_succeeds(offline, error):
    assert run(offline, error, error, chat("ok")).text == "ok"
    assert offline.events["invoke"] == 3
    assert len(offline.events["sleep"]) == 2
    assert 0.2 <= offline.events["sleep"][0] <= 0.3
    assert 0.4 <= offline.events["sleep"][1] <= 0.5
    assert offline.events["finish"] == ["SUCCEEDED"]


def test_transient_rejection_exhausts_three_attempts(offline):
    with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
        run(offline, transient(), transient(), transient())
    assert offline.events["invoke"] == 3
    # Every answer was a rejection, so nothing was processed and the batch may be
    # retried later under a new operation key.
    assert offline.events["finish"] == ["FAILED_UNSENT"]


@pytest.mark.parametrize(("error", "reason"), [
    (rejection(litellm.RateLimitError, 429, code="insufficient_quota"), "MODEL_UNAVAILABLE"),
    (rejection(litellm.AuthenticationError, 401), "MODEL_UNAVAILABLE"),
    (rejection(litellm.PermissionDeniedError, 403), "MODEL_UNAVAILABLE"),
    (rejection(litellm.BadRequestError, 400), "MODEL_UNAVAILABLE"),
    (rejection(litellm.NotFoundError, 404), "MODEL_UNAVAILABLE"),
    (rejection(litellm.UnprocessableEntityError, 422), "MODEL_UNAVAILABLE"),
    (rejection(litellm.ContentPolicyViolationError, 400), "MODEL_UNAVAILABLE"),
    (rejection(litellm.ContextWindowExceededError, 400), "MODEL_INPUT_TOO_LARGE"),
])
def test_permanent_rejection_fails_on_first_attempt(offline, error, reason):
    with pytest.raises(ModelError, match=f"^{reason}$"):
        run(offline, error)
    assert offline.events["invoke"] == 1
    assert offline.events["sleep"] == []
    # The provider definitely rejected it, so nothing was processed.
    assert offline.events["finish"] == ["FAILED_UNSENT"]


@pytest.mark.parametrize("error", [
    litellm.Timeout("slow", "m", "openai"),
    litellm.APIConnectionError("reset", llm_provider="openai", model="m"),
    ConnectionResetError("socket reset"),
])
def test_ambiguous_failure_is_never_retried(offline, error):
    with pytest.raises(ModelError, match="^MODEL_CALL_UNCERTAIN$"):
        run(offline, error)
    assert offline.events["invoke"] == 1
    assert offline.events["sleep"] == []
    assert offline.events["finish"] == ["UNCERTAIN"]


def test_attempt_guard_runs_before_every_attempt_and_can_abort(offline):
    calls = []

    def guard():
        calls.append(True)
        if len(calls) == 2:
            raise ModelError("MODEL_UNAVAILABLE")

    with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
        run(offline, transient(), transient(), before_attempt=guard)
    # First attempt is answered with a rejection (nothing processed); the lease
    # check stops the retry before any backoff sleep.
    assert offline.events["invoke"] == 1
    assert calls == [True, True]
    assert offline.events["sleep"] == []
    assert offline.events["finish"] == ["FAILED_UNSENT"]


def test_fence_denial_after_a_rejection_stays_unsent(offline):
    def invoke(current, payload, before_send):
        offline.events["invoke"] += 1
        if offline.events["invoke"] == 1:
            before_send()
            raise transient()
        # A later attempt's fence denies the send before it leaves.
        raise ModelError("MODEL_PROCESSING_DENIED")

    gateway.invoke = invoke
    with pytest.raises(ModelError, match="^MODEL_PROCESSING_DENIED$"):
        run(offline)
    assert offline.events["invoke"] == 2
    # The only send was a rejection, so nothing was processed for any caller.
    assert offline.events["finish"] == ["FAILED_UNSENT"]


def test_retries_respect_the_call_time_limit(offline, monkeypatch):
    clock = {"t": 0.0}
    monkeypatch.setattr(gateway.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(gateway.time, "sleep", lambda delay: clock.__setitem__(
        "t", clock["t"] + delay))
    monkeypatch.setattr(gateway, "model_timeout", lambda: 10.0)
    timeouts = []

    def effective_timeout():
        # Mirror model_timeout(): a retry override wins over the configured limit.
        override = gateway.call_timeout.get()
        return gateway.model_timeout() if override is None else override

    def invoke(current, payload, before_send):
        offline.events["invoke"] += 1
        timeouts.append(effective_timeout())
        before_send()
        clock["t"] += 6.0  # each answered attempt consumes six seconds
        raise transient()

    gateway.invoke = invoke
    with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
        run(offline)
    # Deadline is 10s: the second attempt starts inside it but exhausts the
    # budget, so no third attempt is made. The first attempt keeps the full
    # configured limit; only the retry is cap-shrunk by the elapsed time.
    assert offline.events["invoke"] == 2
    assert timeouts[0] == pytest.approx(10.0)
    assert timeouts[1] < 4.0
    assert offline.events["finish"] == ["FAILED_UNSENT"]


def test_retry_log_carries_no_payload_text(offline, caplog):
    error = rejection(litellm.ServiceUnavailableError, 503, "secret upstream detail")
    with caplog.at_level("WARNING"), pytest.raises(ModelError):
        run(offline, error, error, error)
    assert "model_call_retry" in caplog.text
    assert "secret upstream detail" not in caplog.text


def test_retry_delay_is_bounded_exponential():
    assert 0.2 <= gateway.retry_delay(0) <= 0.3
    assert 0.4 <= gateway.retry_delay(1) <= 0.5
    assert gateway.MAX_RETRIES == 2


@pytest.mark.parametrize(("error", "expected"), [
    (rejection(litellm.RateLimitError, 429), "retry"),
    (rejection(litellm.RateLimitError, 429, code="insufficient_quota"), "fail"),
    (rejection(litellm.ServiceUnavailableError, 503), "retry"),
    (rejection(litellm.InternalServerError, 500), "retry"),
    (rejection(litellm.ContextWindowExceededError, 400), "fail"),
    (rejection(litellm.AuthenticationError, 401), "fail"),
    (rejection(litellm.BadRequestError, 400), "fail"),
    (litellm.Timeout("slow", "m", "openai"), None),
    (litellm.APIConnectionError("reset", llm_provider="openai", model="m"), None),
])
def test_rejection_classification(error, expected):
    assert gateway.rejection_kind(error) == expected
