# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from dxos_ai.models.registry import (
    DataClass,
    DeploymentBinding,
    Execution,
    ModelBinding,
    ModelPurpose,
    ProcessingConfigurationError,
    bindings,
    read_processing_settings,
)
from dxos_ai.security.identity import Actor, holds_role


@dataclass(frozen=True)
class SourceRef:
    document_id: UUID
    version_id: UUID


@dataclass(frozen=True)
class ProcessingContext:
    actor: Actor | None
    operation_key: str
    query: bool = True
    sources: tuple[SourceRef, ...] = ()
    ingestion_job_id: UUID | None = None
    ingestion_lease: UUID | None = None
    expected_model_revision: UUID | None = None
    assistant: bool = False
    requires_knowledge: bool = False
    # A late worker call (for example catalog metadata) uses the background timeout.
    background: bool = False


def knowledge_available(
    session: Session,
    deployments: Sequence[DeploymentBinding] | ModelBinding | None,
) -> bool:
    if deployments is None:
        return False
    if isinstance(deployments, ModelBinding):
        items: Sequence[DeploymentBinding | ModelBinding] = (deployments,)
    else:
        items = deployments
    if any(item.execution == "LOCAL" for item in items):
        return True
    try:
        settings = read_processing_settings(session)
    except ProcessingConfigurationError:
        return False
    return settings.allow_hosted_personal or settings.allow_hosted_application


def knowledge_available_for(session: Session, purpose: ModelPurpose) -> bool:
    """Whether the bound revision for ``purpose`` can serve knowledge at all.

    Evaluated across every enabled deployment: a revision that mixes `LOCAL` and
    `HOSTED` deployments can still serve personal knowledge through its local one.
    """
    bound = bindings(session, purpose)
    if bound is None:
        return False
    return knowledge_available(session, bound[1])


def execution_allowed(
    session: Session, execution: Execution, classes: set[tuple[DataClass, str | None]],
) -> bool:
    if not classes or execution not in ("LOCAL", "HOSTED"):
        return False
    known = {"QUERY", "PERSONAL", "APPLICATION"}
    if any(data_class not in known for data_class, _ in classes):
        return False
    if execution == "LOCAL":
        return True
    represented = {data_class for data_class, _ in classes}
    if represented == {"QUERY"}:
        return True
    try:
        settings = read_processing_settings(session)
    except ProcessingConfigurationError:
        return False
    if "PERSONAL" in represented and not settings.allow_hosted_personal:
        return False
    if "APPLICATION" in represented and not settings.allow_hosted_application:
        return False
    return True


def processing_allowed(
    session: Session, model: ModelBinding, classes: set[tuple[DataClass, str | None]],
) -> bool:
    return execution_allowed(session, model.execution, classes)


def may_process(session: Session, model: ModelBinding, context: ProcessingContext) -> bool:
    if context.actor is not None and not holds_role(session, context.actor, lock=True):
        return False
    if context.actor is None and context.ingestion_job_id is None:
        return False
    if context.ingestion_job_id is None and not context.query:
        return False
    if context.requires_knowledge and not knowledge_available_for(
        session, ModelPurpose.LLM,
    ):
        return False
    classes: set[tuple[DataClass, str | None]] = {("QUERY", None)} if context.query else set()
    if context.sources or context.ingestion_job_id is not None:
        from dxos_ai.knowledge.access import processing_classes

        source_classes = processing_classes(session, context)
        if source_classes is None:
            return False
        classes.update(source_classes)
    return processing_allowed(session, model, classes)


def eligible_deployments(
    session: Session,
    deployments: Sequence[DeploymentBinding],
    context: ProcessingContext,
    purpose: ModelPurpose,
) -> list[DeploymentBinding] | None:
    if context.actor is not None and not holds_role(session, context.actor, lock=True):
        return None
    if context.actor is None and context.ingestion_job_id is None:
        return None
    if context.ingestion_job_id is None and not context.query:
        return None
    if context.requires_knowledge and not knowledge_available_for(
        session, ModelPurpose.LLM,
    ):
        return None
    classes: set[tuple[DataClass, str | None]] = {("QUERY", None)} if context.query else set()
    if context.sources or context.ingestion_job_id is not None:
        from dxos_ai.knowledge.access import processing_classes

        source_classes = processing_classes(session, context)
        if source_classes is None:
            return None
        classes.update(source_classes)
    return [d for d in deployments if execution_allowed(session, d.execution, classes)]
