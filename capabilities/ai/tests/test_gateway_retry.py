# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""End-to-end retry behaviour of the Model Gateway.

Retry, backoff, failover, and cooldown are owned by the embedded ``litellm.Router``.
Only provider *rejections* are retried: a response proved the provider answered without
processing the call. Timeouts and connection failures stay ambiguous and are never
resent, recording ``UNCERTAIN``. These tests drive the real router over a scripted local
server so the observable outcome is exercised, not a mock of litellm's loop.
"""

import json
import time
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from uuid import uuid4

import httpx
import litellm
import pytest
from sqlalchemy import text
from test_model_gateway import register

from dxos_ai.models import gateway
from dxos_ai.models.gateway import ModelError, ModelGateway
from dxos_ai.models.registry import ModelBinding, ModelPurpose
from dxos_ai.security.processing import ProcessingContext


def _request():
    return httpx.Request("POST", "https://models.test.invalid/v1/chat/completions")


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


def test_num_retries_is_zero_on_every_litellm_call(monkeypatch):
    # The direct seam never retries internally: the router above it owns retries and
    # must see each answered attempt exactly once.
    seen = {}

    class FakeLitellm:
        def completion(self, **kwargs):
            seen["completion"] = kwargs
            message = type("M", (), {"content": "hi", "tool_calls": None})()
            return type("R", (), {"choices": [type("C", (), {"message": message})()],
                                   "usage": None})()

        def embedding(self, **kwargs):
            seen["embedding"] = kwargs
            return type("R", (), {"data": [{"index": 0, "embedding": [1.0, 0.0]}],
                                  "usage": None})()

    monkeypatch.setattr(gateway, "litellm_sdk", lambda: FakeLitellm())
    monkeypatch.setattr(gateway, "resolve_destination", lambda binding: "192.0.2.1")
    monkeypatch.setattr(gateway, "fernet", lambda: None)
    monkeypatch.setattr(gateway, "destination_guard", lambda *args: (lambda request: None))

    gateway.invoke(model(), {"messages": [{"role": "user", "content": "hi"}]}, lambda: None)
    gateway.invoke(model(ModelPurpose.EMBEDDING), {"input": ["x"]}, lambda: None)

    assert seen["completion"]["num_retries"] == 0
    assert seen["embedding"]["num_retries"] == 0
    assert seen["completion"]["fallbacks"] == []


OK_BODY = {
    "id": "test", "model": "fake",
    "choices": [{"index": 0, "finish_reason": "stop",
                 "message": {"role": "assistant", "content": "ok"}}],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


def _operation_state(admin_db, context):
    key = sha256(f"LLM:{context.operation_key}".encode()).hexdigest()
    with admin_db.connect() as db:
        return db.scalar(text(
            "SELECT state FROM cap_ai.model_operations WHERE operation_key=:key"
        ), {"key": key})


class _ScriptedProvider:
    """A local OpenAI-compatible server answering from a script of (status, body) pairs."""

    def __init__(self, script):
        self.script = list(script)
        self.hits = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                outer.hits += 1
                self.rfile.read(int(self.headers["Content-Length"]))
                status, body = outer.script.pop(0) if len(outer.script) > 1 else outer.script[0]
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        self.endpoint = f"http://127.0.0.1:{self.server.server_port}/v1"
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.thread.join(timeout=3)


@pytest.fixture
def bind_llm(client, actors):
    auth = client.actor_headers(actors["admin"])

    def bind(endpoint):
        _, revision = register(
            client, auth, ModelPurpose.LLM, endpoint=endpoint, execution="LOCAL",
        )
        return revision

    return bind


def _context(actors):
    return ProcessingContext(actors["user"], str(uuid4()))


@pytest.mark.parametrize("status", [429, 500, 502, 503])
def test_transient_rejection_retries_then_succeeds(
    client, admin_db, actors, bind_llm, status,
):
    error = {"error": {"message": "unavailable"}}
    with _ScriptedProvider([(status, error), (status, error), (200, OK_BODY)]) as provider:
        bind_llm(provider.endpoint)
        ctx = _context(actors)
        assert ModelGateway().generate(
            [{"role": "user", "content": "hi"}], ctx,
        ).text == "ok"
        # Two answered rejections plus the success: each attempt reached the provider once.
        assert provider.hits == 3
        assert _operation_state(admin_db, ctx) == "SUCCEEDED"


def test_transient_rejection_exhausts_three_attempts(client, admin_db, actors, bind_llm):
    error = {"error": {"message": "unavailable"}}
    with _ScriptedProvider([(503, error)]) as provider:
        bind_llm(provider.endpoint)
        ctx = _context(actors)
        with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
            ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
        # 1 attempt + num_retries(2). Every answer was a rejection, so it is unsent.
        assert provider.hits == 3
        assert _operation_state(admin_db, ctx) == "FAILED_UNSENT"


@pytest.mark.parametrize(("status", "body"), [
    (429, {"error": {"message": "quota", "type": "insufficient_quota",
                     "code": "insufficient_quota"}}),
    (401, {"error": {"message": "bad key"}}),
    (403, {"error": {"message": "denied"}}),
    (400, {"error": {"message": "bad"}}),
    (404, {"error": {"message": "missing"}}),
    (422, {"error": {"message": "invalid"}}),
])
def test_permanent_rejection_fails_on_first_attempt(
    client, admin_db, actors, bind_llm, status, body,
):
    with _ScriptedProvider([(status, body)]) as provider:
        bind_llm(provider.endpoint)
        ctx = _context(actors)
        with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
            ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
        # A permanent rejection is never retried and never fails over.
        assert provider.hits == 1
        assert _operation_state(admin_db, ctx) == "FAILED_UNSENT"


def test_ambiguous_connection_reset_is_never_retried(
    client, admin_db, actors, bind_llm,
):
    hits = {"n": 0}

    class Reset(BaseHTTPRequestHandler):
        def do_POST(self):
            hits["n"] += 1
            self.rfile.read(int(self.headers["Content-Length"]))
            # Accept then drop the connection: the request was sent, the answer unknown.
            self.close_connection = True
            self.connection.close()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Reset)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        bind_llm(f"http://127.0.0.1:{server.server_port}/v1")
        ctx = _context(actors)
        with pytest.raises(ModelError, match="^MODEL_CALL_UNCERTAIN$"):
            ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
        # A post-send transport failure is ambiguous: never resent, never failed over.
        assert hits["n"] == 1
        assert _operation_state(admin_db, ctx) == "UNCERTAIN"
    finally:
        server.shutdown()
        thread.join(timeout=3)


def test_ambiguous_timeout_is_never_retried(client, admin_db, actors, bind_llm):
    hits = {"n": 0}

    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):
            hits["n"] += 1
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(1.5)
            payload = json.dumps(OK_BODY).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        bind_llm(f"http://127.0.0.1:{server.server_port}/v1")
        ctx = ProcessingContext(actors["user"], str(uuid4()))
        token = gateway.call_timeout.set(0.3)
        try:
            with pytest.raises(ModelError, match="^MODEL_CALL_UNCERTAIN$"):
                ModelGateway().generate([{"role": "user", "content": "hi"}], ctx)
        finally:
            gateway.call_timeout.reset(token)
        # A slow provider times out after the send: exactly one attempt, recorded uncertain.
        assert hits["n"] == 1
        assert _operation_state(admin_db, ctx) == "UNCERTAIN"
    finally:
        server.shutdown()
        thread.join(timeout=3)


def test_attempt_guard_aborts_before_the_send(client, admin_db, actors, bind_llm):
    with _ScriptedProvider([(200, OK_BODY)]) as provider:
        bind_llm(provider.endpoint)
        calls = []

        def guard():
            calls.append(True)
            raise ModelError("MODEL_UNAVAILABLE")

        ctx = _context(actors)
        with pytest.raises(ModelError, match="^MODEL_UNAVAILABLE$"):
            ModelGateway().generate(
                [{"role": "user", "content": "hi"}], ctx, before_attempt=guard,
            )
        # The lease check stops the first send; nothing reached the provider.
        assert calls == [True]
        assert provider.hits == 0
        assert _operation_state(admin_db, ctx) == "FAILED_UNSENT"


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
