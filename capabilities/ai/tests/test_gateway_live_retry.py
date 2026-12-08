# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Live gateway retry check against a real model server.

This suite is deliberately *not* a mock: it drives `ModelGateway` through the
real LiteLLM client stack, the real destination guard, and a real PostgreSQL
ledger, toward a real OpenAI-compatible model server. An in-process HTTP proxy
sits between the gateway and that server so an operator can inject the exact
provider failures the retry policy distinguishes, and count every POST that
actually left the process.

It runs only when `AI_LIVE_MODEL_ENDPOINT` and `AI_LIVE_MODEL_NAME` are set (the
CI job `ai-live` starts Ollama and exports them); otherwise the module is skipped
so the ordinary `make test-ai` run is unaffected.

What it proves that the offline tests cannot:
- a retried rejection really produces N POSTs on the wire, not one;
- a timeout or connection reset really leaves the ledger UNCERTAIN;
- a definitive rejection really leaves it FAILED_UNSENT;
- a successful retry really ends SUCCEEDED after the provider was down twice.
"""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from sqlalchemy import text

from dxos_ai.models.gateway import ModelError, ModelGateway
from dxos_ai.security.identity import Actor
from dxos_ai.security.processing import ProcessingContext

UPSTREAM = os.environ.get("AI_LIVE_MODEL_ENDPOINT", "")
MODEL_NAME = os.environ.get("AI_LIVE_MODEL_NAME", "")

pytestmark = pytest.mark.skipif(
    not (UPSTREAM and MODEL_NAME),
    reason="set AI_LIVE_MODEL_ENDPOINT and AI_LIVE_MODEL_NAME to run the live retry check",
)

# Forwarding is an exact allowlist: the outbound path is always one of these
# static constants, never the inbound request path or query.
_ALLOWED_PATHS = {
    "/v1/chat/completions": "/v1/chat/completions",
    "/chat/completions": "/chat/completions",
}


def _validated_upstream(endpoint: str) -> tuple[str, str, int]:
    """Return the trusted ``(scheme, host, port)`` base of the live upstream.

    ``AI_LIVE_MODEL_ENDPOINT`` is operator configuration, but the proxy must not
    let it smuggle userinfo, a query, or a fragment into the outbound request.
    The base path is deliberately ignored: forwarding uses ``_ALLOWED_PATHS``.
    """
    parts = urlsplit(endpoint)
    if parts.scheme not in {"http", "https"}:
        raise ValueError("AI_LIVE_MODEL_ENDPOINT must use http or https")
    if not parts.hostname:
        raise ValueError("AI_LIVE_MODEL_ENDPOINT must name a host")
    if parts.username is not None or parts.password is not None:
        raise ValueError("AI_LIVE_MODEL_ENDPOINT must not carry userinfo")
    if parts.query or parts.fragment:
        raise ValueError("AI_LIVE_MODEL_ENDPOINT must not carry a query or fragment")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("AI_LIVE_MODEL_ENDPOINT has an invalid port") from None
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return parts.scheme, parts.hostname, port


class FaultProxy:
    """Forward to a real model server, but fail the next N calls on request."""

    def __init__(self) -> None:
        self.posts = 0
        self.actions: list[str] = []
        self.scheme, self.host, self.port = _validated_upstream(UPSTREAM)
        owner = self

        class Handler(BaseHTTPRequestHandler):
            # HTTP/1.0 keeps every response self-delimiting and avoids a lingering
            # keep-alive thread after an injected failure.
            protocol_version = "HTTP/1.0"

            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler API
                owner.posts += 1
                action = owner.actions.pop(0) if owner.actions else "forward"
                self._body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                if action == "status":
                    self._send_json(int(owner.status), {
                        "error": {"message": "injected", "code": owner.code},
                    })
                    return
                if action == "hang":
                    time.sleep(owner.hang_seconds)
                    self._send_json(200, {"choices": []})
                    return
                if action == "reset":
                    # Close without answering: the client sees a dropped connection.
                    self.close_connection = True
                    try:
                        self.connection.close()
                    except OSError:
                        pass
                    return
                self._forward()

            def _send_json(self, status, payload):
                data = json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _forward(self):
                import httpx

                target_path = _ALLOWED_PATHS.get(self.path)
                if target_path is None:
                    self._send_json(404, {"error": {"message": "unsupported path"}})
                    return
                url = httpx.URL(
                    scheme=owner.scheme,
                    host=owner.host,
                    port=owner.port,
                    path=target_path,
                )
                try:
                    response = httpx.post(
                        url,
                        content=self._body,
                        headers={
                            "Content-Type": self.headers.get(
                                "Content-Type",
                                "application/json",
                            ),
                        },
                        timeout=60.0,
                        follow_redirects=False,
                        trust_env=False,
                    )
                    self._send_json(response.status_code, response.json())
                except Exception as error:  # upstream refused: surface as 502
                    self._send_json(502, {"error": {"message": str(error)}})

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.status = 500
        self.code = None
        self.hang_seconds = 0.0

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.thread.join(timeout=5)

    @property
    def endpoint(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def fail_next(self, *actions: str) -> None:
        self.actions.extend(actions)


@pytest.fixture
def live(admin_db):
    """A bound LOCAL LLM provider pointing at the fault-injecting proxy."""
    actor = Actor(uuid4(), "role_auditor", time.time() + 3600)
    with admin_db.begin() as db:
        db.execute(text("INSERT INTO core.users(id,email,display_name) VALUES (:id,:e,:e)"),
                   {"id": actor.user_id, "e": f"{actor.user_id}@live.invalid"})
        db.execute(text("INSERT INTO core.user_roles(user_id,role_name) VALUES (:id,:r)"),
                   {"id": actor.user_id, "r": actor.role})
        db.execute(text("UPDATE cap_ai.model_slots SET revision=NULL"))
        db.execute(text("""
            INSERT INTO cap_ai.processing_settings(singleton)
            VALUES (true) ON CONFLICT (singleton) DO UPDATE
            SET allow_hosted_personal=false, allow_hosted_application=false
        """))

    class Harness:
        def __init__(self, proxy):
            self.proxy = proxy
            self.revision = None
            self.provider = None
            self.actor = actor

        def bind(self, db):
            self.provider = db.scalar(text("""
                INSERT INTO cap_ai.model_providers(name,execution,endpoint,protocol)
                VALUES (gen_random_uuid()::text,'LOCAL',:endpoint,'openai') RETURNING id
            """), {"endpoint": self.proxy.endpoint})
            self.revision = db.scalar(text("""
                INSERT INTO cap_ai.models(
                    provider_id,purpose,name,input_chars,output_tokens
                ) VALUES (:provider,'LLM',:name,8000,16) RETURNING revision
            """), {"provider": self.provider, "name": MODEL_NAME})
            # The gateway serves a revision through its deployments only.
            db.execute(text("""
                INSERT INTO cap_ai.model_deployments(revision, provider_id)
                VALUES (:rev, :provider)
            """), {"rev": self.revision, "provider": self.provider})
            db.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose='LLM'"),
                       {"rev": self.revision})

        def context(self):
            return ProcessingContext(self.actor, str(uuid4()))

        def operation(self, key):
            with admin_db.connect() as db:
                return db.scalar(text("""
                    SELECT state FROM cap_ai.model_operations WHERE operation_key=:k
                """), {"k": key})

    # The gateway opens its own connection, so the provider, model, and slot must
    # be committed before the test body runs, not left in an open transaction.
    with FaultProxy() as proxy:
        with admin_db.begin() as db:
            harness = Harness(proxy)
            harness.bind(db)
        yield harness, proxy


def call(harness):
    from hashlib import sha256

    context = harness.context()
    key = sha256(f"LLM:{context.operation_key}".encode()).hexdigest()
    try:
        result = ModelGateway().generate(
            [{"role": "user", "content": "Reply with the single word ok."}], context,
        )
        return result, key, None
    except ModelError as error:
        return None, key, str(error)


def test_a_real_success_reaches_the_model_and_records_succeeded(live):
    harness, proxy = live
    result, key, error = call(harness)
    assert error is None, error
    assert isinstance(result.text, str)
    assert proxy.posts == 1
    assert harness.operation(key) == "SUCCEEDED"


def test_transient_rejection_retries_on_the_wire_then_succeeds(live):
    harness, proxy = live
    proxy.fail_next("status", "status")
    result, key, error = call(harness)
    assert error is None, error
    assert result.text is not None
    # Two injected rejections plus the real upstream answer.
    assert proxy.posts == 3
    assert harness.operation(key) == "SUCCEEDED"


def test_exhausted_rejections_send_three_posts_and_are_recorded_unsent(live):
    harness, proxy = live
    proxy.fail_next("status", "status", "status")
    result, key, error = call(harness)
    assert result is None
    assert error == "MODEL_UNAVAILABLE"
    assert proxy.posts == 3
    # A definitive rejection processed nothing, so indexing may retry it later.
    assert harness.operation(key) == "FAILED_UNSENT"


def test_a_real_timeout_is_uncertain_and_never_resent(live, monkeypatch):
    harness, proxy = live
    # A short limit makes the hanging upstream time out inside the job.
    monkeypatch.setenv("AI_MODEL_TIMEOUT_SECONDS", "2")
    from dxos_ai.config import settings

    settings.cache_clear()
    proxy.hang_seconds = 6.0
    proxy.fail_next("hang")
    result, key, error = call(harness)
    assert result is None
    assert error == "MODEL_CALL_UNCERTAIN"
    assert proxy.posts == 1
    assert harness.operation(key) == "UNCERTAIN"
    settings.cache_clear()


def test_a_connection_reset_is_uncertain_and_never_resent(live):
    harness, proxy = live
    proxy.fail_next("reset")
    result, key, error = call(harness)
    assert result is None
    assert error == "MODEL_CALL_UNCERTAIN"
    assert proxy.posts == 1
    assert harness.operation(key) == "UNCERTAIN"


def test_a_real_client_rejection_fails_fast_with_one_post(live):
    harness, proxy = live
    # 401 is a definitive rejection: it fails on the first answer, never retried.
    proxy.status = 401
    proxy.fail_next("status")
    result, key, error = call(harness)
    assert result is None
    assert error == "MODEL_UNAVAILABLE"
    assert proxy.posts == 1
    assert harness.operation(key) == "FAILED_UNSENT"
