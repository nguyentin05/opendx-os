# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from functools import lru_cache
from typing import Annotated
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
    # Interactive calls: an Assistant turn holds its lease for 200 s across several calls.
    ai_model_timeout_seconds: Annotated[float, Field(gt=0, le=120)] = 18.0
    # Worker calls: a task stops at 240 s, after parsing and up to a 45 s embedding slice.
    ai_model_background_timeout_seconds: Annotated[float, Field(gt=0, le=180)] = 120.0
    # Optional rerank qualification, keyed by the immutable reranker revision. Empty
    # until the owner calibrates and enables a model; scores alone never filter.
    ai_rerank_calibration: dict[str, float] = Field(default_factory=dict)
    # Assistant pre-retrieval hints: one metadata-only cosine probe per turn.
    ai_kb_hint_top_k: int = Field(default=5, ge=1, le=20)
    ai_kb_hint_min_similarity: float = Field(default=0.55, ge=0.0, le=1.0)
    ai_kb_hint_high_confidence: float = Field(default=0.78, ge=0.0, le=1.0)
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
