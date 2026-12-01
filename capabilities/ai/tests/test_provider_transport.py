# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import socket
from uuid import uuid4

import httpx
import httpx2
import pytest

from dxos_ai.models import gateway
from dxos_ai.models.gateway import ModelError
from dxos_ai.models.registry import ModelBinding, ModelPurpose

PUBLIC = "93.184.216.34"
PRIVATE = "10.1.2.3"
HOSTED_ENDPOINT = "https://models.example.com/v1"
LOCAL_ENDPOINT = "http://models.internal.example:8000/v1"


def model(execution, endpoint=HOSTED_ENDPOINT):
    return ModelBinding(
        revision=uuid4(), purpose=ModelPurpose.LLM, dimension=None, name="fake",
        input_chars=24000, output_tokens=1024, endpoint=endpoint,
        execution=execution, protocol="openai", api_key_ciphertext=None,
    )


def answers(*values):
    return [
        (
            socket.AF_INET6 if ":" in value else socket.AF_INET, socket.SOCK_STREAM, 6, "",
            (value, 443, 0, 0) if ":" in value else (value, 443),
        )
        for value in values
    ]


def resolve(monkeypatch, execution, *values, endpoint=HOSTED_ENDPOINT):
    monkeypatch.setattr(gateway.socket, "getaddrinfo", lambda *args, **kwargs: answers(*values))
    return gateway.resolve_destination(model(execution, endpoint))


def test_new_public_and_private_destinations(monkeypatch):
    assert resolve(monkeypatch, "HOSTED", PUBLIC) == PUBLIC
    assert resolve(monkeypatch, "LOCAL", PRIVATE, endpoint=LOCAL_ENDPOINT) == PRIVATE
    assert resolve(
        monkeypatch, "LOCAL", PRIVATE, endpoint="http://model_server:8000/v1",
    ) == PRIVATE
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "HOSTED", PRIVATE)
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "LOCAL", PUBLIC, endpoint=LOCAL_ENDPOINT)


def test_reject_mixed_dns_answers_and_mapped_addresses(monkeypatch):
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "HOSTED", PUBLIC, PRIVATE)
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "LOCAL", PRIVATE, PUBLIC, endpoint=LOCAL_ENDPOINT)
    assert resolve(monkeypatch, "LOCAL", f"::ffff:{PRIVATE}", endpoint=LOCAL_ENDPOINT) == PRIVATE
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "HOSTED", f"::ffff:{PRIVATE}")
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "LOCAL", f"::ffff:{PUBLIC}", endpoint=LOCAL_ENDPOINT)
    assert resolve(monkeypatch, "HOSTED", f"::ffff:{PUBLIC}") == PUBLIC
    with pytest.raises(ValueError, match="Empty model destination"):
        resolve(monkeypatch, "HOSTED")


@pytest.mark.parametrize("address", [
    "169.254.169.254",
    "fd00:ec2::254",
    "fd20:ce::254",
    "100.100.100.200",
    "0.0.0.0",
    "::",
    "224.0.0.1",
    "239.1.1.1",
    "ff02::1",
    "169.254.1.1",
    "fe80::1",
    "240.0.0.1",
    "255.255.255.255",
    "192.0.2.1",
])
def test_reject_metadata_and_non_unicast(monkeypatch, address):
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "LOCAL", address, endpoint=LOCAL_ENDPOINT)
    with pytest.raises(ValueError, match="Unsafe model destination"):
        resolve(monkeypatch, "HOSTED", address)


def test_metadata_hostname_denied_before_resolution(monkeypatch):
    monkeypatch.setattr(gateway.socket, "getaddrinfo", lambda *args, **kwargs: answers(PRIVATE))
    with pytest.raises(ValueError, match="Invalid model endpoint"):
        gateway.resolve_destination(model("LOCAL", "http://metadata.google.internal/v1"))


def test_pinned_transport_rejects_redirect_and_origin_change(monkeypatch):
    sent = []
    guard = gateway.destination_guard(
        model("LOCAL", LOCAL_ENDPOINT), PRIVATE, lambda: sent.append("sent"),
    )

    request = httpx.Request("POST", f"{LOCAL_ENDPOINT}/chat/completions")
    guard(request)
    assert sent == ["sent"]
    assert request.url.host == PRIVATE
    assert request.extensions["sni_hostname"] == "models.internal.example"

    for method, url in (
        ("GET", f"{LOCAL_ENDPOINT}/chat/completions"),
        ("POST", "http://evil.example:8000/v1/chat/completions"),
        ("POST", "http://models.internal.example:8001/v1/chat/completions"),
        ("POST", "http://models.internal.example:8000/other"),
        ("POST", f"{LOCAL_ENDPOINT}/chat/completions?key=value"),
    ):
        with pytest.raises(ModelError, match="MODEL_DESTINATION_DENIED"):
            guard(httpx.Request(method, url))
    assert sent == ["sent"]

    captured = {}
    wire = []

    class RecordingClient(httpx2.Client):
        def __init__(self, **kwargs):
            captured.update(kwargs)
            super().__init__(transport=httpx2.MockTransport(handler), **kwargs)

    def handler(request):
        wire.append(request)
        payload = json.dumps({
            "id": "test",
            "model": "fake",
            "choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": "hello"},
            }],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }).encode()
        return httpx2.Response(
            200, headers={"Content-Type": "application/json"}, content=payload,
        )

    monkeypatch.setattr(gateway.httpx2, "Client", RecordingClient)
    monkeypatch.setattr(gateway.socket, "getaddrinfo", lambda *args, **kwargs: answers(PRIVATE))
    configured = model("LOCAL", LOCAL_ENDPOINT).model_copy(
        update={"name": "openai/gpt-oss-120b"},
    )
    result = gateway.invoke(configured, {
        "messages": [{"role": "user", "content": "hello"}],
    }, lambda: None)

    assert result.value.text == "hello"
    assert captured["trust_env"] is False
    assert captured["follow_redirects"] is False
    assert len(wire) == 1
    assert wire[0].url.host == PRIVATE
    assert wire[0].extensions.get("sni_hostname") == "models.internal.example"
    assert wire[0].method == "POST"
    assert wire[0].url.path == "/v1/chat/completions"
    assert json.loads(wire[0].content) == {
        "model": "openai/gpt-oss-120b",
        "messages": [{"role": "user", "content": "hello"}],
        "max_tokens": 1024,
    }


def row(index, *embedding):
    return {"index": index, "embedding": list(embedding)}


@pytest.mark.parametrize(("rows", "count"), [
    pytest.param([row(0, 1.0, 0.0), row(0, 0.0, 1.0)], 2, id="duplicate-index"),
    pytest.param([row(0, 1.0, 0.0)], 2, id="missing-index"),
    pytest.param([row(0, 1.0, 0.0), row(1, 0.0, 1.0), row(2, 1.0, 1.0)], 2, id="extra-index"),
    pytest.param([row(-1, 1.0, 0.0), row(1, 0.0, 1.0)], 2, id="negative-index"),
    pytest.param([row(0, 1.0, 0.0), row(2, 0.0, 1.0)], 2, id="out-of-range-index"),
    pytest.param([row(True, 1.0, 0.0), row(1, 0.0, 1.0)], 2, id="true-index"),
    pytest.param([row(False, 1.0, 0.0), row(1, 0.0, 1.0)], 2, id="false-index"),
    pytest.param([row(0.0, 1.0, 0.0), row(1, 0.0, 1.0)], 2, id="float-index"),
])
def test_embedding_response_requires_exact_indices(rows, count):
    with pytest.raises(ModelError, match="MODEL_INVALID_RESPONSE"):
        gateway.validate_embedding_response(rows, count=count, dimension=2)


def test_embedding_response_reorders_valid_out_of_order_indices():
    rows = [row(2, 0.0, 3.0), row(0, 1.0, 0.0), row(1, -0.0, 2.0)]
    assert gateway.validate_embedding_response(rows, count=3, dimension=2) == [
        [1.0, 0.0], [0.0, 2.0], [0.0, 3.0],
    ]


@pytest.mark.parametrize(("rows", "count", "dimension"), [
    pytest.param([row(0, 0.0, 0.0)], 1, 2, id="zero-vector"),
    pytest.param([row(0, -0.0, 0.0)], 1, 2, id="negative-zero-vector"),
    pytest.param([row(0, float("nan"), 1.0)], 1, 2, id="nan"),
    pytest.param([row(0, float("inf"), 1.0)], 1, 2, id="inf"),
    pytest.param([row(0, 1.0, float("-inf"))], 1, 2, id="negative-inf"),
    pytest.param([row(0, 1.0)], 1, 2, id="short-vector"),
    pytest.param([row(0, 1.0, 0.0, 0.0)], 1, 2, id="long-vector"),
    pytest.param([row(0, "1.0", 0.0)], 1, 2, id="text-entry"),
    pytest.param([row(0, True, 0.0)], 1, 2, id="boolean-entry"),
    pytest.param([], 1, 2, id="missing-row"),
    pytest.param([row(0, 1.0, 0.0), row(1, 0.0, 1.0)], 1, 2, id="too-many-rows"),
    pytest.param([{"index": 0}], 1, 2, id="missing-embedding"),
    pytest.param([{"embedding": [1.0, 0.0]}], 1, 2, id="missing-index"),
])
def test_embedding_response_rejects_zero_and_nonfinite(rows, count, dimension):
    with pytest.raises(ModelError, match="MODEL_INVALID_RESPONSE"):
        gateway.validate_embedding_response(rows, count=count, dimension=dimension)


def test_embedding_response_accepts_single_nonzero_vector():
    assert gateway.validate_embedding_response(
        [row(0, -0.5, 0.25)], count=1, dimension=2,
    ) == [[-0.5, 0.25]]
    assert gateway.validate_embedding_response([], count=0, dimension=2) == []
