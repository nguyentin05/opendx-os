# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import os
import random
import socket
import threading
import time
import warnings
from collections.abc import Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from ipaddress import ip_address
from typing import TYPE_CHECKING, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from litellm import Router

import httpx
import httpx2
from fastapi import HTTPException
from langsmith import traceable
from openai import APIConnectionError, OpenAI
from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.config import settings
from dxos_ai.database import engine
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    DeploymentBinding,
    ModelBinding,
    ModelPurpose,
    ModelRevision,
    SessionDep,
    allowed_destination,
    audit,
    binding,
    bindings,
    destination_allowed,
    fernet,
    model_lock,
    normalized_address,
    read_assistant_settings,
    router,
    write_access,
)
from dxos_ai.security.identity import ActorDep
from dxos_ai.security.processing import (
    ProcessingContext,
    eligible_deployments,
    may_process,
)


class ModelError(Exception):
    pass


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


def resolve_destination(model: ModelBinding) -> str:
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
    return str(addresses[0])


def destination_guard(model: ModelBinding, selected_ip: str, before_send: Callable[[], None]):
    cfg_url = urlsplit(model.endpoint)

    def check_request(request: httpx.Request | httpx2.Request) -> None:
        if (
            request.method != "POST" or request.url.scheme != cfg_url.scheme
            or request.url.host != cfg_url.hostname
            or (request.url.port or (443 if cfg_url.scheme == "https" else 80))
            != (cfg_url.port or (443 if cfg_url.scheme == "https" else 80))
            or request.url.query or not request.url.path.startswith(cfg_url.path.rstrip("/") + "/")
        ):
            raise ModelError("MODEL_DESTINATION_DENIED")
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

    selected_ip = resolve_destination(model)
    secret = (
        fernet().decrypt(model.api_key_ciphertext).decode()
        if model.api_key_ciphertext is not None else "dxos-local"
    )
    check_request = destination_guard(model, selected_ip, before_send)
    timeout = model_timeout()

    options = {
        "model": f"{model.protocol}/{model.name}",
        "api_base": model.endpoint,
        "api_key": secret,
        "timeout": timeout,
        "num_retries": 0,
        "fallbacks": [],
        "caching": False,
    }
    if model.purpose == ModelPurpose.RERANKER:
        with httpx.Client(
            event_hooks={"request": [check_request]}, trust_env=False, follow_redirects=False,
        ) as http:
            response = litellm.rerank(
                **options, **payload, client=HTTPHandler(client=http), return_documents=False,
            )
        return ProviderResult(validate_rerank_response(
            response.results, count=len(payload["documents"]),
        ))

    with httpx2.Client(
        event_hooks={"request": [check_request]}, trust_env=False, follow_redirects=False,
    ) as http:
        client = OpenAI(
            api_key=secret, base_url=model.endpoint, http_client=http,
            timeout=timeout, max_retries=0,
        )
        if model.purpose == ModelPurpose.EMBEDDING:
            response = litellm.embedding(**options, **payload, client=client)
        else:
            response = litellm.completion(
                **options, **payload, client=client, max_tokens=model.output_tokens,
            )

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
    else:
        message = response.choices[0].message
        value = ChatResult(
            message.content, [call.model_dump() for call in (message.tool_calls or ())],
            input_tokens, output_tokens,
        )
    return ProviderResult(value, input_tokens, output_tokens)


def _binding_for(revision: ModelRevision, deployment: DeploymentBinding) -> ModelBinding:
    return ModelBinding(
        revision=revision.revision,
        purpose=revision.purpose,
        dimension=revision.dimension,
        name=revision.name,
        input_chars=revision.input_chars,
        output_tokens=revision.output_tokens,
        endpoint=deployment.endpoint,
        execution=deployment.execution,
        protocol=deployment.protocol,
        api_key_ciphertext=deployment.api_key_ciphertext,
    )


def invoke_deployment(
    revision: ModelRevision,
    deployment: DeploymentBinding,
    payload: dict,
    before_send: Callable[[], None],
    router: "Router | None" = None,
) -> ProviderResult:
    """Send one attempt through the single transport seam (destination guard + fence)."""
    return invoke(_binding_for(revision, deployment), payload, before_send)


def _decrypt_api_key(ciphertext: bytes | None) -> str:
    if ciphertext is None:
        return "dxos-local"
    return fernet().decrypt(ciphertext).decode()


def _deployment_fingerprint(deployments: Sequence[DeploymentBinding]) -> str:
    parts = []
    for deployment in sorted(deployments, key=lambda item: str(item.deployment_id)):
        parts.append("|".join((
            str(deployment.deployment_id),
            deployment.endpoint,
            deployment.execution,
            deployment.protocol,
            str(deployment.weight),
            str(deployment.priority),
            str(deployment.rpm),
            str(deployment.tpm),
            deployment.api_key_ciphertext.hex()
            if deployment.api_key_ciphertext is not None else "",
        )))
    return sha256("\n".join(parts).encode()).hexdigest()


_router_cache: dict[tuple, "Router"] = {}
_ROUTER_CACHE_MAX = 64


def _router_for(
    purpose: ModelPurpose,
    revision: ModelRevision,
    deployments: Sequence[DeploymentBinding],
    execution_scope: Literal["LOCAL_ONLY", "ALL"],
) -> "Router":
    fingerprint = _deployment_fingerprint(deployments)
    key = (purpose, revision.revision, execution_scope, fingerprint)
    cached = _router_cache.get(key)
    if cached is not None:
        return cached
    model_list = []
    for deployment in deployments:
        params = {
            "model": f"{deployment.protocol}/{revision.name}",
            "api_base": deployment.endpoint,
            "api_key": _decrypt_api_key(deployment.api_key_ciphertext),
            "timeout": model_timeout(),
            "max_tokens": revision.output_tokens,
            "weight": deployment.weight,
        }
        if deployment.rpm is not None:
            params["rpm"] = deployment.rpm
        if deployment.tpm is not None:
            params["tpm"] = deployment.tpm
        model_list.append({
            "model_name": purpose.value,
            "litellm_params": params,
            "model_info": {
                "id": str(deployment.deployment_id),
                "priority": deployment.priority,
            },
        })
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        router = litellm_sdk().Router(
            model_list=model_list,
            routing_strategy="simple-shuffle",
            num_retries=0,
            allowed_fails=2,
            cooldown_time=60,
        )
    if key not in _router_cache and len(_router_cache) >= _ROUTER_CACHE_MAX:
        _router_cache.pop(next(iter(_router_cache)))
    _router_cache[key] = router
    return router


def _counts_toward_cooldown(error: Exception) -> bool:
    """A user-caused permanent rejection must not quarantine a healthy endpoint."""
    return rejection_kind(error) in ("retry", None)



def _record_deployment_failure(
    router: "Router", purpose: ModelPurpose, deployment_id: UUID, exc: Exception,
) -> None:
    """Record a post-send failure for cooldown tracking; never raises into the call."""
    kwargs = {
        "litellm_params": {"model_info": {"id": str(deployment_id)}},
        "exception": exc,
        "model": purpose.value,
    }

    async def fire() -> None:
        router.deployment_callback_on_failure(kwargs, None, time.time(), time.time())

    def run() -> None:
        # The cooldown event callback imports lazy LiteLLM modules and touches
        # deprecated loop APIs; keep that bookkeeping noise out of caller output.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            asyncio.run(fire())

    try:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            run()
        else:
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            thread.join(timeout=1.0)
    except Exception:
        pass


def _deployment_for_id(
    deployments: Sequence[DeploymentBinding], deployment_id: object,
) -> DeploymentBinding | None:
    target = str(deployment_id)
    return next((item for item in deployments if str(item.deployment_id) == target), None)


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
        key = sha256(f"{purpose}:{context.operation_key}".encode()).hexdigest()
        with Session(engine()) as session, session.begin():
            model_lock(session, shared=True)
            bound = bindings(session, purpose)
            if bound is None:
                raise ModelError("MODEL_UNAVAILABLE")
            revision_obj, deployments = bound
            if (
                context.expected_model_revision is not None
                and revision_obj.revision != context.expected_model_revision
            ):
                raise ModelError("MODEL_UNAVAILABLE")
            eligible = eligible_deployments(session, deployments, context, purpose)
            if eligible is None or not eligible:
                raise ModelError("MODEL_PROCESSING_DENIED")
            execution_scope = (
                "ALL" if any(d.execution == "HOSTED" for d in eligible) else "LOCAL_ONLY"
            )
            router = _router_for(purpose, revision_obj, eligible, execution_scope)
            try:
                picked = router.get_available_deployment(model=purpose.value)
            except litellm_sdk().RouterRateLimitError:
                raise ModelError("MODEL_UNAVAILABLE") from None
            current = _deployment_for_id(eligible, picked["model_info"]["id"])
            if current is None:
                raise ModelError("MODEL_UNAVAILABLE")
            validation_model = _binding_for(revision_obj, eligible[0])
            if not session.scalar(text("SELECT cap_ai.begin_model_operation(:key, :rev, :p)"), {
                "key": key, "rev": revision_obj.revision, "p": purpose,
            }):
                raise ModelError("MODEL_CALL_UNCERTAIN")

        try:
            validate_payload(validation_model, payload)
            if assistant_budget:
                with Session(engine()) as session:
                    validate_assistant_payload(session, validation_model, payload)
        except Exception:
            finish(key, "FAILED_UNSENT")
            raise

        attempt = 0
        tried: list[str] = []
        # Retries share one wall-clock budget, so a rejected call cannot spend
        # three times the configured limit or outlive the caller's lease.
        deadline = time.monotonic() + model_timeout()
        pending_delay = 0.0
        while True:
            if guard is not None:
                # The lease is checked before the backoff, not just before the send,
                # so a retry never sleeps or sends past the turn's deadline.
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
                            bound_now = bindings(session, purpose)
                            if (
                                bound_now is None
                                or bound_now[0].revision != revision_obj.revision
                            ):
                                raise ModelError("MODEL_PROCESSING_DENIED")
                            if not any(
                                str(item.deployment_id) == str(current.deployment_id)
                                for item in bound_now[1]
                            ):
                                raise ModelError("MODEL_UNAVAILABLE")
                            current_binding = _binding_for(revision_obj, current)
                            if not may_process(session, current_binding, context):
                                raise ModelError("MODEL_PROCESSING_DENIED")
                            if assistant_budget:
                                validate_assistant_payload(session, current_binding, payload)
                        except ModelError as exc:
                            fence_error = exc
                            raise
                        sent = True

                    limit = background_call.set(
                        context.ingestion_job_id is not None or context.background
                    )
                    # The first attempt uses the configured limit untouched; only a
                    # retry needs the shrinking remainder, so the heading call keeps
                    # reporting the limit its purpose actually has.
                    timeout_token = call_timeout.set(remaining) if attempt else None
                    try:
                        result = invoke_deployment(revision_obj, current, payload, before_send)
                    finally:
                        if timeout_token is not None:
                            call_timeout.reset(timeout_token)
                        background_call.reset(limit)
                    if not sent:
                        raise ModelError("MODEL_UNAVAILABLE")
            except Exception as exc:
                if not sent:
                    finish(key, "FAILED_UNSENT")
                    # The SDK can wrap a request hook rejection as a connection error.
                    if context.assistant and fence_error is not None:
                        raise fence_error from None
                    if isinstance(exc, ModelError):
                        raise exc from None
                    raise ModelError("MODEL_UNAVAILABLE") from None

                if _counts_toward_cooldown(exc):
                    _record_deployment_failure(router, purpose, current.deployment_id, exc)
                kind = rejection_kind(exc)
                if _transport_failure(exc) or kind is None:
                    # A timeout or connection failure is ambiguous: the provider may
                    # already have processed the call, so it is never resent.
                    finish(key, "UNCERTAIN")
                    raise ModelError("MODEL_CALL_UNCERTAIN") from None

                if kind == "retry" and attempt < MAX_RETRIES:
                    tried.append(str(current.deployment_id))
                    picked = None
                    try:
                        picked = router.get_available_deployment(
                            model=purpose.value,
                            request_kwargs={"_excluded_deployment_ids": tried},
                        )
                    except litellm_sdk().RouterRateLimitError:
                        picked = None
                    next_deployment = (
                        _deployment_for_id(eligible, picked["model_info"]["id"])
                        if picked is not None else None
                    )
                    if (
                        next_deployment is not None
                        and str(next_deployment.deployment_id) not in tried
                    ):
                        # Immediate failover: a different healthy deployment was picked,
                        # so no backoff sleep is spent before the next attempt.
                        current = next_deployment
                        pending_delay = 0.0
                    else:
                        pending_delay = retry_delay(attempt)
                    # No prompt text, snippets, or credentials: purpose, attempt, error
                    # class, and the backoff are enough to explain the retry.
                    logging.getLogger(__name__).warning(
                        "model_call_retry purpose=%s revision=%s retry=%s error=%s delay=%.3f",
                        purpose, revision_obj.revision, attempt + 1, type(exc).__name__,
                        pending_delay,
                    )
                    attempt += 1
                    continue

                # A definitive rejection proves the provider did not process the
                # call, so it is recorded unsent and may be tried again later under
                # a new key.
                finish(key, "FAILED_UNSENT")
                if kind == "fail":
                    raise rejection_error(exc) from None
                raise ModelError("MODEL_UNAVAILABLE") from None

            finish(key, "SUCCEEDED", result.input_tokens, result.output_tokens)
            return result.value


def finish(key: str, state: str, input_tokens: int | None = None, output_tokens: int | None = None):
    with Session(engine()) as session, session.begin():
        session.execute(text("SELECT cap_ai.finish_model_operation(:key, :state, :i, :o)"), {
            "key": key, "state": state, "i": input_tokens, "o": output_tokens,
        })


def payload_size(payload: dict) -> int:
    """Measure a payload exactly as it is serialized for the provider."""
    return len(json.dumps(payload, ensure_ascii=False))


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
    deployment_id: UUID | None = None,
) -> dict[str, str]:
    write_access(actor, session)
    bound = bindings(session, purpose, revision)
    if bound is None:
        raise HTTPException(404, "Model not found")
    revision_obj, deployments = bound
    if deployment_id is not None:
        chosen = next((d for d in deployments if d.deployment_id == deployment_id), None)
        if chosen is None:
            raise HTTPException(404, "Deployment not found")
    else:
        chosen = deployments[0]
    request_id = str(uuid4())
    if not session.scalar(text("SELECT cap_ai.begin_model_operation(:key, :rev, :p)"), {
        "key": request_id, "rev": revision_obj.revision, "p": purpose,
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
        if sent:
            raise ModelError("MODEL_UNAVAILABLE")
        bound_now = bindings(session, purpose, revision)
        if bound_now is None or not any(
            d.deployment_id == chosen.deployment_id for d in bound_now[1]
        ):
            raise ModelError("MODEL_UNAVAILABLE")
        write_access(actor, session)
        sent = True

    try:
        model_lock(session)
        # Probe with the limit of the work the slot does: EMBEDDING and VLM index in the worker.
        limit = background_call.set(purpose in (ModelPurpose.EMBEDDING, ModelPurpose.VLM))
        try:
            result = invoke_deployment(revision_obj, chosen, payload, before_send)
        finally:
            background_call.reset(limit)
        if not sent:
            raise ModelError("MODEL_UNAVAILABLE")
    except Exception as exc:
        session.rollback()
        state = "UNCERTAIN" if sent else "FAILED_UNSENT"
        finish(request_id, state)
        response = getattr(exc, "response", None)
        logging.getLogger(__name__).warning(
            "Synthetic model probe failed: revision=%s state=%s provider_http_status=%s",
            revision, state, getattr(response, "status_code", None) if sent else None,
        )
        return {"state": state}
    session.commit()
    finish(request_id, "SUCCEEDED", result.input_tokens, result.output_tokens)
    return {"state": "SUCCEEDED"}
