---
title: Application knowledge
description: Publish knowledge sources as part of an application package.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

<!-- SPDX-License-Identifier: Apache-2.0 -->
<!-- Copyright 2026 DX-OS Open-Core Contributors -->
# Application knowledge

Goal: publish knowledge with an application package and verify who can find it.

In this tutorial, you add `cap-ai`, declare versioned sources, install the
package, and check the published result in the Workspace UI.

## Before you begin

- The AI services are running (`make ai-up`). See
  [AI models](../tasks/administer/ai-models.md#compose-installation).
- You have a working application package. See
  [Your first application](first-application.md).
- The `cap-ai` capability is enabled: `ENABLED_CAPABILITIES` in `.env` includes
  `cap-ai`, as it does by default.

## How application knowledge works

An application can declare local Markdown or supported text PDF sources through
Knowledge v1. Its current Core publication governs access immediately; an index
or notification replica never grants access. App `Ready` and knowledge indexing
are separate states. See the [manifest contract](../reference/rag/knowledge-contract.md),
the [Personal Library](../tasks/use/library-and-assistant.md), and
[verification](../contribute/verification.md).

## 1. Start the AI services

Start the [AI overlay](../tasks/administer/ai-models.md#compose-installation).
It runs these components:

- The Go Operator scans package bytes with ClamAV and stages verified immutable
  artifacts under `RAG_PACKAGE_ARTIFACT_ROOT`.
- The Go knowledge dispatcher delivers durable publication notifications from
  the Core outbox as its own service subject.
- The Python API checks the current app envelope and queues committed version
  IDs.
- The worker reads the same artifact volume read-only.

## 2. Declare the sources

Add cap-ai to the application's capability list and declare the sources. For
example, to enable procurement's included `knowledge/approval-policy.md`, add:

```yaml
knowledge:
  version: 1
  sources:
    - id: approval-policy
      path: knowledge/approval-policy.md
      mediaType: text/markdown
      indexingProfile: standard-text-v1
      access:
        mode: ROLE
        allowedRoles: [role_procurement_requester, role_procurement_manager, role_procurement_finance]
```

The ordinary procurement manifest doesn't enable cap-ai automatically, so its
existing installation requirements stay independent of optional knowledge.

For RESTRICTED access, declare `access.grantsManagedBy` that references a
`knowledge.grantPolicies` entry with app-owned `allowedRoles`. Never place
named-user grants in YAML. A manager's current role permits grant management
but not document READ. READ also requires a currently held allowed source role
and a named, unrevoked grant in the current authorization generation.
Application administrators have no bypass, and personal files stay ungrantable.

## 3. Install and check the publication

Install the package as in
[Your first application](first-application.md#4-install).

Expected result: the app's `core.apps` row is `Ready`. Before it records the
app, the Operator copies each declared source into its artifact storage and
scans it with ClamAV; a missing, oversized, or infected source, or one whose
content doesn't match its media type, refuses the package. App readiness is
independent of indexing: package sources become searchable when their current
embedding index is complete.

Only a current Ready publication can supply new previews, originals, or
retrieval evidence. Withdrawing an app or changing its declaration makes old
versions ineligible immediately. A current READ role must be in the manifest
ceiling. RESTRICTED sources also require a named grant from an authorized
manager. Manager views withhold content and titles unless the same caller
independently qualifies for READ.

In the Workspace UI, Application Knowledge shows indexing status, retrieval,
and grant actions for the selected app role. The Assistant resolves an eligible
app role independently. For the full rules, see
[Source authorization](../reference/rag/authorization.md).

## 4. Run the checks

1. Run the focused AI gate with `make test-ai`.
2. Run the Operator publication tests from its Go module.
3. Smoke-test a published package and a revoked role with the deployed service
   identities.
