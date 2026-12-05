# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from uuid import uuid4

import pytest
from pydantic import ValidationError

from dxos_ai.models.registry import AssistantSettingsPatch, ModelInput

INPUT_CHARS_MAX = 4_000_000
OUTPUT_TOKENS_MAX = 65_536
CONTEXT_LIMIT_MAX = 1_048_576


def model_input(**changes):
    body = {
        "provider_id": uuid4(),
        "purpose": "LLM",
        "name": "test-model",
        "input_chars": INPUT_CHARS_MAX,
        "output_tokens": OUTPUT_TOKENS_MAX,
    }
    body.update(changes)
    return ModelInput.model_validate(body)


def test_model_limits_accept_new_maxima():
    parsed = model_input()
    assert parsed.input_chars == INPUT_CHARS_MAX
    assert parsed.output_tokens == OUTPUT_TOKENS_MAX


@pytest.mark.parametrize("changes", [
    {"input_chars": INPUT_CHARS_MAX + 1},
    {"output_tokens": OUTPUT_TOKENS_MAX + 1},
])
def test_model_limits_reject_values_above_new_maxima(changes):
    with pytest.raises(ValidationError):
        model_input(**changes)


def test_assistant_context_limit_accepts_new_maximum():
    parsed = AssistantSettingsPatch.model_validate(
        {"working_context_limit": CONTEXT_LIMIT_MAX},
    )
    assert parsed.working_context_limit == CONTEXT_LIMIT_MAX


@pytest.mark.parametrize("limit", [4_095, CONTEXT_LIMIT_MAX + 1])
def test_assistant_context_limit_rejects_out_of_range(limit):
    with pytest.raises(ValidationError):
        AssistantSettingsPatch.model_validate({"working_context_limit": limit})
