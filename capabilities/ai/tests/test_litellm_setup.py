# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""LiteLLM is set up once per process, and its model catalog is read once."""

import os

from dxos_ai.agent import context
from dxos_ai.models import gateway


def test_litellm_is_set_up_once_with_offline_quiet_defaults() -> None:
    gateway.litellm_sdk.cache_clear()
    first = gateway.litellm_sdk()
    assert gateway.litellm_sdk() is first
    assert gateway.litellm_sdk.cache_info().misses == 1
    assert os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
    assert first.telemetry is False
    assert first.suppress_debug_info is True


def test_model_catalog_is_read_once(monkeypatch) -> None:
    import litellm.utils

    calls = []
    monkeypatch.setattr(
        litellm.utils, "get_bundled_model_cost_map", lambda: calls.append(1) or {"m": {}})
    context._model_catalog.cache_clear()
    try:
        for _ in range(3):
            assert context._model_catalog() == {"m": {}}
        assert calls == [1]
    finally:
        context._model_catalog.cache_clear()
