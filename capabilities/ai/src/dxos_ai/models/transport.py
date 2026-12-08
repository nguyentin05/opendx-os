# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""The gateway's per-attempt egress seam.

``_GuardedTransport`` wraps one deployment's ``httpx`` transport so every individual
HTTP attempt — including each attempt a native ``Router`` retry makes — opens a
short-lived session, takes the shared model lock, re-runs the lease/deadline/binding/
policy/budget fence, pins the destination, sends while holding the lock, and releases it
the moment the HTTP call returns, never across a Router backoff sleep.

Shared primitives (``engine``, ``Session``, ``bindings``, ``may_process``, the resolver,
the destination guard, ``litellm_sdk``, the timeout cap, and the test hooks) are read
from the ``gateway`` module at call time via ``_gateway()``. That is deliberate: the test
suites monkeypatch ``gateway.<name>``, and Python resolves those patches in the defining
module's namespace, so reading them as ``gateway.<name>`` here keeps every existing patch
effective. The import is lazy because ``gateway`` imports this module.
"""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

import httpx
import httpx2

from dxos_ai.models.errors import ModelError
from dxos_ai.models.registry import ModelPurpose
from dxos_ai.models.validation import validate_assistant_payload
from dxos_ai.security.processing import ProcessingContext


def _gateway():
    # Lazy to avoid an import cycle (gateway imports this module); at call time it is
    # the fully initialised module, so its monkeypatched names are what we read.
    import dxos_ai.models.gateway as gateway

    return gateway


@dataclass
class _Attempt:
    """State shared with the per-deployment transport for one ``router.*()`` call.

    The transport runs once per individual HTTP attempt, including the attempts a
    native ``Router`` retry makes, so it reads the remaining wall-clock budget and the
    caller's lease from here rather than from a single long-lived loop.
    """

    purpose: ModelPurpose
    revision: UUID
    context: ProcessingContext
    payload: dict
    assistant: bool
    guard: Callable[[], None] | None
    deadline: float
    sent: bool = False
    # Set when a *later* attempt's fence refuses the send; authoritative over ``sent``,
    # which a previous attempt may already have set, so the refusal stays a pre-send one.
    fence_code: str | None = None


# Set by ModelGateway.call() for the duration of one router.*() dispatch. A transport
# with no attempt state fails closed: it never sends a request the gateway did not fence.
attempt_call: ContextVar[_Attempt | None] = ContextVar("attempt_call", default=None)

_FENCE_MARKER = "dxos_fence"


class _FenceError(Exception):
    """A pre-send refusal: nothing left the process, so the operation is unsent."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _synthetic_response(code: str) -> httpx2.Response:
    """A non-retryable 400 the transport returns for a pre-send refusal.

    Returning a 400 keeps the native Router from retrying or failing over (it only
    retries 429/500/503), and the marker lets ``call()`` recover the exact gateway error.
    """
    return httpx2.Response(
        400, json={"error": {"message": _FENCE_MARKER, "code": code}},
    )


_GATEWAY_CODES = frozenset({
    "MODEL_UNAVAILABLE", "MODEL_PROCESSING_DENIED", "MODEL_INPUT_TOO_LARGE",
    "MODEL_DESTINATION_DENIED", "MODEL_INVALID_RESPONSE", "MODEL_CALL_UNCERTAIN",
    "ASSISTANT_UNAVAILABLE",
})


def fence_code(error: BaseException) -> str | None:
    """The gateway code of a pre-send refusal, or ``None`` for a real answer.

    A synthetic transport rejection carries the marker and the code explicitly; the
    direct RERANKER seam raises a plain exception whose message is the code, which an
    SDK wrapper preserves inside the message text.
    """
    if _FENCE_MARKER in str(error):
        code = getattr(error, "code", None)
        return code if isinstance(code, str) and code else None
    for candidate in _GATEWAY_CODES:
        if candidate in str(error):
            return candidate
    return None


def _is_insufficient_quota(response: httpx2.Response) -> bool:
    try:
        body = response.read().decode("utf-8", "replace").lower()
    except Exception:
        return False
    return _gateway()._QUOTA_MARKER in body


def _fence_deployment(
    session, state: _Attempt, deployment_id: UUID | str, binding,
) -> None:
    """Re-verify the binding, deployment, processing policy and assistant budget."""
    gateway = _gateway()
    bound_now = gateway.bindings(session, state.purpose)
    if bound_now is None or bound_now[0].revision != state.revision:
        raise _FenceError("MODEL_PROCESSING_DENIED")
    if not any(str(item.deployment_id) == str(deployment_id) for item in bound_now[1]):
        raise _FenceError("MODEL_UNAVAILABLE")
    if not gateway.may_process(session, binding, state.context):
        raise _FenceError("MODEL_PROCESSING_DENIED")
    if state.assistant:
        try:
            validate_assistant_payload(session, binding, state.payload)
        except ModelError as exc:
            raise _FenceError(str(exc)) from None


class _GuardedTransport(httpx2.HTTPTransport):
    """The single egress seam for one deployment, wrapped around each HTTP attempt.

    Every attempt opens a short-lived ``Session``, takes the shared ``model_lock``,
    re-runs the lease/deadline/bindings/may-process/assistant fence, applies the
    destination guard, sends the request while holding the lock, and closes the
    session the moment the HTTP call returns — never across a Router backoff sleep.
    """

    def __init__(self, deployment_id: UUID, binding) -> None:
        super().__init__(retries=0)
        self._deployment_id = str(deployment_id)
        self._binding = binding

    def _deliver(self, request: httpx2.Request, state: _Attempt) -> httpx2.Response:
        hook = _gateway()._send_hook
        if hook is not None:
            return hook(self._binding, state, request)
        return super().handle_request(request)

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        state = attempt_call.get()
        try:
            response = self._guarded(request, state)
        except _FenceError as refusal:
            if state is not None:
                # A retry whose fence now refuses the send: remember the reason so
                # call() records it as a pre-send refusal, not a post-send rejection.
                state.fence_code = refusal.code
            return _synthetic_response(refusal.code)
        if response.status_code == 502:
            # 502 is absent from litellm's RetryPolicy map and would fall to the
            # non-retryable DefaultRetries; surface it as 503 so a bad gateway is
            # retried and failed over like any other transient answer.
            raise _gateway().litellm_sdk().ServiceUnavailableError(
                "Bad gateway", llm_provider="openai", model=self._binding.name,
            )
        if response.status_code == 429 and _is_insufficient_quota(response):
            # A quota rejection is permanent; answering it as a non-retryable fence
            # response records FAILED_UNSENT without failing over to another provider.
            if state is not None:
                state.fence_code = "MODEL_UNAVAILABLE"
            return _synthetic_response("MODEL_UNAVAILABLE")
        return response

    def _guarded(
        self, request: httpx2.Request, state: _Attempt | None,
    ) -> httpx2.Response:
        gateway = _gateway()
        if state is None:
            raise _FenceError("MODEL_UNAVAILABLE")
        if state.guard is not None:
            try:
                state.guard()
            except ModelError as exc:
                raise _FenceError(str(exc)) from None
            except Exception:
                raise _FenceError("MODEL_UNAVAILABLE") from None
        remaining = state.deadline - gateway.time.monotonic()
        if remaining <= 0:
            raise _FenceError("MODEL_UNAVAILABLE")
        gateway._cap_timeout(request, remaining)
        if gateway._pre_send_hook is not None:
            # Between admission and the send, before the lock is taken: the offline
            # suites change live policy here and expect the fence below to notice.
            gateway._pre_send_hook(state)
        if gateway._send_hook is not None:
            def check_request(_request: httpx2.Request) -> None:
                return None
        else:
            try:
                sent_ip = gateway.resolve_destination(self._binding)
            except ValueError:
                raise _FenceError("MODEL_UNAVAILABLE") from None
            check_request = gateway.destination_guard(self._binding, sent_ip, lambda: None)

        # The request runs while the shared lock is held; the session (and lock) close
        # the instant the HTTP call returns, never across a Router backoff sleep.
        with gateway.Session(gateway.engine()) as session, session.begin():
            gateway.model_lock(session, shared=True)
            _fence_deployment(session, state, self._deployment_id, self._binding)
            try:
                check_request(request)
            except ModelError as exc:
                raise _FenceError(str(exc)) from None
            state.sent = True
            try:
                return self._deliver(request, state)
            except (httpx2.TransportError, httpx.TransportError) as exc:
                # A failure below HTTP is ambiguous: the provider may have processed
                # the call. Surface it as a timeout the Router never retries.
                raise gateway.litellm_sdk().Timeout(
                    "Model transport failure", llm_provider="openai",
                    model=self._binding.name,
                ) from exc
