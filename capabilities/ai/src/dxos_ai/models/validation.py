# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Response-shape and payload validation for the Model Gateway.

These helpers enforce what a provider returned and what a call may send. They raise
``ModelError`` with the same codes the gateway surfaces, and depend only on the error
type and the result types — never on the gateway, so they carry no import cycle.
"""

from __future__ import annotations

import base64
import json
import math

from sqlalchemy.orm import Session

from dxos_ai.models.errors import ModelError
from dxos_ai.models.registry import (
    AssistantConfigurationError,
    ModelBinding,
    ModelPurpose,
    read_assistant_settings,
)
from dxos_ai.models.results import RankedCandidate


def validate_embedding_response(
    rows, *, count: int, dimension: int,
) -> list[list[float]]:
    """Return provider embedding rows reordered to input order after strict validation.

    A response is accepted only when it carries exactly one row per input, with the
    distinct integer indices ``0..count-1``, and each row is a finite numeric vector of
    the configured dimension that is not the zero vector. Anything else is an invalid
    provider response.
    """
    if (
        isinstance(count, bool) or not isinstance(count, int) or count < 0
        or isinstance(dimension, bool) or not isinstance(dimension, int) or dimension < 1
    ):
        raise ModelError("MODEL_INVALID_RESPONSE")
    if len(rows) != count:
        raise ModelError("MODEL_INVALID_RESPONSE")
    by_index: dict[int, list[float]] = {}
    for row in rows:
        try:
            index = row["index"]
            embedding = row["embedding"]
        except (KeyError, TypeError):
            raise ModelError("MODEL_INVALID_RESPONSE") from None
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < count:
            raise ModelError("MODEL_INVALID_RESPONSE")
        if index in by_index or not isinstance(embedding, (list, tuple)):
            raise ModelError("MODEL_INVALID_RESPONSE")
        if len(embedding) != dimension:
            raise ModelError("MODEL_INVALID_RESPONSE")
        vector = []
        for value in embedding:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ModelError("MODEL_INVALID_RESPONSE")
            if not math.isfinite(value):
                raise ModelError("MODEL_INVALID_RESPONSE")
            vector.append(float(value))
        if all(value == 0.0 for value in vector):
            raise ModelError("MODEL_INVALID_RESPONSE")
        by_index[index] = vector
    return [by_index[index] for index in range(count)]


def validate_rerank_response(results, *, count: int) -> list[RankedCandidate]:
    """Return the provider's ranked candidates after strict identity/score validation.

    Each row must carry a unique integer index into the *sent* documents and, when a
    score is present, a finite number. A provider may return only a prefix of the
    documents; a missing score is preserved as ``None`` so selection stays rank-only.
    """
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ModelError("MODEL_INVALID_RESPONSE")
    if results is None:
        raise ModelError("MODEL_INVALID_RESPONSE")
    candidates: list[RankedCandidate] = []
    seen: set[int] = set()
    for item in results:
        try:
            index = item["index"]
        except (KeyError, TypeError):
            raise ModelError("MODEL_INVALID_RESPONSE") from None
        try:
            raw_score = item["relevance_score"]
        except (KeyError, TypeError):
            raw_score = None
        if isinstance(index, bool) or not isinstance(index, int):
            raise ModelError("MODEL_INVALID_RESPONSE")
        if not 0 <= index < count or index in seen:
            raise ModelError("MODEL_INVALID_RESPONSE")
        if raw_score is not None:
            if (
                isinstance(raw_score, bool)
                or not isinstance(raw_score, (int, float))
                or not math.isfinite(raw_score)
            ):
                raise ModelError("MODEL_INVALID_RESPONSE")
            raw_score = float(raw_score)
        candidates.append(RankedCandidate(index, raw_score))
        seen.add(index)
    return candidates


def payload_size(payload: dict) -> int:
    """Measure a payload exactly as it is serialized for the provider."""
    return len(json.dumps(payload, ensure_ascii=False))


def validate_payload(model: ModelBinding, payload: dict) -> None:
    limit = model.input_chars + (1_400_000 if model.purpose == ModelPurpose.VLM else 0)
    if payload_size(payload) > limit:
        raise ModelError("MODEL_INPUT_TOO_LARGE")


def validate_assistant_payload(session: Session, model: ModelBinding, payload: dict) -> None:
    from dxos_ai.agent.context import budget_for, fits

    try:
        settings = read_assistant_settings(session)
    except AssistantConfigurationError:
        raise ModelError("ASSISTANT_UNAVAILABLE") from None
    budget = budget_for(
        model, settings.working_context_limit,
        compaction_trigger_ratio=settings.compaction_trigger_ratio,
        compaction_target_ratio=settings.compaction_target_ratio,
    )
    if not fits(payload["messages"], payload.get("tools"), budget):
        raise ModelError("MODEL_INPUT_TOO_LARGE")


def vision_payload(image: bytes, prompt: str) -> dict:
    if len(image) > 1_000_000:
        raise ModelError("MODEL_INPUT_TOO_LARGE")
    uri = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    return {"messages": [{"role": "user", "content": [
        {"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}},
    ]}]}
