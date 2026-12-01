# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_knowledge_access import PREFIX, seed_app, seed_file

from dxos_ai.agent.conversations import agent_actor
from dxos_ai.config import settings
from dxos_ai.database import get_session
from dxos_ai.main import create_app
from dxos_ai.security.identity import Actor, current_actor

NUL = "before\x00after"


@pytest.fixture
def api(monkeypatch):
    """The app without a database: a request with a NUL never reaches a handler."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://user@localhost/input_errors_test")
    settings.cache_clear()
    app = create_app()
    actor = Actor(uuid4(), "role_auditor", time.time() + 600)
    app.dependency_overrides[get_session] = lambda: None
    app.dependency_overrides[current_actor] = lambda: actor
    app.dependency_overrides[agent_actor] = lambda: actor
    with TestClient(app) as client:
        yield client
    settings.cache_clear()


@pytest.mark.parametrize(("method", "path", "body", "field"), [
    ("post", "/search", {"query": "\x00", "scope": {"kind": "ALL"}, "retrieval": "LEXICAL"},
     "query"),
    ("post", "/search", {"query": "ok", "scope": {"kind": "APP", "app_id": "a\x00"}},
     "scope.app_id"),
    ("post", "/answers", {"query": NUL, "scope": {"kind": "ALL"}}, "query"),
    ("post", "/conversations", {"title": NUL}, "title"),
    ("post", f"/conversations/{uuid4()}/messages", {"query": NUL}, "query"),
    ("post", "/admin/providers", {
        "name": NUL, "execution": "LOCAL", "endpoint": "http://10.0.0.1/v1", "protocol": "openai",
    }, "name"),
    ("post", "/admin/providers", {
        "name": "local", "execution": "LOCAL", "endpoint": "http://10.0.0.1/v1",
        "protocol": "openai", "api_key": NUL,
    }, "api_key"),
])
def test_nul_is_refused_with_the_field(api, method, path, body, field):
    response = getattr(api, method)(PREFIX + path, json=body)
    assert response.status_code == 422, response.text
    assert response.json() == {"error": {
        "code": "INVALID_CHARACTER", "field": field,
        "message": "Text must not contain the NUL character",
    }}


def test_other_invalid_input_names_its_field(api):
    response = api.post(PREFIX + "/search", json={"query": "", "scope": {"kind": "ALL"}})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INVALID_REQUEST"
    assert error["field"] == "query" and error["message"]


@pytest.mark.parametrize(("status", "mime", "code", "http"), [
    ("INFECTED", "application/pdf", "FILE_INFECTED", 422),
    ("QUARANTINED", "application/pdf", "FILE_NOT_SCANNED", 422),
    ("CLEAN", "image/png", "UNSUPPORTED_FORMAT", 415),
])
def test_registration_refusals_name_the_reason(client, actors, admin_db, status, mime, code, http):
    library = seed_app(admin_db, actors["user"], actors["other"], with_application=False)
    file_id = seed_file(admin_db, library.app, library.owner, mime_type=mime)
    with admin_db.begin() as db:
        db.execute(text("UPDATE core.files SET scan_status=:s WHERE id=:id"), {
            "s": status, "id": file_id,
        })
    response = client.post(f"{PREFIX}/documents", headers=client.actor_headers(library.owner),
                           json={"file_id": str(file_id)})
    assert response.status_code == http, response.text
    error = response.json()["error"]
    assert error["code"] == code and error["message"]
    if code == "UNSUPPORTED_FORMAT":
        assert error["accepted"] == ["application/pdf", "text/markdown"]
