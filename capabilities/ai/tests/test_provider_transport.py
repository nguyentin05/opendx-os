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
from dxos_ai.models.protocols import PROTOCOLS
from dxos_ai.models.registry import ModelBinding, ModelPurpose

PUBLIC = "93.184.216.34"
PRIVATE = "10.1.2.3"
HOSTED_ENDPOINT = "https://models.example.com/v1"
LOCAL_ENDPOINT = "http://models.internal.example:8000/v1"
EXPECTED_PATHS = {
    ("openai", ModelPurpose.LLM): "/v1/chat/completions",
    ("openai", ModelPurpose.EMBEDDING): "/v1/embeddings",
    ("openai", ModelPurpose.VLM): "/v1/chat/completions",
    ("groq", ModelPurpose.LLM): "/openai/v1/chat/completions",
    ("groq", ModelPurpose.VLM): "/openai/v1/chat/completions",
    ("deepseek", ModelPurpose.LLM): "/v1/chat/completions",
    ("ollama", ModelPurpose.LLM): "/v1/chat/completions",
    ("ollama", ModelPurpose.VLM): "/v1/chat/completions",
    ("vllm", ModelPurpose.LLM): "/v1/chat/completions",
    ("vllm", ModelPurpose.EMBEDDING): "/v1/embeddings",
    ("vllm", ModelPurpose.VLM): "/v1/chat/completions",
    ("huggingface", ModelPurpose.LLM): "/v1/chat/completions",
    ("nvidia_nim", ModelPurpose.LLM): "/v1/chat/completions",
    ("nvidia_nim", ModelPurpose.EMBEDDING): "/v1/embeddings",
    ("nvidia_nim", ModelPurpose.VLM): "/v1/chat/completions",
    ("nvidia_nim", ModelPurpose.RERANKER): "/v1/retrieval/fake/reranking",
    ("anthropic", ModelPurpose.LLM): "/v1/messages",
    ("anthropic", ModelPurpose.VLM): "/v1/messages",
    ("gemini", ModelPurpose.LLM): "/v1beta/models/fake:generateContent",
    ("gemini", ModelPurpose.EMBEDDING): "/v1beta/models/fake:batchEmbedContents",
    ("gemini", ModelPurpose.VLM): "/v1beta/models/fake:generateContent",
    ("cohere", ModelPurpose.RERANKER): "/v2/rerank",
    ("jina_ai", ModelPurpose.EMBEDDING): "/v1/embeddings",
    ("infinity", ModelPurpose.EMBEDDING): "/v1/embeddings",
    ("infinity", ModelPurpose.RERANKER): "/v1/rerank",
}


def test_expected_url_paths_cover_the_protocol_purpose_matrix():
    assert set(EXPECTED_PATHS) == {
        (name, ModelPurpose(purpose))
        for name, spec in PROTOCOLS.items() for purpose in spec.purposes
    }


@pytest.mark.parametrize(
    ("protocol", "purpose"),
    [(name, ModelPurpose(purpose)) for name, spec in PROTOCOLS.items()
     for purpose in sorted(spec.purposes)],
)
def test_injected_http_client_guards_every_protocol_request(
    monkeypatch, protocol, purpose,
):
    spec = PROTOCOLS[protocol]
    local = protocol == "ollama"
    endpoint = spec.default_base or HOSTED_ENDPOINT
    address = PRIVATE if local else PUBLIC
    execution = "LOCAL" if local else "HOSTED"
    current = ModelBinding(
        revision=uuid4(), purpose=purpose,
        dimension=2 if purpose == ModelPurpose.EMBEDDING else None,
        name="private-ollama-model" if protocol == "ollama" else "fake",
        input_chars=24000, output_tokens=64, endpoint=endpoint,
        execution=execution, protocol=protocol, api_key_ciphertext=None,
    )
    requests = []
    module_requests = []
    guarded_requests = []
    client_options = []
    ollama_sdk = gateway.litellm_sdk() if protocol == "ollama" else None

    make_guard = gateway.destination_guard

    def watched_guard(*args):
        check = make_guard(*args)

        def capture(request):
            guarded_requests.append(request)
            return check(request)

        return capture

    def handle(request):
        requests.append(request)
        return httpx.Response(503, json={"error": "offline transport probe"})

    client_class = gateway.httpx.Client
    openai_client_class = gateway.httpx2.Client

    class OfflineClient(client_class):
        def __init__(self, **kwargs):
            client_options.append(kwargs.copy())
            kwargs["transport"] = httpx.MockTransport(handle)
            super().__init__(**kwargs)

    class OfflineOpenAIClient(openai_client_class):
        def __init__(self, **kwargs):
            client_options.append(kwargs.copy())
            kwargs["transport"] = httpx2.MockTransport(handle)
            super().__init__(**kwargs)

    monkeypatch.setattr(gateway.httpx, "Client", OfflineClient)
    monkeypatch.setattr(gateway.httpx2, "Client", OfflineOpenAIClient)
    monkeypatch.setattr(gateway, "destination_guard", watched_guard)
    monkeypatch.setattr(
        gateway.socket, "getaddrinfo",
        lambda host, port, **kwargs: answers(address),
    )
    if protocol == "ollama":
        class OfflineModuleClient:
            def post(self, url, **kwargs):
                module_requests.append(httpx.Request("POST", url, json=kwargs.get("json")))
                return httpx.Response(200, json={"model_info": {}, "template": ""})

        monkeypatch.setattr(
            ollama_sdk, "module_level_client", OfflineModuleClient(),
        )

    payload = (
        {"query": "fruit", "documents": ["apple", "clock"]}
        if purpose == ModelPurpose.RERANKER else
        {"input": ["hello"]}
        if purpose == ModelPurpose.EMBEDDING else
        {"messages": [{"role": "user", "content": "hello"}]}
    )
    error = None
    try:
        gateway.invoke(current, payload, lambda: None)
    except Exception as exc:
        error = exc

    assert len(guarded_requests) == 1, (
        f"{protocol}/{purpose} did not run exactly one destination hook: "
        f"{error!r}; requests={[str(request.url) for request in requests]}"
    )
    assert len(requests) == 1, (
        f"{protocol}/{purpose} bypassed or duplicated the guarded client: {error!r}"
    )
    assert not module_requests, (
        f"{protocol}/{purpose} opened an unguarded LiteLLM module client request"
    )
    assert requests[0].method == guarded_requests[0].method == "POST"
    assert requests[0].url.path == EXPECTED_PATHS[(protocol, purpose)], (
        f"{protocol}/{purpose} sent to unexpected path {requests[0].url.path}"
    )
    guarded_clients = [options for options in client_options if "event_hooks" in options]
    assert len(guarded_clients) == 1
    assert guarded_clients[0]["trust_env"] is False
    assert guarded_clients[0]["follow_redirects"] is False
    assert requests[0].url.host == address
    assert requests[0].extensions["sni_hostname"] == httpx.URL(endpoint).host
    assert requests[0].url.query == b""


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


def test_destination_guard_accepts_the_configured_path_itself():
    guard = gateway.destination_guard(
        model("LOCAL", LOCAL_ENDPOINT), PRIVATE, lambda: None,
    )
    request = httpx.Request("POST", LOCAL_ENDPOINT)
    guard(request)
    assert request.url.host == PRIVATE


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
