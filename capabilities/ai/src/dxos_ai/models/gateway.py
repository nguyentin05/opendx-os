# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import base64
import json
import logging
import math
import os
import random
import socket
import time
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, replace
from functools import cache
from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import httpx2
from fastapi import HTTPException
from langsmith import traceable
from openai import APIConnectionError, OpenAI
from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.config import settings
from dxos_ai.database import engine
from dxos_ai.models.egress import EgressDenied, EgressScope, suspend_egress
from dxos_ai.models.protocols import litellm_model, protocol_spec
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    ModelBinding,
    ModelPurpose,
    SessionDep,
    allowed_destination,
    audit,
    binding,
    destination_allowed,
    fallback_bindings,
    fernet,
    ledger_key,
    model_lock,
    normalized_address,
    read_assistant_settings,
    router,
    write_access,
)
from dxos_ai.security.identity import ActorDep
from dxos_ai.security.processing import ProcessingContext, may_process


class ModelError(Exception):
    pass


def _egress_denial(error: BaseException) -> EgressDenied | None:
    pending = [error]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        if isinstance(current, EgressDenied):
            return current
        seen.add(id(current))
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)
    return None


# A provider rejection proves the request was answered, not processed, so the
# gateway may resend it. Timeouts and connection failures stay ambiguous and are
# never retried, because the provider may already have done the work.
MAX_RETRIES = 2
_RETRY_BASE_SECONDS = 0.2
_RETRY_JITTER_SECONDS = 0.1
_QUOTA_MARKER = "insufficient_quota"


def retry_delay(attempt: int) -> float:
    """Bounded exponential backoff with jitter for retry number ``attempt``."""
    return (_RETRY_BASE_SECONDS * (2 ** attempt)
            + random.uniform(0, _RETRY_JITTER_SECONDS))


def _rejection_text(error: Exception) -> str:
    """Return only what the provider said, for quota detection; never logged."""
    parts = [str(error)]
    response = getattr(error, "response", None)
    if response is not None:
        try:
            parts.append(response.text)
        except Exception:
            pass
    return " ".join(parts).lower()


def _transport_failure(error: BaseException) -> bool:
    """True when the exception chain records a failure below HTTP.

    LiteLLM wraps a post-send connection failure in ``InternalServerError`` and
    attaches a synthesized HTTP response, so the wrapper's ``response`` cannot
    prove the provider answered. A transport error anywhere in the chain proves
    it did not, which keeps the call uncertain instead of retryable.
    """
    seen: set[int] = set()
    pending: list[BaseException] = [error]
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(
            item, (APIConnectionError, httpx.TransportError, httpx2.TransportError, OSError)
        ):
            return True
        for link in (item.__cause__, item.__context__):
            if link is not None:
                pending.append(link)
    return False


def rejection_kind(error: Exception) -> str | None:
    """Classify a LiteLLM error by whether the provider answered.

    ``"retry"`` for a transient rejection, ``"fail"`` for a permanent one, and
    ``None`` when the outcome is ambiguous (a timeout or connection failure) so
    the caller keeps the uncertainty signal and never resends.
    """
    # A reset after the request was sent arrives as a retryable 5xx wrapper, but
    # no HTTP reply was received. Classify the transport failure first so the
    # gateway records UNCERTAIN instead of resending the POST.
    if _transport_failure(error):
        return None
    litellm = litellm_sdk()
    if isinstance(error, litellm.RateLimitError):
        return "fail" if _QUOTA_MARKER in _rejection_text(error) else "retry"
    if isinstance(error, (litellm.ServiceUnavailableError, litellm.InternalServerError,
                          litellm.BadGatewayError)):
        return "retry"
    if isinstance(error, litellm.ContextWindowExceededError):
        return "fail"
    if isinstance(error, (
        litellm.ContentPolicyViolationError,
        litellm.AuthenticationError,
        litellm.PermissionDeniedError,
        litellm.BadRequestError,
        litellm.NotFoundError,
        litellm.UnprocessableEntityError,
    )):
        return "fail"
    return None


def rejection_error(error: Exception) -> ModelError:
    """Map a definitive provider rejection to its public gateway error."""
    if isinstance(error, litellm_sdk().ContextWindowExceededError):
        return ModelError("MODEL_INPUT_TOO_LARGE")
    return ModelError("MODEL_UNAVAILABLE")


@dataclass(frozen=True)
class ChatResult:
    text: str | None
    tool_calls: list[dict]
    input_tokens: int | None
    output_tokens: int | None
    revision: UUID | None = None


@dataclass(frozen=True)
class EmbeddingResult:
    revision: UUID
    dimension: int
    vectors: list[list[float]]


@dataclass(frozen=True)
class RankedCandidate:
    index: int
    score: float | None


@dataclass(frozen=True)
class ProviderResult:
    value: ChatResult | EmbeddingResult | list[RankedCandidate]
    input_tokens: int | None = None
    output_tokens: int | None = None


# Set by the caller of invoke() for worker-side calls, which get the longer limit.
background_call: ContextVar[bool] = ContextVar("background_call", default=False)
# A caller may cap one call below the configured limit; vision uses the remaining
# caption slice so a single slow figure cannot consume the whole worker budget.
call_timeout: ContextVar[float | None] = ContextVar("call_timeout", default=None)
# The turn-lease check, set by the Assistant so every attempt — including a retry —
# is abandoned once the turn can no longer finish within its deadline.
attempt_guard: ContextVar[Callable[[], None] | None] = ContextVar(
    "attempt_guard", default=None,
)


def model_timeout() -> float:
    override = call_timeout.get()
    if override is not None:
        return override
    cfg = settings()
    if background_call.get():
        return cfg.ai_model_background_timeout_seconds
    return cfg.ai_model_timeout_seconds


def resolve_addresses(model: ModelBinding) -> list[str]:
    allowed_destination(model.execution, model.endpoint)
    url = urlsplit(model.endpoint)
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        results = socket.getaddrinfo(url.hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError("Unresolvable model destination") from None
    addresses = [normalized_address(ip_address(result[4][0])) for result in results]
    if not addresses:
        raise ValueError("Empty model destination")
    for address in addresses:
        if not destination_allowed(model.execution, address):
            raise ValueError("Unsafe model destination")
    return [str(address) for address in addresses]


def resolve_destination(model: ModelBinding) -> str:
    return resolve_addresses(model)[0]


def endpoint_port(endpoint: str) -> int:
    url = urlsplit(endpoint)
    return url.port or (443 if url.scheme == "https" else 80)


@cache
def database_socket_targets() -> frozenset[tuple[str, int]]:
    url = engine().url
    if not url.host:
        return frozenset()
    port = url.port or 5432
    try:
        addresses = socket.getaddrinfo(url.host, port, type=socket.SOCK_STREAM)
    except OSError:
        return frozenset()
    return frozenset(
        (str(normalized_address(ip_address(row[4][0]))), port)
        for row in addresses if row[0] in (socket.AF_INET, socket.AF_INET6)
    )


def destination_guard(model: ModelBinding, selected_ip: str, before_send: Callable[[], None]):
    cfg_url = urlsplit(model.endpoint)
    cfg_path = cfg_url.path.rstrip("/")

    def check_request(request: httpx.Request | httpx2.Request) -> None:
        if (
            request.method != "POST" or request.url.scheme != cfg_url.scheme
            or request.url.host != cfg_url.hostname
            or (request.url.port or (443 if cfg_url.scheme == "https" else 80))
            != (cfg_url.port or (443 if cfg_url.scheme == "https" else 80))
            or request.url.query
            or not (
                request.url.path == cfg_path
                or request.url.path.startswith(cfg_path + "/")
            )
        ):
            raise ModelError("MODEL_DESTINATION_DENIED")
        # The fence opens its own DB session; a pooled reconnect is not model
        # egress and must not be refused by the socket scope.
        with suspend_egress(database_socket_targets()):
            before_send()
        request.extensions["sni_hostname"] = cfg_url.hostname
        request.url = request.url.copy_with(host=selected_ip)

    return check_request



@cache
def litellm_sdk():
    """Imports LiteLLM once per process with offline, quiet defaults."""
    # LiteLLM loads its cost map during import, even when only using its tokenizer.
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_MODE"] = "PRODUCTION"
    import litellm

    litellm.telemetry = False
    litellm.suppress_debug_info = True
    logging.getLogger("LiteLLM").setLevel(logging.CRITICAL + 1)
    return litellm


def validate_embedding_response(
    rows, *, count: int, dimension: int,
) -> list[list[float]]:
    """Return provider embedding rows reordered to input order after strict validation.

    A response is accepted only when it carries exactly one row per input, with the
    distinct integer indices ``0..count-1``, and each row is a finite numeric vector of
    the configured dimension that is not the zero vector. Anything else is an invalid
    provider response.
    """
    if (
        isinstance(count, bool) or not isinstance(count, int) or count < 0
        or isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 1
    ):
        raise ModelError("MODEL_INVALID_RESPONSE")
    if len(rows) != count:
        raise ModelError("MODEL_INVALID_RESPONSE")
    by_index: dict[int, list[float]] = {}
    for row in rows:
        try:
            index = row["index"]
            embedding = row["embedding"]
        except (KeyError, TypeError):
            raise ModelError("MODEL_INVALID_RESPONSE") from None
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < count:
            raise ModelError("MODEL_INVALID_RESPONSE")
        if index in by_index or not isinstance(embedding, (list, tuple)):
            raise ModelError("MODEL_INVALID_RESPONSE")
        if len(embedding) != dimension:
            raise ModelError("MODEL_INVALID_RESPONSE")
        vector = []
        for value in embedding:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ModelError("MODEL_INVALID_RESPONSE")
            if not math.isfinite(value):
                raise ModelError("MODEL_INVALID_RESPONSE")
            vector.append(float(value))
        if all(value == 0.0 for value in vector):
            raise ModelError("MODEL_INVALID_RESPONSE")
        by_index[index] = vector
    return [by_index[index] for index in range(count)]


def validate_rerank_response(results, *, count: int) -> list[RankedCandidate]:
    """Return the provider's ranked candidates after strict identity/score validation.

    Each row must carry a unique integer index into the *sent* documents and, when a
    score is present, a finite number. A provider may return only a prefix of the
    documents; a missing score is preserved as ``None`` so selection stays rank-only.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ModelError("MODEL_INVALID_RESPONSE")
    if results is None:
        raise ModelError("MODEL_INVALID_RESPONSE")
    candidates: list[RankedCandidate] = []
    seen: set[int] = set()
    for item in results:
        try:
            index = item["index"]
        except (KeyError, TypeError):
            raise ModelError("MODEL_INVALID_RESPONSE") from None
        try:
            raw_score = item["relevance_score"]
        except (KeyError, TypeError):
            raw_score = None
        if isinstance(index, bool) or not isinstance(index, int):
            raise ModelError("MODEL_INVALID_RESPONSE")
        if not 0 <= index < count or index in seen:
            raise ModelError("MODEL_INVALID_RESPONSE")
        if raw_score is not None:
            if (
                isinstance(raw_score, bool)
                or not isinstance(raw_score, (int, float))
                or not math.isfinite(raw_score)
            ):
                raise ModelError("MODEL_INVALID_RESPONSE")
            raw_score = float(raw_score)
        candidates.append(RankedCandidate(index, raw_score))
        seen.add(index)
    return candidates


def invoke(
    model: ModelBinding, payload: dict, before_send: Callable[[], None],
) -> ProviderResult:
    litellm = litellm_sdk()
    from litellm.llms.custom_httpx.http_handler import HTTPHandler

    spec = protocol_spec(model.protocol)
    if model.purpose.value not in spec.purposes:
        raise ModelError("MODEL_CAPABILITY_UNSUPPORTED")
    addresses = resolve_addresses(model)
    selected_ip = addresses[0]
    secret = (
        fernet().decrypt(model.api_key_ciphertext).decode()
        if model.api_key_ciphertext is not None else "dxos-local"
    )
    timeout = model_timeout()
    allowed = frozenset(
        (address, endpoint_port(model.endpoint)) for address in addresses
    )

    options = {
        "model": litellm_model(spec, model.name),
        "api_base": model.endpoint,
        "api_key": secret,
        "timeout": timeout,
        "num_retries": 0,
        "fallbacks": [],
        "caching": False,
    } | dict(model.params)
    request_payload = {**options, **payload}
    if model.purpose == ModelPurpose.RERANKER:
        request_payload["return_documents"] = False
    elif model.purpose != ModelPurpose.EMBEDDING:
        # The revision's output bound is authoritative over a model default.
        request_payload["max_tokens"] = model.output_tokens

    with EgressScope(settings().ai_egress_guard_mode, allowed):
        try:
            if spec.client == "http_handler" or model.purpose == ModelPurpose.RERANKER:
                check_request = destination_guard(model, selected_ip, before_send)
                with httpx.Client(
                    event_hooks={"request": [check_request]}, trust_env=False,
                    follow_redirects=False,
                ) as http:
                    client = HTTPHandler(client=http)
                    if model.purpose == ModelPurpose.RERANKER:
                        response = litellm.rerank(**request_payload, client=client)
                    elif model.purpose == ModelPurpose.EMBEDDING:
                        response = litellm.embedding(**request_payload, client=client)
                    else:
                        response = litellm.completion(**request_payload, client=client)
            elif spec.client == "openai":
                check_request = destination_guard(model, selected_ip, before_send)
                with httpx2.Client(
                    event_hooks={"request": [check_request]}, trust_env=False,
                    follow_redirects=False,
                ) as http:
                    client = OpenAI(
                        api_key=secret, base_url=model.endpoint, http_client=http,
                        timeout=timeout, max_retries=0,
                    )
                    if model.purpose == ModelPurpose.EMBEDDING:
                        response = litellm.embedding(**request_payload, client=client)
                    else:
                        response = litellm.completion(**request_payload, client=client)
            else:
                raise ModelError("MODEL_UNAVAILABLE")
        except EgressDenied as error:
            raise ModelError("MODEL_DESTINATION_DENIED") from error

    usage = getattr(response, "usage", None)
    input_tokens = getattr(usage, "prompt_tokens", None)
    output_tokens = getattr(usage, "completion_tokens", None)
    if model.purpose == ModelPurpose.EMBEDDING:
        if model.dimension is None:
            raise ModelError("MODEL_INVALID_RESPONSE")
        vectors = validate_embedding_response(
            response.data, count=len(payload["input"]), dimension=model.dimension,
        )
        value = EmbeddingResult(model.revision, model.dimension, vectors)
    elif model.purpose == ModelPurpose.RERANKER:
        return ProviderResult(validate_rerank_response(
            response.results, count=len(payload["documents"]),
        ))
    else:
        message = response.choices[0].message
        value = ChatResult(
            message.content, [call.model_dump() for call in (message.tool_calls or ())],
            input_tokens, output_tokens,
        )
    return ProviderResult(value, input_tokens, output_tokens)


class ModelGateway:
    @traceable(
        name="ModelGateway.generate", run_type="llm",
        process_inputs=lambda args: {k: args[k] for k in ("messages", "tools") if k in args},
        process_outputs=lambda result: {"message": {
            "role": "assistant", "content": result.text, "tool_calls": result.tool_calls,
        }},
    )
    def generate(
        self, messages: list[dict], context: ProcessingContext, *, tools: list[dict] | None = None,
        before_attempt: Callable[[], None] | None = None,
    ) -> ChatResult:
        payload = {"messages": messages}
        if tools:
            payload["tools"] = tools
        return self.call(ModelPurpose.LLM, payload, context, before_attempt=before_attempt)

    @traceable(
        name="ModelGateway.embed", run_type="embedding",
        process_inputs=lambda args: {"count": len(args["texts"])},
        process_outputs=lambda result: {
            "count": len(result.vectors), "dimension": result.dimension,
        },
    )
    def embed(
        self, texts: list[str], context: ProcessingContext, *,
        before_attempt: Callable[[], None] | None = None,
    ) -> EmbeddingResult:
        return self.call(
            ModelPurpose.EMBEDDING, {"input": texts}, context, before_attempt=before_attempt,
        )

    def vision(
        self, image: bytes, prompt: str, context: ProcessingContext, *,
        timeout: float | None = None, before_attempt: Callable[[], None] | None = None,
    ) -> ChatResult:
        payload = vision_payload(image, prompt)
        token = call_timeout.set(timeout)
        try:
            return self.call(
                ModelPurpose.VLM, payload, context, before_attempt=before_attempt,
            )
        finally:
            call_timeout.reset(token)

    @traceable(
        name="ModelGateway.rerank",
        process_inputs=lambda args: {"count": len(args["documents"])},
        process_outputs=lambda result: {"count": len(result)},
    )
    def rerank(
        self, query: str, documents: list[str], context: ProcessingContext, *,
        before_attempt: Callable[[], None] | None = None,
    ) -> list[RankedCandidate]:
        return self.call(
            ModelPurpose.RERANKER, {"query": query, "documents": documents}, context,
            before_attempt=before_attempt,
        )

    def rerank_capacity(self, context: ProcessingContext) -> tuple[UUID, int] | None:
        """Return the bound reranker revision and payload bound without sending."""
        with Session(engine()) as session, session.begin():
            model_lock(session, shared=True)
            model = binding(session, ModelPurpose.RERANKER)
            if model is None or (
                context.expected_model_revision is not None
                and model.revision != context.expected_model_revision
            ):
                return None
            return model.revision, model.input_chars

    def call(
        self, purpose: ModelPurpose, payload: dict, context: ProcessingContext, *,
        before_attempt: Callable[[], None] | None = None,
    ) -> ChatResult | EmbeddingResult | list[RankedCandidate]:
        assistant_budget = purpose == ModelPurpose.LLM and context.assistant
        guard = before_attempt if before_attempt is not None else attempt_guard.get()
        # Retries and candidates share one wall-clock budget, so a rejected call
        # cannot spend one limit per candidate or outlive the caller's lease.
        deadline = time.monotonic() + model_timeout()
        with Session(engine()) as session, session.begin():
            model_lock(session, shared=True)
            models = candidate_models(
                session, purpose, pinned=context.expected_model_revision,
            )
            if not models:
                raise ModelError("MODEL_UNAVAILABLE")
            if not may_process(session, models[0], context):
                raise ModelError("MODEL_PROCESSING_DENIED")

        last_error: ModelError | None = None
        for position, model in enumerate(models):
            if capability_unsupported(model, purpose, payload):
                # Local proof that this revision cannot serve the request. No
                # provider call and no ledger entry: the next candidate may.
                last_error = ModelError("MODEL_CAPABILITY_UNSUPPORTED")
                continue
            if deadline - time.monotonic() <= 0:
                raise last_error or ModelError("MODEL_UNAVAILABLE") from None
            key = ledger_key(purpose, context.operation_key, position)
            with Session(engine()) as session, session.begin():
                if not assistant_budget:
                    model_lock(session, shared=True)
                if not session.scalar(text(
                    "SELECT cap_ai.begin_model_operation(:key, :rev, :p)"
                ), {"key": key, "rev": model.revision, "p": purpose}):
                    raise ModelError("MODEL_CALL_UNCERTAIN")

            try:
                validate_payload(model, payload)
                if assistant_budget:
                    with Session(engine()) as session:
                        validate_assistant_payload(session, model, payload)
            except Exception:
                finish(key, "FAILED_UNSENT")
                raise

            attempt = 0
            pending_delay = 0.0
            while True:
                if guard is not None:
                    # The lease is checked before the backoff, not just before the
                    # send, so a retry never sleeps or sends past its deadline.
                    try:
                        guard()
                    except Exception:
                        finish(key, "FAILED_UNSENT")
                        raise
                if pending_delay:
                    if time.monotonic() + pending_delay >= deadline:
                        finish(key, "FAILED_UNSENT")
                        raise ModelError("MODEL_UNAVAILABLE") from None
                    time.sleep(pending_delay)
                    pending_delay = 0.0
                    # Re-check after sleeping: the deadline may have passed meanwhile.
                    if guard is not None:
                        try:
                            guard()
                        except Exception:
                            finish(key, "FAILED_UNSENT")
                            raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    finish(key, "FAILED_UNSENT")
                    raise ModelError("MODEL_UNAVAILABLE") from None
                sent = False
                fence_error = None
                try:
                    with Session(engine()) as session, session.begin():
                        if not assistant_budget:
                            model_lock(session, shared=True)

                        def before_send() -> None:
                            nonlocal sent, fence_error
                            if sent:
                                raise ModelError("MODEL_CALL_UNCERTAIN")
                            if assistant_budget:
                                model_lock(session, shared=True)
                            try:
                                if (
                                    model not in candidate_models(
                                        session, purpose,
                                        pinned=context.expected_model_revision,
                                    )
                                    or not may_process(session, model, context)
                                ):
                                    raise ModelError("MODEL_PROCESSING_DENIED")
                                if assistant_budget:
                                    validate_assistant_payload(session, model, payload)
                            except ModelError as exc:
                                fence_error = exc
                                raise
                            sent = True

                        limit = background_call.set(
                            context.ingestion_job_id is not None or context.background
                        )
                        # The primary's first attempt keeps the configured limit
                        # untouched; a fallback or a retry is capped by the shared
                        # deadline remainder so no candidate can outlive the call.
                        timeout_token = (
                            call_timeout.set(remaining) if (attempt or position) else None
                        )
                        try:
                            result = invoke(model, payload, before_send)
                        finally:
                            if timeout_token is not None:
                                call_timeout.reset(timeout_token)
                            background_call.reset(limit)
                        if not sent:
                            raise ModelError("MODEL_UNAVAILABLE")
                except Exception as exc:
                    denial = _egress_denial(exc)
                    if denial is not None:
                        if denial.previous_connection:
                            finish(key, "UNCERTAIN")
                            raise ModelError("MODEL_CALL_UNCERTAIN") from None
                        finish(key, "FAILED_UNSENT")
                        raise ModelError("MODEL_DESTINATION_DENIED") from None
                    if not sent:
                        finish(key, "FAILED_UNSENT")
                        # The SDK can wrap a request hook rejection as a connection error.
                        if context.assistant and fence_error is not None:
                            raise fence_error from None
                        if isinstance(exc, ModelError):
                            # A protocol/capability mismatch is proven local, so the
                            # next candidate may serve the request. Policy, budget, and
                            # authority refusals stop the call instead.
                            if str(exc) == "MODEL_CAPABILITY_UNSUPPORTED":
                                last_error = exc
                                break
                            raise exc from None
                        raise ModelError("MODEL_UNAVAILABLE") from None
                    kind = rejection_kind(exc)
                    if kind == "retry" and attempt < MAX_RETRIES:
                        pending_delay = retry_delay(attempt)
                        # No prompt text, snippets, or credentials: purpose, attempt,
                        # error class, and the backoff are enough to explain the retry.
                        logging.getLogger(__name__).warning(
                            "model_call_retry purpose=%s revision=%s retry=%s error=%s delay=%.3f",
                            purpose, model.revision, attempt + 1, type(exc).__name__,
                            pending_delay,
                        )
                        attempt += 1
                        continue
                    # A definitive rejection proves the provider did not process the
                    # call, so it is recorded unsent and the next candidate may run.
                    # Only a timeout or connection failure (kind is None) leaves the
                    # outcome uncertain and blocks every replay.
                    if kind is None:
                        finish(key, "UNCERTAIN")
                        raise ModelError("MODEL_CALL_UNCERTAIN") from None
                    finish(key, "FAILED_UNSENT")
                    last_error = (
                        ModelError("MODEL_UNAVAILABLE") if kind == "retry"
                        else rejection_error(exc)
                    )
                    break

                finish(key, "SUCCEEDED", result.input_tokens, result.output_tokens)
                value = result.value
                if isinstance(value, ChatResult):
                    value = replace(value, revision=model.revision)
                return value
        raise last_error or ModelError("MODEL_UNAVAILABLE")


def finish(key: str, state: str, input_tokens: int | None = None, output_tokens: int | None = None):
    with Session(engine()) as session, session.begin():
        session.execute(text("SELECT cap_ai.finish_model_operation(:key, :state, :i, :o)"), {
            "key": key, "state": state, "i": input_tokens, "o": output_tokens,
        })


def record_probe(revision: UUID, purpose: ModelPurpose, state: str) -> None:
    """Keep every probe outcome; only SUCCEEDED satisfies the binding gate."""
    with Session(engine()) as session, session.begin():
        session.execute(text("""
            INSERT INTO cap_ai.model_probes (revision, purpose, state)
            VALUES (:revision, :purpose, :state)
        """), {"revision": revision, "purpose": purpose, "state": state})


def payload_size(payload: dict) -> int:
    """Measure a payload exactly as it is serialized for the provider."""
    return len(json.dumps(payload, ensure_ascii=False))


def candidate_models(
    session: Session, purpose: ModelPurpose, *, pinned: UUID | None = None,
) -> list[ModelBinding]:
    """The slot's model followed by its ordered, same-tier fallbacks.

    A pinned revision disables fallback entirely: the caller measured the budget
    of that revision and a different model would invalidate the measurement.
    """
    primary = binding(session, purpose)
    if primary is None:
        return []
    if pinned is not None:
        return [primary] if primary.revision == pinned else []
    candidates = [primary]
    seen = {primary.revision}
    for fallback in fallback_bindings(session, purpose):
        if fallback.purpose != purpose or fallback.execution != primary.execution:
            continue
        if fallback.revision in seen:
            continue
        seen.add(fallback.revision)
        candidates.append(fallback)
    return candidates


def capability_unsupported(
    model: ModelBinding, purpose: ModelPurpose, payload: dict,
) -> bool:
    """True only when the revision explicitly declares the capability absent."""
    return (
        purpose == ModelPurpose.LLM and bool(payload.get("tools"))
        and model.capabilities.get("tools") is False
    ) or (
        purpose == ModelPurpose.VLM
        and model.capabilities.get("vision") is False
    )


def validate_payload(model: ModelBinding, payload: dict) -> None:
    limit = model.input_chars + (1_400_000 if model.purpose == ModelPurpose.VLM else 0)
    if payload_size(payload) > limit:
        raise ModelError("MODEL_INPUT_TOO_LARGE")


def validate_assistant_payload(session: Session, model: ModelBinding, payload: dict) -> None:
    from dxos_ai.agent.context import budget_for, fits

    try:
        settings = read_assistant_settings(session)
    except AssistantConfigurationError:
        raise ModelError("ASSISTANT_UNAVAILABLE") from None
    budget = budget_for(
        model, settings.working_context_limit,
        compaction_trigger_ratio=settings.compaction_trigger_ratio,
        compaction_target_ratio=settings.compaction_target_ratio,
    )
    if not fits(payload["messages"], payload.get("tools"), budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")


def vision_payload(image: bytes, prompt: str) -> dict:
    if len(image) > 1_000_000:
        raise ModelError("MODEL_INPUT_TOO_LARGE")
    uri = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    return {"messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}},
    ]}]}


@router.post("/models/{purpose}/{revision}/probe")
def probe_model(
    purpose: ModelPurpose, revision: UUID, actor: ActorDep, session: SessionDep,
) -> dict[str, str]:
    write_access(actor, session)
    model = binding(session, purpose, revision)
    if model is None:
        raise HTTPException(404, "Model not found")
    request_id = str(uuid4())
    if not session.scalar(text("SELECT cap_ai.begin_model_operation(:key, :rev, :p)"), {
        "key": request_id, "rev": model.revision, "p": purpose,
    }):
        raise HTTPException(503, "Synthetic probe unavailable")
    audit(session, actor, "PROBE_MODEL", str(revision))
    session.commit()

    payload = {
        ModelPurpose.LLM: {"messages": [{"role": "user", "content": "Say hello."}]},
        ModelPurpose.EMBEDDING: {"input": ["Example text"]},
        ModelPurpose.VLM: vision_payload(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+aT9sAAAAASUVORK5CYII="
        ), "Describe the test image."),
        ModelPurpose.RERANKER: {"query": "Fruit", "documents": ["Apple", "Clock"]},
    }[purpose]
    sent = False

    def before_send() -> None:
        nonlocal sent
        if sent or binding(session, purpose, revision) != model:
            raise ModelError("MODEL_UNAVAILABLE")
        write_access(actor, session)
        sent = True

    try:
        model_lock(session)
        # Probe with the limit of the work the slot does: EMBEDDING and VLM index in the worker.
        limit = background_call.set(purpose in (ModelPurpose.EMBEDDING, ModelPurpose.VLM))
        try:
            result = invoke(model, payload, before_send)
        finally:
            background_call.reset(limit)
        if not sent:
            raise ModelError("MODEL_UNAVAILABLE")
    except Exception as exc:
        session.rollback()
        denial = _egress_denial(exc)
        state = (
            "UNCERTAIN" if denial.previous_connection else "FAILED_UNSENT"
        ) if denial is not None else ("UNCERTAIN" if sent else "FAILED_UNSENT")
        finish(request_id, state)
        record_probe(revision, purpose, state)
        response = getattr(exc, "response", None)
        logging.getLogger(__name__).warning(
            "Synthetic model probe failed: revision=%s state=%s provider_http_status=%s",
            revision, state, getattr(response, "status_code", None) if sent else None,
        )
        return {"state": state}
    session.commit()
    finish(request_id, "SUCCEEDED", result.input_tokens, result.output_tokens)
    record_probe(revision, purpose, "SUCCEEDED")
    return {"state": "SUCCEEDED"}
