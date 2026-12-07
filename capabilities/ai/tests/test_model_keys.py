# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Master-key rotation and bounded probe freshness settings."""

import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from dxos_ai.config import Settings, settings
from dxos_ai.models.registry import fernet


@pytest.fixture(autouse=True)
def fresh_settings(monkeypatch):
    monkeypatch.delenv("AI_MODEL_MASTER_KEY", raising=False)
    settings.cache_clear()
    yield
    settings.cache_clear()


def configure(monkeypatch, value: str) -> None:
    monkeypatch.setenv("AI_MODEL_MASTER_KEY", value)
    settings.cache_clear()


def test_a_single_key_round_trips(monkeypatch):
    key = Fernet.generate_key().decode()
    configure(monkeypatch, key)
    token = fernet().encrypt(b"provider credential")
    assert Fernet(key.encode()).decrypt(token) == b"provider credential"


def test_a_rotation_list_encrypts_with_the_first_key_and_reads_the_rest(monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    configure(monkeypatch, f"{new},{old}")
    multi = fernet()
    assert multi.decrypt(Fernet(old.encode()).encrypt(b"old")) == b"old"
    assert Fernet(new.encode()).decrypt(multi.encrypt(b"new")) == b"new"


def test_whitespace_around_rotation_keys_is_ignored(monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    configure(monkeypatch, f"  {new} , {old} ")
    multi = fernet()
    assert multi.decrypt(Fernet(old.encode()).encrypt(b"old")) == b"old"
    assert Fernet(new.encode()).decrypt(multi.encrypt(b"new")) == b"new"


def test_the_primary_key_rotates_after_a_restart(monkeypatch):
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    configure(monkeypatch, old)
    stale = fernet().encrypt(b"credential")
    configure(monkeypatch, f"{new},{old}")
    assert fernet().decrypt(stale) == b"credential"


@pytest.mark.parametrize("value", ["not-a-key", "short", "a" * 44])
def test_an_invalid_key_names_the_setting(monkeypatch, value):
    configure(monkeypatch, value)
    with pytest.raises(ValueError, match="AI_MODEL_MASTER_KEY"):
        fernet()


def test_a_missing_key_is_reported():
    with pytest.raises(ValueError, match="AI_MODEL_MASTER_KEY"):
        fernet()


def test_probe_freshness_defaults_to_thirty_days_and_is_bounded():
    field = Settings.model_fields["ai_model_probe_max_age_seconds"]
    assert field.default == 2_592_000
    url = "postgresql://owner:secret@127.0.0.1:5432/dxos_test"
    for value in (0, 31_536_001):
        with pytest.raises(ValidationError):
            Settings(database_url=url, ai_model_probe_max_age_seconds=value)
