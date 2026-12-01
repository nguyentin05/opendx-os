# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from dxos_ai.config import settings
from dxos_ai.models.registry import Input
from dxos_ai.security.identity import ROLE_NAME, SessionDep, subject

MAX_BYTES = 20 * 1024 * 1024
router = APIRouter(prefix="/internal/v1")


@dataclass(frozen=True)
class VerifiedSource:
    title: str
    data: bytes
    media_type: str


def verified(data: bytes, source) -> VerifiedSource:
    if len(data) != source.size_bytes or sha256(data).hexdigest() != source.sha256:
        raise ValueError("SOURCE_CONTENT_MISMATCH")
    if source.media_type == "application/pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("SOURCE_FORMAT_INVALID")
    elif source.media_type == "text/markdown":
        data.decode("utf-8")
        if b"\x00" in data:
            raise ValueError("SOURCE_FORMAT_INVALID")
    else:
        raise ValueError("SOURCE_FORMAT_INVALID")
    return VerifiedSource(source.title, data, source.media_type)


def current_source(session: Session, document_id: UUID, version_id: UUID) -> bool:
    return bool(session.scalar(text("SELECT cap_ai.source_current(:doc,:ver)"), {
        "doc": document_id, "ver": version_id,
    }))


def service_actor(request: Request, expected: UUID | None) -> None:
    if not expected or any(key.startswith("x-hasura-") for key in request.headers):
        raise HTTPException(403, "Service identity required")
    user_id, _ = subject(request)
    if user_id != expected:
        raise HTTPException(403, "Service identity required")


def enqueue(session: Session, version_id: UUID) -> UUID:
    return session.scalar(text("""
        INSERT INTO cap_ai.ingestion_jobs(version_id) VALUES (:id)
        ON CONFLICT(version_id) DO UPDATE SET version_id=EXCLUDED.version_id RETURNING id
    """), {"id": version_id})


class Delegation(Input):
    token: str = Field(min_length=32, max_length=200)
    worker_id: UUID
    source_id: UUID


@router.post("/source-delegations/validate")
def validate_delegation(body: Delegation, request: Request, session: SessionDep) -> dict:
    cfg = settings()
    service_actor(request, cfg.rag_file_service_subject)
    if body.worker_id != cfg.rag_worker_service_subject:
        raise HTTPException(404, "Source unavailable")
    source = session.execute(text("""
        SELECT 'UPLOAD' AS source_kind,d.file_id AS source_id,d.app_id,v.sha256,
            CASE WHEN d.owner_id IS NULL THEN 'APP_KNOWLEDGE' ELSE 'OWNER_ONLY' END AS read_policy,
            cap_ai.source_uploader(d.id,v.id) AS owner_id,
            d.id AS document_id,v.id AS version_id,j.id AS job_id,j.lease_token AS lease_id,
            j.lease_until AS expires_at
        FROM cap_ai.ingestion_jobs j
        JOIN cap_ai.document_versions v ON v.id=j.version_id
        JOIN cap_ai.documents d ON d.id=v.document_id AND d.desired_version=v.id
        WHERE d.file_id=:file AND j.delegation_hash=:token AND j.state='INDEXING'
          AND j.lease_token IS NOT NULL AND j.lease_until > clock_timestamp()
          AND cap_ai.source_current(d.id,v.id)
    """), {"file": body.source_id, "token": sha256(body.token.encode()).hexdigest()})
    row = source.mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Source unavailable")
    return dict(row) | {"worker_id": body.worker_id}


class KnowledgeRead(Input):
    file_id: UUID
    actor_id: UUID
    role: str = Field(pattern=f"^{ROLE_NAME.pattern}$")


@router.post("/knowledge-file-access/validate")
def validate_knowledge_read(body: KnowledgeRead, request: Request, session: SessionDep) -> dict:
    service_actor(request, settings().rag_file_service_subject)
    source = session.execute(text("""
        SELECT d.file_id,d.app_id,d.id AS document_id,v.id AS version_id,v.sha256,
               'APP_KNOWLEDGE' AS read_policy
        FROM cap_ai.documents d JOIN cap_ai.document_versions v
          ON v.id=COALESCE(d.active_version,d.desired_version)
        WHERE d.file_id=:file_id AND d.owner_id IS NULL
          AND cap_ai.source_access(:actor_id,:role,d.id,v.id,false)
    """), body.model_dump()).mappings().one_or_none()
    if source is None:
        raise HTTPException(404, "Source unavailable")
    return dict(source)


def worker_bearer(http: httpx.Client) -> str:
    cfg = settings()
    if cfg.rag_worker_bearer_token:
        return cfg.rag_worker_bearer_token.get_secret_value()
    if not cfg.oidc_token_url or not cfg.rag_worker_client_secret:
        raise ValueError("SOURCE_IDENTITY_UNAVAILABLE")
    response = http.post(str(cfg.oidc_token_url), data={
        "grant_type": "client_credentials",
        "client_id": cfg.rag_worker_client_id,
        "client_secret": cfg.rag_worker_client_secret.get_secret_value(),
    })
    response.raise_for_status()
    return response.json()["access_token"]


def private_original(source, delegation: str) -> VerifiedSource:
    base = settings().rag_internal_file_url
    if not base:
        raise ValueError("SOURCE_STORAGE_UNAVAILABLE")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as http:
        with http.stream("GET", f"{str(base).rstrip('/')}/internal/v1/files/{source.file_id}",
                         headers={"Authorization": f"Bearer {worker_bearer(http)}",
                                  "X-Source-Delegation": delegation}) as response:
            response.raise_for_status()
            data = bytearray()
            for chunk in response.iter_bytes(65536):
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise ValueError("SOURCE_CONTENT_MISMATCH")
    return verified(bytes(data), source)
