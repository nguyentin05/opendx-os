---
title: Mandatory embedding and resumable indexing
description: Search readiness, durable vector batches, and independent source registration.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# ADR 0013: Mandatory embedding and resumable indexing

Accepted on 2026-11-28.

Every searchable knowledge version must have a complete index for the
currently enabled embedding revision. App installation and personal file
registration continue independently. A missing model or denied processing
policy leaves indexing pending. Original download and historical transcripts
continue to use their existing authorization rules.

This supersedes the full-text-only readiness decisions in
[ADR 0009](0009-native-rag-identity-and-source-boundaries.md) and
[ADR 0011](0011-python-intelligence-runtime.md). Full-text ranking remains
available for ready sources. LLM, VLM, and reranking remain optional.
Source authority and the immutable model revision and no-replay rules in
[ADR 0010](0010-model-operations-without-monetary-admission.md) and
ADR 0011 still apply.

The worker stages complete text and provenance before calling the embedding
model. The existing ingestion job and chunk rows store progress. A revision
switch removes incompatible versions from live retrieval immediately, and
the existing dispatcher schedules re-embedding from saved text. The Alembic
upgrade preserves original identities and legacy data. See
[Knowledge metadata and jobs](../reference/rag/native-metadata.md) for
publication, rollout, and recovery details.

An authorized retry creates a new attempt and retains committed vectors.
Platform Admin can manage failed application indexing without a document
READ grant. Private jobs remain owner-only. See
[Knowledge and Assistant API](../reference/rag/api.md#public-knowledge-api)
for retry and progress contracts.
