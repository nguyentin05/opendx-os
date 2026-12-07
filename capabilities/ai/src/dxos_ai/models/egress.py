# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Thread-scoped socket egress enforcement for model calls.

Layer 1 of the gateway pins the OpenAI-compatible client's origin and address.
Layer 2 is this audit hook: any socket opened inside the active scope must
connect to one of the addresses the gateway already validated for the current
model endpoint. It catches a provider SDK or library that opens its own
connection outside the injected client. The scope is a ``ContextVar`` so
unrelated threads and requests stay unaffected.
"""

import logging
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from ipaddress import ip_address
from threading import Lock
from typing import Iterator, Literal

from dxos_ai.models.registry import normalized_address

EgressMode = Literal["audit", "enforce"]

_logger = logging.getLogger(__name__)
_active: ContextVar["EgressScope | None"] = ContextVar("model_egress_scope", default=None)
_suspend_depth: ContextVar[int] = ContextVar("model_egress_suspend_depth", default=0)
_install_lock = Lock()
_installed = False


class EgressDenied(PermissionError):
    """A connection outside the validated model destination was attempted."""


def _destination(address: object) -> tuple[str, int] | None:
    if not isinstance(address, (tuple, list)) or len(address) < 2:
        return None
    host, port = address[0], address[1]
    if not isinstance(host, str) or isinstance(port, bool) or not isinstance(port, int):
        return None
    if not 0 < port < 65536:
        return None
    try:
        parsed = ip_address(host)
    except ValueError:
        return None
    return str(normalized_address(parsed)), port


class EgressScope:
    def __init__(self, mode: EgressMode, allowed: frozenset[tuple[str, int]]):
        if mode not in ("audit", "enforce"):
            raise ValueError(f"unknown egress mode: {mode}")
        self.mode = mode
        self.allowed = allowed
        self._token = None

    def check(self, address: object) -> None:
        target = _destination(address)
        if target is not None and target in self.allowed:
            return
        if target is None:
            message = "model egress denied: non-IP destination"
        else:
            message = f"model egress denied: {target[0]}:{target[1]}"
        if self.mode == "enforce":
            raise EgressDenied(message)
        if target is None:
            _logger.warning("model_egress_audit non-ip destination")
        else:
            _logger.warning(
                "model_egress_audit address=%s port=%s", target[0], target[1],
            )

    def __enter__(self) -> "EgressScope":
        _install_hook()
        self._token = _active.set(self)
        return self

    def __exit__(self, *exc: object) -> None:
        if self._token is not None:
            _active.reset(self._token)
            self._token = None


def _audit(event: str, args: tuple) -> None:
    if event != "socket.connect" or _suspend_depth.get():
        return
    scope = _active.get()
    if scope is None:
        return
    address = args[1] if len(args) > 1 else ()
    scope.check(address)


def _install_hook() -> None:
    global _installed
    if _installed:
        return
    with _install_lock:
        if not _installed:
            sys.addaudithook(_audit)
            _installed = True


@contextmanager
def suspend_egress() -> Iterator[None]:
    """Allow non-model sockets (for example a DB reconnect in the send fence)."""
    token = _suspend_depth.set(_suspend_depth.get() + 1)
    try:
        yield
    finally:
        _suspend_depth.reset(token)
