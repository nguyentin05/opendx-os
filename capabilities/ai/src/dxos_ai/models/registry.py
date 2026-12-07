# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

import json
import re
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from ipaddress import ip_address, ip_network
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from cryptography.fernet import Fernet, MultiFernet
from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from dxos_ai.config import settings
from dxos_ai.models.protocols import (
    derive_capabilities,
    protocol_list,
    protocol_spec,
    supports_purpose,
    validate_model_params,
)
from dxos_ai.security.identity import Actor, ActorDep, SessionDep, require_admin


class ModelPurpose(StrEnum):
    LLM = "LLM"
    EMBEDDING = "EMBEDDING"
    VLM = "VLM"
    RERANKER = "RERANKER"


DataClass = Literal["QUERY", "PERSONAL", "APPLICATION"]
Execution = Literal["LOCAL", "HOSTED"]
Protocol = str


class ModelBinding(BaseModel):
    revision: UUID
    purpose: ModelPurpose
    dimension: int | None
    name: str
    input_chars: int
    output_tokens: int
    endpoint: str
    execution: Execution
    protocol: Protocol
    api_key_ciphertext: bytes | None
    params: dict = Field(default_factory=dict)
    capabilities: dict = Field(default_factory=dict)


LOCAL_NETWORKS = tuple(map(ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "fc00::/7", "::1/128",
)))
METADATA_HOSTS = frozenset({
    "metadata", "metadata.google.internal", "metadata.goog", "instance-data",
})
# Cloud metadata services that resolve inside otherwise-permitted ranges.
METADATA_ADDRESSES = frozenset(map(ip_address, (
    "169.254.169.254", "169.254.170.2", "100.100.100.200", "fd00:ec2::254", "fd20:ce::254",
)))
HOST_LABEL = re.compile(r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?")


def normalized_address(address):
    return address.ipv4_mapped if address.version == 6 and address.ipv4_mapped else address


def destination_allowed(execution: Execution, address) -> bool:
    address = normalized_address(address)
    if address in METADATA_ADDRESSES:
        return False
    if address.is_multicast or address.is_unspecified or address.is_link_local:
        return False
    if execution == "HOSTED":
        return address.is_global
    return any(address in network for network in LOCAL_NETWORKS)


def valid_hostname(host: str) -> bool:
    name = host.rstrip(".")
    try:
        name = name.encode("idna").decode("ascii")
    except UnicodeError:
        return False
    labels = name.split(".")
    return len(name) <= 253 and all(HOST_LABEL.fullmatch(label) for label in labels)


def allowed_destination(execution: Execution, endpoint: str) -> None:
    url = urlsplit(endpoint)
    try:
        port = url.port
    except ValueError:
        raise ValueError("Invalid model endpoint") from None
    host = url.hostname.rstrip(".") if url.hostname else None
    permitted_scheme = url.scheme == "https" or (execution == "LOCAL" and url.scheme == "http")
    if (
        not host or not permitted_scheme
        or url.username is not None or url.password is not None
        or url.query or url.fragment or "%" in endpoint or "\\" in endpoint
        or ".." in url.path or endpoint.endswith("/")
        or any(char.isspace() or ord(char) < 32 for char in endpoint)
        or not (port is None or 0 < port < 65536)
    ):
        raise ValueError("Invalid model endpoint")
    try:
        address = ip_address(host)
    except ValueError:
        if host in METADATA_HOSTS or not valid_hostname(host):
            raise ValueError("Invalid model endpoint") from None
        return None
    if not destination_allowed(execution, address):
        raise ValueError("Unsafe model destination")
    return None


def binding(
    session: Session, purpose: ModelPurpose, revision: UUID | None = None,
) -> ModelBinding | None:
    if revision is not None:
        # A candidate may be probed or proposed before it is bound to the slot.
        query = """
            SELECT m.*, p.endpoint, p.execution, p.protocol, p.api_key_ciphertext
            FROM cap_ai.models m JOIN cap_ai.model_providers p ON p.id=m.provider_id
            WHERE m.revision=:revision AND m.purpose=:purpose AND p.enabled
        """
        args = {"purpose": purpose, "revision": revision}
    else:
        query = """
            SELECT m.*, p.endpoint, p.execution, p.protocol, p.api_key_ciphertext
            FROM cap_ai.models m JOIN cap_ai.model_providers p ON p.id=m.provider_id
            JOIN cap_ai.model_slots s ON s.purpose=m.purpose AND s.revision = m.revision
            WHERE m.purpose=:purpose AND p.enabled
        """
        args = {"purpose": purpose}
    row = session.execute(text(query), args).mappings().one_or_none()
    return ModelBinding.model_validate(row) if row else None


def fallback_bindings(session: Session, purpose: ModelPurpose) -> list[ModelBinding]:
    """Ordered enabled fallbacks for a purpose, independent of the slot's choice."""
    rows = session.execute(text("""
        SELECT m.*, p.endpoint, p.execution, p.protocol, p.api_key_ciphertext
        FROM cap_ai.model_fallbacks f
        JOIN cap_ai.models m ON m.revision=f.revision AND m.purpose=f.purpose
        JOIN cap_ai.model_providers p ON p.id=m.provider_id
        WHERE f.purpose=:purpose AND p.enabled
        ORDER BY f.position
    """), {"purpose": purpose}).mappings().all()
    return [ModelBinding.model_validate(row) for row in rows]


def ledger_key(purpose: ModelPurpose, operation_key: str, position: int = 0) -> str:
    """Keep primary identities stable; suffix only ordered fallback candidates."""
    key = f"{purpose}:{operation_key}"
    if position:
        key += f":{position}"
    return sha256(key.encode()).hexdigest()


def fresh_probe(
    session: Session, purpose: ModelPurpose, revision: UUID,
) -> bool:
    return bool(session.scalar(text("""
        SELECT EXISTS (
            SELECT 1 FROM cap_ai.model_probes
            WHERE revision=:revision AND purpose=:purpose
              AND state='SUCCEEDED'
              AND created_at >= now() - make_interval(secs => :age)
        )
    """), {
        "revision": revision, "purpose": purpose,
        "age": settings().ai_model_probe_max_age_seconds,
    }))


def model_lock(session: Session, *, shared: bool = False) -> None:
    function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    session.execute(text(f"SELECT {function}(hashtext('dxos.ai.models'))"))


def fernet() -> MultiFernet:
    """The credential cipher: the first configured key encrypts, all decrypt.

    ``AI_MODEL_MASTER_KEY`` is one Fernet key or a comma-separated rotation list.
    New writes use the first key, so rotating means prepending a new key and
    keeping the old one until every stored credential has been re-encrypted.
    """
    setting = settings().ai_model_master_key
    if setting is None:
        raise ValueError("AI_MODEL_MASTER_KEY is not configured")
    keys = [part.strip() for part in setting.get_secret_value().split(",") if part.strip()]
    if not keys:
        raise ValueError("AI_MODEL_MASTER_KEY is not configured")
    try:
        return MultiFernet([Fernet(key.encode("ascii")) for key in keys])
    except (ValueError, UnicodeEncodeError):
        raise ValueError("AI_MODEL_MASTER_KEY contains an invalid Fernet key") from None


def audit(session: Session, actor: Actor, action: str, target: str, **details: object) -> None:
    session.execute(text("""
        INSERT INTO cap_ai.model_audit (actor_id, action, target, details)
        VALUES (:actor, :action, :target, CAST(:details AS jsonb))
    """), {
        "actor": actor.user_id, "action": action, "target": target, "details": json.dumps(details),
    })


router = APIRouter(prefix="/api/cap/ai/admin")


def has_nul(value: object) -> bool:
    # A nested object is an Input of its own and reports its own field path.
    if isinstance(value, list | tuple):
        return any(map(has_nul, value))
    return isinstance(value, str) and "\x00" in value


class Input(BaseModel):
    """Base of every request body: unknown fields and NUL characters are refused."""

    model_config = ConfigDict(extra="forbid")

    # PostgreSQL text cannot hold NUL; refuse it with the field instead of failing
    # later. Before the field's own constraints, so a pattern cannot hide the reason.
    @field_validator("*", mode="before")
    @classmethod
    def refuse_nul(cls, value: object) -> object:
        if has_nul(value):
            raise PydanticCustomError("nul_character", "Text must not contain the NUL character")
        return value


class ProviderInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    execution: Execution
    endpoint: Annotated[str, Field(max_length=512)]
    protocol: Annotated[str, Field(min_length=1, max_length=64)]
    api_key: Annotated[SecretStr | None, Field(max_length=4096)] = None

    @field_validator("protocol")
    @classmethod
    def known_protocol(cls, value: str) -> str:
        protocol_spec(value)
        return value


class ProviderUpdate(Input):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    enabled: bool
    api_key: Annotated[SecretStr | None, Field(max_length=4096)] = None


class ModelInput(Input):
    provider_id: UUID
    purpose: ModelPurpose
    name: Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,199}$")]
    dimension: Annotated[int | None, Field(ge=1, le=4096)] = None
    input_chars: Annotated[int, Field(ge=1, le=4_000_000)] = 24000
    output_tokens: Annotated[int, Field(ge=1, le=65_536)] = 1024
    params: dict = Field(default_factory=dict)
    capabilities: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_dimension(self):
        if (self.dimension is not None) != (self.purpose == ModelPurpose.EMBEDDING):
            raise ValueError("Embedding models require a dimension")
        return self


class SlotInput(Input):
    revision: UUID | None


class FallbackInput(Input):
    revisions: Annotated[list[UUID], Field(max_length=16)] = Field(default_factory=list)


class ProcessingSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    allow_hosted_personal: bool
    allow_hosted_application: bool


class ProcessingSettingsPatch(Input):
    allow_hosted_personal: Annotated[bool | None, Field(strict=True)] = None
    allow_hosted_application: Annotated[bool | None, Field(strict=True)] = None

    @model_validator(mode="after")
    def require_boolean_change(self):
        provided = self.model_fields_set
        if not provided:
            raise ValueError("At least one processing setting is required")
        if any(getattr(self, name) is None for name in provided):
            raise ValueError("Processing settings must be booleans")
        return self


class ProcessingConfigurationError(RuntimeError):
    pass


def read_processing_settings(session: Session) -> ProcessingSettings:
    row = session.execute(text("""
        SELECT allow_hosted_personal, allow_hosted_application
        FROM cap_ai.processing_settings WHERE singleton
    """)).mappings().one_or_none()
    if row is None:
        raise ProcessingConfigurationError("Processing settings are not configured")
    return ProcessingSettings.model_validate(row)


def processing_configuration_error(
    error: ProcessingConfigurationError,
) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": "PROCESSING_SETTINGS_MISSING"}}, status_code=503,
    )


class AssistantSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    working_context_limit: int
    tool_inline_result_max_bytes: int
    max_tool_calls_per_turn: int
    recursion_limit: int
    tool_retrieval_limit: int
    compaction_trigger_ratio: float
    compaction_target_ratio: float

    @model_validator(mode="after")
    def valid_compaction_ratios(self):
        if not self.compaction_target_ratio < self.compaction_trigger_ratio:
            raise ValueError("Compaction target must be below the trigger ratio")
        return self

    @model_validator(mode="after")
    def valid_recursion_for_tool_calls(self):
        minimum = 2 * self.max_tool_calls_per_turn + 2
        if self.recursion_limit < minimum:
            raise ValueError(
                "recursion_limit must be at least "
                f"2 * max_tool_calls_per_turn + 2 ({minimum})"
            )
        return self


class AssistantSettingsPatch(Input):
    working_context_limit: Annotated[
        int | None, Field(strict=True, ge=4096, le=1_048_576)
    ] = None
    tool_inline_result_max_bytes: Annotated[
        int | None, Field(strict=True, ge=128, le=65536)
    ] = None
    max_tool_calls_per_turn: Annotated[int | None, Field(strict=True, ge=1, le=16)] = None
    recursion_limit: Annotated[int | None, Field(strict=True, ge=4, le=40)] = None
    tool_retrieval_limit: Annotated[int | None, Field(strict=True, ge=1, le=20)] = None
    compaction_trigger_ratio: Annotated[
        float | None, Field(strict=True, ge=0.5, le=0.95)
    ] = None
    compaction_target_ratio: Annotated[
        float | None, Field(strict=True, ge=0.2, le=0.75)
    ] = None

    @model_validator(mode="after")
    def require_setting_change(self):
        provided = self.model_fields_set
        if not provided:
            raise ValueError("At least one assistant setting is required")
        if any(getattr(self, name) is None for name in provided):
            raise ValueError("Assistant settings must be set")
        return self

    @model_validator(mode="after")
    def valid_compaction_pair(self):
        trigger = self.compaction_trigger_ratio
        target = self.compaction_target_ratio
        if trigger is not None and target is not None and not target < trigger:
            raise ValueError("Compaction target must be below the trigger ratio")
        return self

    @model_validator(mode="after")
    def valid_recursion_pair(self):
        maximum = self.max_tool_calls_per_turn
        recursion = self.recursion_limit
        if maximum is not None and recursion is not None:
            minimum = 2 * maximum + 2
            if recursion < minimum:
                raise ValueError(
                    "recursion_limit must be at least "
                    f"2 * max_tool_calls_per_turn + 2 ({minimum})"
                )
        return self


class AssistantConfigurationError(RuntimeError):
    pass


def read_assistant_settings(session: Session) -> AssistantSettings:
    row = session.execute(text("""
        SELECT working_context_limit, tool_inline_result_max_bytes,
            max_tool_calls_per_turn, recursion_limit, tool_retrieval_limit,
            compaction_trigger_ratio, compaction_target_ratio
        FROM cap_ai.assistant_settings WHERE singleton
    """)).mappings().one_or_none()
    if row is None:
        raise AssistantConfigurationError("Assistant settings are not configured")
    return AssistantSettings.model_validate(row)


def assistant_configuration_error() -> JSONResponse:
    return JSONResponse(
        {"error": {"code": "ASSISTANT_SETTINGS_MISSING"}}, status_code=503,
    )


def write_access(actor: Actor, session: Session) -> None:
    model_lock(session)
    require_admin(actor, session, lock=True)


def key_bytes(secret: SecretStr | None) -> bytes | None:
    try:
        return fernet().encrypt(secret.get_secret_value().encode()) if secret else None
    except ValueError:
        raise HTTPException(503, "Model credential encryption unavailable") from None


@router.get("/registry", response_model=dict)
def read_registry(actor: ActorDep, session: SessionDep) -> dict | JSONResponse:
    require_admin(actor, session)
    queries = {
        "providers": """
            SELECT id, name, execution, endpoint, protocol, enabled,
                api_key_ciphertext IS NOT NULL AS has_api_key
            FROM cap_ai.model_providers ORDER BY name
        """,
        "models": "SELECT * FROM cap_ai.models ORDER BY name, revision",
        "slots": "SELECT * FROM cap_ai.model_slots ORDER BY purpose",
        "audit": "SELECT * FROM cap_ai.model_audit ORDER BY id DESC LIMIT 50",
        "operations": """
            SELECT revision, purpose, state, input_tokens, output_tokens, created_at, finished_at
            FROM cap_ai.model_operations ORDER BY created_at DESC LIMIT 50
        """,
        "probes": """
            SELECT id, revision, purpose, state, created_at
            FROM cap_ai.model_probes ORDER BY created_at DESC, id DESC LIMIT 50
        """,
        "fallbacks": """
            SELECT purpose, position, revision
            FROM cap_ai.model_fallbacks ORDER BY purpose, position
        """,
    }
    processing = read_processing_settings(session)
    try:
        assistant = read_assistant_settings(session)
    except AssistantConfigurationError:
        return assistant_configuration_error()
    return {
        key: [dict(row) for row in session.execute(text(query)).mappings()]
        for key, query in queries.items()
    } | {
        "protocols": protocol_list(),
        "processing_settings": processing.model_dump(),
        "assistant_settings": assistant.model_dump(),
    }


@router.get("/protocols")
def read_protocols(actor: ActorDep, session: SessionDep) -> list[dict]:
    require_admin(actor, session)
    return protocol_list()


@router.post("/providers", status_code=201)
def add_provider(body: ProviderInput, actor: ActorDep, session: SessionDep) -> dict:
    write_access(actor, session)
    try:
        allowed_destination(body.execution, body.endpoint)
    except ValueError:
        raise HTTPException(422, "Invalid model endpoint") from None
    values = body.model_dump(exclude={"api_key"}) | {"key": key_bytes(body.api_key)}
    new_id = session.scalar(text("""
        INSERT INTO cap_ai.model_providers (name, execution, endpoint, protocol, api_key_ciphertext)
        VALUES (:name, :execution, :endpoint, :protocol, :key)
        ON CONFLICT DO NOTHING RETURNING id
    """), values)
    if new_id is None:
        raise HTTPException(409, "Provider already exists")
    audit(session, actor, "ADD_PROVIDER", str(new_id))
    session.commit()
    return {"id": new_id}


@router.patch("/providers/{provider_id}", status_code=204)
def update_provider(
    provider_id: UUID, body: ProviderUpdate, actor: ActorDep, session: SessionDep,
) -> Response:
    write_access(actor, session)
    values = body.model_dump(exclude={"api_key"}) | {
        "id": provider_id,
        "key": key_bytes(body.api_key),
        "replace_key": "api_key" in body.model_fields_set,
    }
    try:
        changed = session.execute(text("""
            UPDATE cap_ai.model_providers SET name=:name, enabled=:enabled,
                api_key_ciphertext=CASE WHEN :replace_key THEN :key ELSE api_key_ciphertext END
            WHERE id=:id
        """), values)
    except IntegrityError:
        raise HTTPException(409, "Provider name already exists") from None
    if not changed.rowcount:
        raise HTTPException(404, "Provider not found")
    audit(session, actor, "UPDATE_PROVIDER", str(provider_id), enabled=body.enabled)
    session.commit()
    return Response(status_code=204)


@router.post("/models", status_code=201)
def add_model(body: ModelInput, actor: ActorDep, session: SessionDep) -> dict:
    write_access(actor, session)
    provider = session.execute(text(
        "SELECT protocol, endpoint FROM cap_ai.model_providers WHERE id=:id"
    ), {"id": body.provider_id}).mappings().one_or_none()
    if not provider:
        raise HTTPException(404, "Provider not found")
    if not supports_purpose(provider["protocol"], body.purpose):
        raise HTTPException(422, "Provider protocol does not support this purpose")
    try:
        spec = protocol_spec(provider["protocol"])
        params = validate_model_params(spec, body.params, body.purpose)
        capabilities = derive_capabilities(
            spec, body.name, body.capabilities, endpoint=provider["endpoint"],
        )
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    values = body.model_dump()
    values.update({
        "params": json.dumps(params),
        "capabilities": json.dumps(capabilities),
    })
    revision = session.scalar(text("""
        INSERT INTO cap_ai.models(
            provider_id, purpose, name, dimension, input_chars, output_tokens,
            params, capabilities
        )
        VALUES (
            :provider_id, :purpose, :name, :dimension, :input_chars, :output_tokens,
            CAST(:params AS jsonb), CAST(:capabilities AS jsonb)
        )
        RETURNING revision
    """), values)
    audit(session, actor, "ADD_MODEL", str(revision))
    session.commit()
    return {"revision": revision}


@router.put("/slots/{purpose}", status_code=204)
def select_model(
    purpose: ModelPurpose, body: SlotInput, actor: ActorDep, session: SessionDep,
) -> Response:
    write_access(actor, session)
    if body.revision:
        selected = binding(session, purpose, body.revision)
        if selected is None:
            raise HTTPException(422, "Enabled model with this purpose required")
        if not fresh_probe(session, purpose, body.revision):
            raise HTTPException(422, "A recent successful probe is required")
        fallback_executions = session.execute(text("""
            SELECT p.execution
            FROM cap_ai.model_fallbacks f
            JOIN cap_ai.models m ON m.revision=f.revision
            JOIN cap_ai.model_providers p ON p.id=m.provider_id
            WHERE f.purpose=:purpose
        """), {"purpose": purpose}).scalars()
        if any(execution != selected.execution for execution in fallback_executions):
            raise HTTPException(409, "Clear model fallbacks before changing execution")
    session.execute(text("UPDATE cap_ai.model_slots SET revision=:rev WHERE purpose=:purpose"), {
        "rev": body.revision, "purpose": purpose,
    })
    audit(session, actor, "BIND_SLOT", purpose, revision=str(body.revision or ""))
    session.commit()
    return Response(status_code=204)


@router.put("/fallbacks/{purpose}", status_code=204)
def set_fallbacks(
    purpose: ModelPurpose, body: FallbackInput, actor: ActorDep, session: SessionDep,
) -> Response:
    write_access(actor, session)
    if purpose == ModelPurpose.EMBEDDING:
        raise HTTPException(422, "Embedding calls cannot fall back")
    primary = binding(session, purpose)
    if primary is None:
        raise HTTPException(422, "Bind a primary model before adding fallbacks")
    if len(set(body.revisions)) != len(body.revisions):
        raise HTTPException(422, "Fallback revisions must be unique")
    if primary.revision in body.revisions:
        raise HTTPException(422, "The primary model is already the first candidate")
    candidates = []
    for revision in body.revisions:
        candidate = binding(session, purpose, revision)
        if candidate is None:
            raise HTTPException(422, "Enabled model with this purpose required")
        if candidate.execution != primary.execution:
            raise HTTPException(422, "Fallbacks must share the primary execution")
        if not fresh_probe(session, purpose, revision):
            raise HTTPException(422, "A recent successful probe is required")
        candidates.append(revision)
    session.execute(text(
        "DELETE FROM cap_ai.model_fallbacks WHERE purpose=:purpose"
    ), {"purpose": purpose})
    for position, revision in enumerate(candidates):
        session.execute(text("""
            INSERT INTO cap_ai.model_fallbacks (purpose, position, revision)
            VALUES (:purpose, :position, :revision)
        """), {"purpose": purpose, "position": position, "revision": revision})
    audit(
        session, actor, "SET_FALLBACKS", purpose,
        revisions=[str(revision) for revision in candidates],
    )
    session.commit()
    return Response(status_code=204)


@router.patch("/processing-settings")
def update_processing_settings(
    body: ProcessingSettingsPatch, actor: ActorDep, session: SessionDep,
) -> dict:
    write_access(actor, session)
    current = read_processing_settings(session)
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    updated = ProcessingSettings(**(current.model_dump() | changes))
    session.execute(text("""
        UPDATE cap_ai.processing_settings
        SET allow_hosted_personal=:allow_hosted_personal,
            allow_hosted_application=:allow_hosted_application
        WHERE singleton
    """), updated.model_dump())
    audit(
        session, actor, "SET_PROCESSING_SETTINGS", "processing_settings",
        old=current.model_dump(), new=updated.model_dump(),
    )
    session.commit()
    return updated.model_dump()


@router.patch("/assistant-settings", response_model=AssistantSettings)
def update_assistant_settings(
    body: AssistantSettingsPatch, actor: ActorDep, session: SessionDep,
) -> AssistantSettings | JSONResponse:
    write_access(actor, session)
    try:
        current = read_assistant_settings(session)
    except AssistantConfigurationError:
        return assistant_configuration_error()
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    try:
        updated = AssistantSettings(**(current.model_dump() | changes))
    except ValidationError as error:
        errors = error.errors(include_url=False)
        detail = errors[0]["msg"] if errors else "Invalid assistant settings"
        raise HTTPException(422, detail.removeprefix("Value error, ")) from None
    values = updated.model_dump()
    for name in ("compaction_trigger_ratio", "compaction_target_ratio"):
        values[name] = Decimal(str(values[name]))
    row = session.execute(text("""
        UPDATE cap_ai.assistant_settings SET working_context_limit=:working_context_limit,
            tool_inline_result_max_bytes=:tool_inline_result_max_bytes,
            max_tool_calls_per_turn=:max_tool_calls_per_turn,
            recursion_limit=:recursion_limit, tool_retrieval_limit=:tool_retrieval_limit,
            compaction_trigger_ratio=:compaction_trigger_ratio,
            compaction_target_ratio=:compaction_target_ratio
        WHERE singleton RETURNING working_context_limit, tool_inline_result_max_bytes,
            max_tool_calls_per_turn, recursion_limit, tool_retrieval_limit,
            compaction_trigger_ratio, compaction_target_ratio
    """), values).mappings().one_or_none()
    if row is None:
        return assistant_configuration_error()
    confirmed = AssistantSettings.model_validate(row)
    audit(
        session, actor, "SET_ASSISTANT_SETTINGS", "assistant_settings",
        old=current.model_dump(), new=confirmed.model_dump(),
    )
    session.commit()
    return confirmed


@router.delete("/{kind}/{item}", status_code=204)
def remove_registry_entry(
    kind: Literal["providers", "models"],
    item: UUID, actor: ActorDep, session: SessionDep,
) -> Response:
    write_access(actor, session)
    table, pk = {
        "providers": ("model_providers", "id"),
        "models": ("models", "revision"),
    }[kind]
    try:
        result = session.execute(text(f"DELETE FROM cap_ai.{table} WHERE {pk}=:id"), {"id": item})
    except IntegrityError:
        raise HTTPException(409, "Registry entry is still referenced") from None
    if not result.rowcount:
        raise HTTPException(404, "Registry entry not found")
    audit(session, actor, "REMOVE_ENTRY", str(item), kind=kind)
    session.commit()
    return Response(status_code=204)
