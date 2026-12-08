# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from __future__ import annotations

import base64
import logging
import os
import random
import socket
import time
import warnings
from collections.abc import Callable, Sequence
from contextvars import ContextVar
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
from dxos_ai.models.errors import ModelError
from dxos_ai.models.registry import (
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
    router,
    write_access,
)

# Re-exported so every existing `gateway.X` reference keeps working unchanged; the
# definitions live in results.py / validation.py to keep this module focused.
from dxos_ai.models.results import (  # noqa: F401
    ChatResult,
    EmbeddingResult,
    ProviderResult,
    RankedCandidate,
)

# The per-attempt egress seam lives in transport.py; re-exported so gateway.<name> keeps
# resolving for callers and tests. The transport reads the shared primitives (and the
# _send_hook/_pre_send_hook seams) back from *this* module, so monkeypatch.setattr(
# gateway, ...) stays effective without a split-brain copy of any name.
from dxos_ai.models.transport import (  # noqa: F401
    _Attempt,
    _fence_deployment,
    _FenceError,
    _GuardedTransport,
    _synthetic_response,
    attempt_call,
    fence_code,
)
from dxos_ai.models.validation import (  # noqa: F401
    payload_size,
    validate_assistant_payload,
    validate_embedding_response,
    validate_payload,
    validate_rerank_response,
    vision_payload,
)
from dxos_ai.security.identity import ActorDep
from dxos_ai.security.processing import (
    ProcessingContext,
    eligible_deployments,
    may_process,  # noqa: F401  the transport reads gateway.may_process; tests patch it here
)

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
    # A provider that answered with a permanent 4xx (e.g. 403 surfaced as a plain
    # APIError) rejected the call: nothing was processed, so it is a definitive fail.
    status = getattr(error, "status_code", None)
    if isinstance(status, int) and 400 <= status < 500 and status not in (408, 429):
        return "fail"
    return None


def rejection_error(error: Exception) -> ModelError:
    """Map a definitive provider rejection to its public gateway error."""
    if isinstance(error, litellm_sdk().ContextWindowExceededError):
        return ModelError("MODEL_INPUT_TOO_LARGE")
    return ModelError("MODEL_UNAVAILABLE")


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


# Set by ModelGateway.call() for the duration of one router.*() dispatch. The transport
# reads it; it lives in transport.py so both files share one ContextVar.
_FENCE_MARKER = "dxos_fence"
# Test seams: they let the offline suites answer or mutate one individual HTTP attempt
# without touching the network. Production leaves both None and uses the real transport.
# The guarded transport reads these from this module, so monkeypatch.setattr(gateway, ...)
# binds the names the transport actually uses.
_pre_send_hook: Callable[["_Attempt"], None] | None = None
_send_hook: Callable[[ModelBinding, "_Attempt", "httpx2.Request"], httpx2.Response] | None = None


def _cap_timeout(request: httpx2.Request, remaining: float) -> None:
    """Shrink this attempt's timeout to the budget still left across Router retries.

    Lives here (not in transport.py) so the guarded transport reads it as
    ``gateway._cap_timeout`` and a test that patches it stays effective.
    """
    current = request.extensions.get("timeout")
    if not isinstance(current, dict):
        current = {}
    request.extensions["timeout"] = {
        key: min(value, remaining) if isinstance(value, (int, float)) else remaining
        for key, value in current.items()
    } or {"connect": remaining, "read": remaining, "write": remaining, "pool": remaining}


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
        # The upstream model id: a deployment may serve the revision under its own name.
        name=deployment.model_name or revision.name,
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
            deployment.model_name or "",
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


def _retry_policy(litellm) -> object:
    """Retry only a provider that answered with a transient rejection.

    litellm 1.111.0's ``RetryPolicy`` has no ``APIConnectionError``/``BadGateway`` fields;
    any class it does not list resolves through ``DefaultRetries``. ``DefaultRetries=0``
    therefore keeps timeouts and unlisted transport classes unstoppable, while the
    transport translates post-send transport failures to ``Timeout`` (never retried) and
    answered ``502`` to ``ServiceUnavailableError`` (retried).
    """
    return litellm.RetryPolicy(
        RateLimitErrorRetries=2,
        InternalServerErrorRetries=2,
        ServiceUnavailableErrorRetries=2,
        TimeoutErrorRetries=0,
        ContentPolicyViolationErrorRetries=0,
        AuthenticationErrorRetries=0,
        BadRequestErrorRetries=0,
        NotFoundErrorRetries=0,
        DefaultRetries=0,
    )


def _allowed_fails_policy(litellm) -> object:
    """Never cool a healthy endpoint for a rejection the caller caused.

    Retryable/transport classes get the spec's ``allowed_fails`` (2) so a single
    deployment may be retried twice before it cools; a permanent user-caused rejection
    gets an effectively infinite allowance so it never quarantines a healthy endpoint.
    """
    return litellm.AllowedFailsPolicy(
        RateLimitErrorAllowedFails=2,
        InternalServerErrorAllowedFails=2,
        ServiceUnavailableErrorAllowedFails=2,
        TimeoutErrorAllowedFails=2,
        BadRequestErrorAllowedFails=10**9,
        AuthenticationErrorAllowedFails=10**9,
        NotFoundErrorAllowedFails=10**9,
        ContentPolicyViolationErrorAllowedFails=10**9,
    )


def _guarded_client(deployment: DeploymentBinding, binding: ModelBinding) -> OpenAI:
    """A per-deployment SDK client whose only transport is the guarded egress seam."""
    http = httpx2.Client(
        transport=_GuardedTransport(deployment.deployment_id, binding),
        trust_env=False, follow_redirects=False,
    )
    return OpenAI(
        api_key=_decrypt_api_key(deployment.api_key_ciphertext),
        base_url=deployment.endpoint, http_client=http, max_retries=0,
    )


def _seed_clients(
    router: "Router", revision: ModelRevision, deployments: Sequence[DeploymentBinding],
) -> None:
    """Cache each deployment's guarded client under the key litellm reads per call.

    litellm overwrites ``litellm_params["client"]`` with the cached
    ``f"{deployment_id}_client"``; seeding is the supported injection point. The cache
    entry expires, so a cached router is re-seeded on every use. No ``api_key`` is set in
    the model list, so a cache miss fails closed instead of building an unguarded client.
    """
    cache = router._core._cache
    for deployment in deployments:
        cache.set_cache(
            key=f"{deployment.deployment_id}_client",
            value=_guarded_client(deployment, _binding_for(revision, deployment)),
            local_only=True,
        )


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
        # Re-seed on every use: the per-deployment client cache entry expires.
        _seed_clients(cached, revision, deployments)
        return cached
    model_list = []
    for deployment in deployments:
        params = {
            "model": f"{deployment.protocol}/{deployment.model_name or revision.name}",
            "api_base": deployment.endpoint,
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
    litellm = litellm_sdk()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        router = litellm.Router(
            model_list=model_list,
            routing_strategy="simple-shuffle",
            num_retries=2,
            allowed_fails=2,
            cooldown_time=60,
            retry_policy=_retry_policy(litellm),
            allowed_fails_policy=_allowed_fails_policy(litellm),
        )
    if key not in _router_cache and len(_router_cache) >= _ROUTER_CACHE_MAX:
        _router_cache.pop(next(iter(_router_cache)))
    _router_cache[key] = router
    _seed_clients(router, revision, deployments)
    return router


def _counts_toward_cooldown(error: Exception) -> bool:
    """A user-caused permanent rejection must not quarantine a healthy endpoint."""
    return rejection_kind(error) in ("retry", None)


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
                # Fail before the ledger claim when every eligible deployment is cooling.
                router.get_available_deployment(model=purpose.value)
            except litellm_sdk().RouterRateLimitError:
                raise ModelError("MODEL_UNAVAILABLE") from None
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

        # Retries share one wall-clock budget and one lease check per HTTP attempt; the
        # transport enforces both, so a retry never sleeps or sends past either.
        attempt = _Attempt(
            purpose=purpose, revision=revision_obj.revision, context=context,
            payload=payload, assistant=assistant_budget, guard=guard,
            deadline=time.monotonic() + model_timeout(),
        )
        if guard is not None:
            try:
                guard()
            except Exception:
                finish(key, "FAILED_UNSENT")
                raise

        limit = background_call.set(
            context.ingestion_job_id is not None or context.background
        )
        token = attempt_call.set(attempt)
        try:
            result = self._dispatch(router, purpose, revision_obj, eligible, payload)
        except Exception as exc:
            if attempt.fence_code is not None:
                # A retry's fence refused the send after an earlier attempt had sent:
                # nothing left the process on this attempt, so it stays unsent.
                finish(key, "FAILED_UNSENT")
                raise ModelError(attempt.fence_code) from None
            if isinstance(exc, _FenceError):
                # RERANKER's direct seam raises the refusal directly (nothing was sent).
                finish(key, "FAILED_UNSENT")
                raise ModelError(exc.code) from None
            if not attempt.sent:
                # No HTTP request left the process: a pre-send refusal or gate denial.
                code = fence_code(exc)
                finish(key, "FAILED_UNSENT")
                raise ModelError(code or "MODEL_UNAVAILABLE") from None
            kind = rejection_kind(exc)
            if _transport_failure(exc) or kind is None:
                # A timeout or connection failure is ambiguous: the provider may
                # already have processed the call, so it is never resent.
                finish(key, "UNCERTAIN")
                raise ModelError("MODEL_CALL_UNCERTAIN") from None
            # Exhausted retryable or permanent rejection: the provider answered, so
            # nothing was processed and the batch may be retried under a new key.
            finish(key, "FAILED_UNSENT")
            if kind == "fail":
                raise rejection_error(exc) from None
            raise ModelError("MODEL_UNAVAILABLE") from None
        finally:
            attempt_call.reset(token)
            background_call.reset(limit)

        finish(key, "SUCCEEDED", result.input_tokens, result.output_tokens)
        return result.value

    def _dispatch(
        self, router: "Router", purpose: ModelPurpose, revision_obj: ModelRevision,
        eligible: Sequence[DeploymentBinding], payload: dict,
    ) -> ProviderResult:
        """Send one logical call through ``Router``, which owns retry, failover and cooldown.

        LLM and VLM use ``router.completion``, EMBEDDING uses ``router.embedding``. RERANKER
        keeps the direct ``litellm.rerank`` path (1.111.0 has no sync ``Router.rerank``).
        """
        timeout = model_timeout()
        if purpose == ModelPurpose.RERANKER:
            # No sync ``Router.rerank`` in litellm 1.111.0: keep the direct seam, but hold
            # the shared lock across the whole HTTP attempt exactly as the guarded transport
            # does for the other purposes. ``before_send`` fences and marks the send inside
            # the destination-guard hook, which runs immediately before the wire.
            state = attempt_call.get()
            if state is None:
                raise ModelError("MODEL_UNAVAILABLE")
            deployment = eligible[0]
            binding = _binding_for(revision_obj, deployment)
            with Session(engine()) as session, session.begin():
                model_lock(session, shared=True)

                def before_send() -> None:
                    if state.guard is not None:
                        state.guard()
                    try:
                        _fence_deployment(session, state, deployment.deployment_id, binding)
                    except _FenceError as refusal:
                        state.fence_code = refusal.code
                        raise
                    state.sent = True

                return invoke(binding, payload, before_send)

        payload_named = dict(payload)
        if purpose == ModelPurpose.EMBEDDING:
            response = router.embedding(
                model=purpose.value, input=payload_named.get("input"), timeout=timeout,
            )
            prompt_tokens, _ = _usage_tokens(getattr(response, "usage", None))
            if revision_obj.dimension is None:
                raise ModelError("MODEL_INVALID_RESPONSE")
            vectors = validate_embedding_response(
                response.data, count=len(payload_named["input"]),
                dimension=revision_obj.dimension,
            )
            return ProviderResult(
                EmbeddingResult(revision_obj.revision, revision_obj.dimension, vectors),
                prompt_tokens, None,
            )

        messages = payload_named.pop("messages", [])
        response = router.completion(
            model=purpose.value, messages=messages, timeout=timeout,
            max_tokens=revision_obj.output_tokens, **payload_named,
        )
        prompt_tokens, completion_tokens = _usage_tokens(getattr(response, "usage", None))
        message = response.choices[0].message
        value = ChatResult(
            message.content, [call.model_dump() for call in (message.tool_calls or ())],
            prompt_tokens, completion_tokens,
        )
        return ProviderResult(
            value, value.input_tokens, value.output_tokens,
        )


def _usage_tokens(usage) -> tuple[int | None, int | None]:
    """The provider's reported tokens, or ``(None, None)`` when it reported none.

    LiteLLM fabricates an all-zero usage object when a provider omits one; a genuine
    zero-token completion is never made, so an all-zero usage is read as unreported.
    """
    if usage is None:
        return None, None
    prompt = getattr(usage, "prompt_tokens", None)
    completion = getattr(usage, "completion_tokens", None)
    if not prompt and not completion and not getattr(usage, "total_tokens", None):
        return None, None
    return prompt, completion



def finish(key: str, state: str, input_tokens: int | None = None, output_tokens: int | None = None):
    with Session(engine()) as session, session.begin():
        session.execute(text("SELECT cap_ai.finish_model_operation(:key, :state, :i, :o)"), {
            "key": key, "state": state, "i": input_tokens, "o": output_tokens,
        })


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
