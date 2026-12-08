# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from sqlalchemy import text
from test_embedding_readiness import bind_embedding


def test_revision_mismatch_never_dispatches(admin_db, actors, monkeypatch):
    from uuid import uuid4

    import pytest

    from dxos_ai.models import gateway
    from dxos_ai.security.processing import ProcessingContext

    with admin_db.begin() as db:
        bind_embedding(db)
    monkeypatch.setattr(gateway, "invoke", lambda *args: pytest.fail("unexpected dispatch"))
    monkeypatch.setattr(gateway, "_send_hook", lambda *args: pytest.fail("unexpected dispatch"))
    context = ProcessingContext(actors["user"], str(uuid4()), expected_model_revision=uuid4())
    with admin_db.connect() as db:
        before = db.scalar(text("SELECT count(*) FROM cap_ai.model_operations"))
    with pytest.raises(gateway.ModelError, match="MODEL_UNAVAILABLE"):
        gateway.ModelGateway().embed(["query"], context)
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM cap_ai.model_operations")) == before
