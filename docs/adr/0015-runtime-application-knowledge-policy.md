---
title: Runtime application knowledge policy
description: Replace package knowledge sources with app-owned runtime uploads and a monotonic app-policy fence.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# ADR 0015: Runtime application knowledge policy

- **Status:** Accepted
- **Date:** 2026-11-30
- **Supersedes:** the package-source decisions of
  [ADR 0009](0009-native-rag-identity-and-source-boundaries.md) only. ADR 0009's
  identity, source-authority and security decisions otherwise stand, as do
  [ADR 0011](0011-python-intelligence-runtime.md) and
  [ADR 0014](0014-global-model-processing-policy.md).

## Context

Package Knowledge coupled a manifest to document paths, publication artifacts
and a dedicated dispatcher. The owner selected runtime-managed Application
Knowledge using the existing Core File Service and the existing Advanced RAG V2
and Assistant runtimes. Personal Library keeps its owner-only contract.

## Decision

A `knowledge.version: 1` declaration may contain an `application` block:

```yaml
knowledge:
  version: 1
  application:
    allowedRoles: [role_procurement_requester, role_procurement_finance]
    manageRoles: [role_procurement_manager]
```

`application` presence enables Application Knowledge; there is no separate
enable switch. Both lists are nonempty, unique and limited to roles owned by
the declaring application. `allowedRoles` is the READ ceiling, not a grant to
read every document. `manageRoles` independently grants document
administration, including access changes inside the ceiling, without content
READ. `cap-process` and `cap-ai` must be declared and enabled for the file-based
path. An absent or invalid policy denies access; a disabled app or capability
denies immediately. Personal Library declaration rules are unchanged.

Application documents reference immutable `core.files` rows with the new
`APP_KNOWLEDGE` read policy. The `read_policy` CHECK admits the new policy. The independent MIME CHECK
permits Markdown for APP_KNOWLEDGE alongside OWNER_ONLY. Columns, defaults,
foreign keys, indexes, and the immutability trigger retain their definitions. `APP_KNOWLEDGE` is not an
authorization grant and requires live document READ on the protected download route. Hasura and
attachment paths exclude it. Upload requires current MANAGE in the Ready
app; registration also requires the uploader's current MANAGE and a CLEAN file.
Document ownership belongs to the application, so content survives the
uploader's departure.

`core.apps.publication_generation` remains the monotonic application-policy
fence. It advances when the effective `application` policy changes, including
policy removal and reintroduction, and never on an identical or role-reordered
policy. A failed apply leaves the prior row and fence intact. The fence is not a
document publication generation and no longer emits package events.

`knowledge.sources`, `knowledge.grantPolicies`, package artifact staging, the
Go knowledge dispatcher and package reconcile transport are removed. There is
no compatibility ingestion path: replacement is delete plus a new upload and
registration. A forward AI migration replaces the package predicates behind the
existing `source_current`, `source_access` and `grant_eligible` contracts and
adds the runtime document ACL representation; merged migrations are not
rewritten.

## Consequences

- Runtime documents use the existing File Service scan, object storage, AI
  registration, job, Advanced RAG V2 and Assistant paths.
- READ and MANAGE stay independent; named-user `RESTRICTED` grants are fenced by
  the document access epoch and the app-policy generation.
- Package-backed development rows require an explicitly scoped cleanup before
  the schema drops package identity; personal and business data are untouched.
- Generic app reconcile, registry transactions, workflow outbox and AI job
  dispatch are independent and remain.
- See [RAG authorization](../reference/rag/authorization.md) for current
  predicates and the runtime knowledge contracts.
