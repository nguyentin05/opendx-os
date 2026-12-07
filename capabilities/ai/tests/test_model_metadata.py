# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Model metadata (params, capabilities, probes, fallbacks) and migration chain."""

import re
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from dxos_ai.models.registry import ModelBinding, ModelInput, ModelPurpose

VERSIONS = Path(__file__).resolve().parents[1] / "migrations" / "versions"


def model_input(**changes):
    body = {
        "provider_id": uuid4(),
        "purpose": "LLM",
        "name": "test-model",
    }
    body.update(changes)
    return ModelInput.model_validate(body)


def test_model_input_carries_bounded_params_and_capabilities():
    parsed = model_input(
        params={"temperature": 0.2, "response_format": {"type": "json_object"}},
        capabilities={"tools": True, "vision": False},
    )
    assert parsed.params["temperature"] == 0.2
    assert parsed.capabilities == {"tools": True, "vision": False}


def test_model_input_defaults_metadata_to_empty_objects():
    parsed = model_input()
    assert parsed.params == {}
    assert parsed.capabilities == {}


@pytest.mark.parametrize("changes", [
    {"params": []},
    {"params": "temperature=0.2"},
    {"capabilities": []},
    {"capabilities": True},
])
def test_model_input_refuses_non_object_metadata(changes):
    with pytest.raises(ValidationError):
        model_input(**changes)


def test_model_binding_defaults_and_reads_metadata():
    binding = ModelBinding(
        revision=uuid4(), purpose=ModelPurpose.LLM, dimension=None, name="fake",
        input_chars=100, output_tokens=10, endpoint="https://models.test.invalid/v1",
        execution="HOSTED", protocol="openai", api_key_ciphertext=None,
    )
    assert binding.params == {}
    assert binding.capabilities == {}
    explicit = binding.model_copy(update={
        "params": {"top_p": 0.9}, "capabilities": {"tools": True},
    })
    assert explicit.params == {"top_p": 0.9}
    assert explicit.capabilities == {"tools": True}


def migration_text(revision: str) -> str:
    matches = sorted(VERSIONS.glob(f"{revision}_*.py"))
    assert len(matches) == 1, matches
    return matches[0].read_text(encoding="utf-8")


def declared_revision(text: str) -> tuple[str, str | None]:
    revision = re.search(r'^revision = "([^"]+)"', text, re.MULTILINE)
    down = re.search(r'^down_revision = (?:None|"([^"]+)")', text, re.MULTILINE)
    assert revision and down
    return revision.group(1), down.group(1)


def test_0022_chains_from_0021_and_is_forward_only():
    text = migration_text("0022")
    revision, down = declared_revision(text)
    assert revision == "0022"
    assert down == "0021"
    assert "def downgrade" in text
    assert "raise RuntimeError" in text


def test_0022_removes_the_protocol_check_and_adds_gateway_tables():
    text = migration_text("0022")
    for fragment in (
        "model_providers", "protocol", "model_probes", "model_fallbacks",
        "params jsonb", "capabilities jsonb", "dxos_ai_worker", "dxos_ai_api",
    ):
        assert fragment in text
    assert "DROP CONSTRAINT" in text


def test_0022_drops_only_the_named_protocol_check():
    text = migration_text("0022")
    assert "DROP CONSTRAINT IF EXISTS model_providers_protocol_check" in text
    assert "pg_get_constraintdef" not in text
    assert "FROM pg_constraint" not in text


def test_0022_uses_valid_plpgsql_declaration_sections():
    text = migration_text("0022")
    blocks = re.findall(r"\$\$(.*?)\$\$", text, re.DOTALL)
    assert blocks
    assert all(len(re.findall(r"\bDECLARE\b", block, re.IGNORECASE)) <= 1 for block in blocks)
    assert not re.search(r"\bDECLARE\s+constraint\b", text, re.IGNORECASE)


def test_0022_probe_backfill_ignores_deleted_model_revisions():
    text = migration_text("0022")
    insert = re.search(r"INSERT INTO cap_ai\.model_probes.*?;", text, re.DOTALL)
    assert insert
    assert re.search(r"JOIN\s+cap_ai\.models\s+\w+\s+ON", insert.group(), re.IGNORECASE)


def test_0022_leaves_the_legacy_embedding_uncertainty_function_untouched():
    text = migration_text("0022")
    assert "embedding_attempt_uncertain" not in text
    assert "CREATE FUNCTION cap_ai.embedding_attempt_uncertain" in migration_text("0008")


def test_migrations_0001_to_0021_are_still_present():
    expected = {f"{number:04d}" for number in range(1, 22)}
    found = {path.name.split("_", 1)[0] for path in VERSIONS.glob("*.py")}
    assert expected <= found
