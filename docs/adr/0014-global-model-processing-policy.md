---
title: Global model processing policy
description: Two installation-wide hosted knowledge switches instead of scoped processing approvals.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# ADR 0014: Global model processing policy

Accepted on 2026-11-29.

Once a Platform Admin deliberately registers and binds a hosted model, an
authorized user can send an authorized prompt without a separate QUERY
approval. Two persisted booleans replace the per-query, per-app, per-purpose
and per-revision processing matrix:

```yaml
allow_hosted_personal: false
allow_hosted_application: false
```

| Data class | LOCAL | HOSTED (active, admin-selected) |
| --- | --- | --- |
| QUERY | Allow | Allow |
| PERSONAL | Allow | `allow_hosted_personal` |
| APPLICATION | Allow | `allow_hosted_application` |

This table describes model-processing admission only. Current actor or job
authorization, live source READ, readiness and provenance, a valid model
binding, destination security and operation replay protection still apply. A
mixed payload requires every represented class to pass; a QUERY class never
overrides a denied source. Query text can contain sensitive information typed
or pasted by the user and is not assumed public. Source-derived content keeps
its provenance, including search-driven queries and conversation memory.

Both flags default false on a fresh installation and on upgrade. There is no
conversion of a legacy `ALLOW` to a global allow. This intentionally removes
legacy QUERY and LOCAL denies: a deployment that must prohibit hosted prompts
disables or unbinds its hosted models before the coordinated cutover. All four
purposes (LLM, EMBEDDING, VLM, RERANKER) share the same settings for all apps
and all current and future hosted model revisions. Admin activation and binding
of a hosted model is the approval for prompt egress, and the UI discloses that
the enabled knowledge flags apply to that destination. There is no extra
approval row, toggle, per-purpose rule or per-app exception.

The settings are a constrained singleton row in `cap_ai.processing_settings`,
readable by the API and worker and writable only by the API. A missing row is
configuration corruption that fails closed: hosted knowledge is denied rather
than synthesized. `PATCH /api/cap/ai/admin/processing-settings` accepts one or
both strict booleans, records the old and new values under
`SET_PROCESSING_SETTINGS`, and returns the confirmed object. The existing
exclusive model lock, shared pre-send lock and final authorization fence stop a
stale decision from authorizing a later send.

Hosted embedding of a denied class waits with `MODEL_PROCESSING_DENIED` under
the existing resumable indexing contract; enabling the flag lets eligible work
resume through the dispatcher. Disabling hosted knowledge does not delete
documents, vectors or history, and indexed documents stay subject to their
existing internal READ and readiness checks. Previously completed external
sends cannot be revoked.

This supersedes the processing-policy clauses of
[ADR 0009](0009-native-rag-identity-and-source-boundaries.md),
[ADR 0011](0011-python-intelligence-runtime.md) and
[ADR 0012](0012-dynamic-provider-management.md). Their source authorization,
runtime topology, transport guards, credential encryption and operation-ledger
decisions are unchanged and still apply. See
[RAG authorization](../reference/rag/authorization.md) for the current
predicates and [model administration](../guides/knowledge/models.md) for the
operator procedure.
