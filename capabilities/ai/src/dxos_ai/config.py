# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AnyHttpUrl, Field, PostgresDsn, SecretStr, TypeAdapter, field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: SecretStr
    oidc_issuer_url: str = ""
    oidc_jwks_url: AnyHttpUrl | None = None
    oidc_audience: str = "dxos-runtime"
    rag_worker_service_subject: UUID | None = None
    rag_file_service_subject: UUID | None = None
    rag_internal_file_url: AnyHttpUrl | None = None
    oidc_token_url: AnyHttpUrl | None = None
    rag_worker_client_id: str = "dxos-rag-worker"
    rag_worker_client_secret: SecretStr | None = None
    rag_worker_bearer_token: SecretStr | None = None
    ai_parser_artifacts: str = "/opt/docling-models"
    ai_model_master_key: SecretStr | None = None
    # A bound revision must have a successful probe no older than this window.
    ai_model_probe_max_age_seconds: Annotated[
        int, Field(ge=60, le=31_536_000)
    ] = 2_592_000
    # Layer 2 egress policy: "audit" logs a socket outside the pinned model
    # destination, "enforce" refuses it. Start in audit only for a rollout.
    ai_egress_guard_mode: Literal["audit", "enforce"] = "enforce"
    # Interactive calls: an Assistant turn holds its lease for 200 s across several calls.
    ai_model_timeout_seconds: Annotated[float, Field(gt=0, le=120)] = 18.0
    # Worker calls: a task stops at 240 s, after parsing, embedding, and catalog metadata.
    ai_model_background_timeout_seconds: Annotated[float, Field(gt=0, le=180)] = 120.0
    # Optional rerank qualification, keyed by the immutable reranker revision. Empty
    # until the owner calibrates and enables a model; scores alone never filter.
    ai_rerank_calibration: dict[str, float] = Field(default_factory=dict)
    # Bounds for the permission-filtered routing catalog built on every Assistant turn.
    ai_kb_catalog_max_topics_per_source: int = Field(default=4, ge=1, le=20)
    ai_kb_catalog_max_chars: int = Field(default=1200, ge=400, le=8000)
    # cap-process enforces the upload switch; cap-ai only reports it as can_upload.
    rag_app_knowledge_upload_enabled: bool = False

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            TypeAdapter(PostgresDsn).validate_python(value.get_secret_value())
        except ValueError:
            raise ValueError("invalid PostgreSQL database URL") from None
        return value


@lru_cache
def settings() -> Settings:
    return Settings()
