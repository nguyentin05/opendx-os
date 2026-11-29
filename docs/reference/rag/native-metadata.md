---
title: Native knowledge metadata and jobs
description: cap-ai metadata ownership, jobs, leases, delegations, and migration.
diataxis: reference
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# Knowledge metadata and jobs

Alembic owns the `cap_ai` schema. Core owns users, roles, applications,
file originals and its own migration ledger. An AI document records a
private file identity and owner or an app and a declared source identity.
Versions identify verified bytes and current publication provenance.
Grants bind a named user to the app source's incarnation and authority
generation. A document has one desired version and at most one active
version.

Registration writes the document, version and job in one transaction. The
dispatcher queues eligible current sources and polls every two seconds. A
missing or disabled model or a processing denial keeps a job pending
without consuming a broker or processing attempt. Expired leases and
undispatched jobs are recovered with bounded retries.

The worker stages every text chunk and its provenance in one transaction,
then persists embeddings in stable batches of eight. It yields after a
45-second embedding slice and resumes from committed vectors. Each write
checks the lease, desired version, live source and target revision. A
known-unsent failure backs off and uses a new attempt. When the ledger
records a possible send or a success and the batch is missing, indexing
fails with `MODEL_CALL_UNCERTAIN` until an authorized user explicitly
accepts a new attempt.

Finalization sets the job and version to `READY` and activates the version
in the same transaction. Search and citations require a positive
`chunk_count`, exactly that many contiguous chunk ordinals, and a
published `indexed_embedding_revision` equal to the current enabled
embedding revision. Every vector must match that revision and dimension.
A revision switch immediately hides incompatible indexes from all live
retrieval. The dispatcher requeues current desired versions and reuses
their staged text. Disabling the slot pauses dispatch. Reenabling the same
revision can restore compatible published versions immediately.

Alembic revision `0008` preserves the originals, document/version IDs,
grants, messages, chunks and model ledger. It keeps complete compatible
legacy indexes published, and queues current desired legacy READY
versions with missing or incompatible vectors. Existing failed jobs
require an authorized retry. Protected originals remain in Core File
Service storage or immutable package artifacts.

Alembic revision `0009` replaces the per-app/per-purpose policy table with
the constrained `cap_ai.processing_settings` singleton and preserves every
other table. Upgrade starts both hosted knowledge switches disabled; a
missing singleton denies hosted knowledge. The dispatcher treats a disabled
class the same way it treats a missing model: the job waits with
`MODEL_PROCESSING_DENIED`, keeps its staged text and ledger, and resumes
when the class is enabled. Disabling hosted knowledge never deletes
documents, vectors or history and does not bypass the current READ and
readiness checks. See [ADR 0014](../../adr/0014-global-model-processing-policy.md).
