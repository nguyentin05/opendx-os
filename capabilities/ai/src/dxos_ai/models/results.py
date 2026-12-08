# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Immutable result types returned by the Model Gateway."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class ChatResult:
    text: str | None
    tool_calls: list[dict]
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class EmbeddingResult:
    revision: UUID
    dimension: int
    vectors: list[list[float]]


@dataclass(frozen=True)
class RankedCandidate:
    index: int
    score: float | None


@dataclass(frozen=True)
class ProviderResult:
    value: ChatResult | EmbeddingResult | list[RankedCandidate]
    input_tokens: int | None = None
    output_tokens: int | None = None
