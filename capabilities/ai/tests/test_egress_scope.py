# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""The socket-level egress guard that backstops the pinned HTTP client."""

import socket

import pytest

from dxos_ai.models.egress import EgressDenied, EgressScope, suspend_egress


def listening() -> tuple[socket.socket, tuple[str, int]]:
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    return server, server.getsockname()


def connect(address: tuple[str, int]) -> None:
    with socket.socket() as client:
        client.settimeout(1)
        client.connect(address)


def test_enforce_blocks_an_unlisted_destination():
    server, address = listening()
    try:
        with EgressScope("enforce", frozenset()):
            with pytest.raises(EgressDenied, match="model egress denied"):
                connect(address)
    finally:
        server.close()


def test_denied_socket_records_whether_an_allowed_connection_preceded_it():
    scope = EgressScope("enforce", frozenset({("192.0.2.10", 443)}))
    scope.check(("192.0.2.10", 443))
    with pytest.raises(EgressDenied) as denied:
        scope.check(("198.51.100.10", 443))
    assert denied.value.previous_connection is True

    with pytest.raises(EgressDenied) as initial:
        EgressScope("enforce", frozenset()).check(("198.51.100.10", 443))
    assert initial.value.previous_connection is False


def test_enforce_allows_the_pinned_destination():
    server, address = listening()
    try:
        with EgressScope("enforce", frozenset({(address[0], address[1])})):
            with socket.socket() as probe:
                probe.settimeout(1)
                probe.connect(address)
                accepted, _ = server.accept()
                accepted.close()
    finally:
        server.close()


def test_audit_mode_allows_and_logs_without_payload(caplog):
    server, address = listening()
    try:
        with caplog.at_level("WARNING", logger="dxos_ai.models.egress"):
            with EgressScope("audit", frozenset()):
                with socket.socket() as client:
                    client.settimeout(1)
                    client.connect(address)
                    accepted, _ = server.accept()
                    accepted.close()
        assert "model_egress_audit" in caplog.text
        assert str(address[1]) in caplog.text
    finally:
        server.close()


def test_suspension_only_allows_an_explicit_destination_and_restores():
    allowed_server, allowed_address = listening()
    denied_server, denied_address = listening()
    try:
        with EgressScope("enforce", frozenset()):
            with suspend_egress(frozenset({allowed_address})):
                connect(allowed_address)
                accepted, _ = allowed_server.accept()
                accepted.close()
                with pytest.raises(EgressDenied):
                    connect(denied_address)
            with pytest.raises(EgressDenied):
                connect(denied_address)
    finally:
        allowed_server.close()
        denied_server.close()


def test_nested_scopes_restore_the_outer_scope():
    with EgressScope("enforce", frozenset()):
        with EgressScope("audit", frozenset()):
            pass
        with pytest.raises(EgressDenied):
            connect(("127.0.0.1", 1))


def test_non_inet_destinations_are_denied_in_enforce():
    scope = EgressScope("enforce", frozenset())
    with pytest.raises(EgressDenied):
        scope.check(("/tmp/socket",))
    with pytest.raises(EgressDenied):
        scope.check(("127.0.0.1",))
    with pytest.raises(EgressDenied):
        scope.check(("not-an-address", 443))


def test_mapped_ipv4_addresses_compare_by_their_ipv4_form():
    scope = EgressScope("enforce", frozenset({("10.0.0.7", 8000)}))
    scope.check(("::ffff:10.0.0.7", 8000, 0, 0))
