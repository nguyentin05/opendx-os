---
title: Knowledge contract
description: Versioned application policy, document ACLs, and file admission.
diataxis: reference
audience: [app-author, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# Knowledge v1

`spec.knowledge` is optional and requires `version: 1` and `cap-ai`.
The optional `application` block enables a runtime application library and
requires `cap-process`. Its `allowedRoles` defines the ceiling for READ and
`manageRoles` defines MANAGE. Both lists are nonempty, unique, and use app-owned
roles. The optional `personalLibrary` block declares `enabled` and an app-owned
`allowedRoles` list. An installation permits one enabled Personal Library.
Either enabled policy permits `tables: []` without table commands or workflows.

The Operator publishes policy with the app registry transaction.
`core.apps.publication_generation` advances on an effective application policy
change, removal or reintroduction. An identical or role-reordered policy keeps
the fence. Failed application updates keep the live policy. [ADR 0015](../../adr/0015-runtime-application-knowledge-policy.md)

A registered application document specifies `ROLE` or `RESTRICTED` and a
nonempty set of app-owned roles within the app ceiling. READ requires a
current role in both sets. RESTRICTED also requires a named grant for the
document's current access epoch and the app's current policy generation.
An effective document ACL change rotates the epoch. MANAGE authorizes upload,
registration, and document administration. READ uses the same rule regardless
of the uploader, manager, or platform role. [Authorization](authorization.md)

## Core file admission

`core.files.read_policy` is immutable and accepts `APP_ATTACHMENT` (default),
`OWNER_ONLY`, and `APP_KNOWLEDGE`. Core retains the original app, uploader,
content hash, and object identity. App documents remain associated with their
application after the uploader leaves.

The personal and application upload endpoints accept multipart fields
`app_id` and `file`, with PDF or Markdown up to 20 MiB. The service stamps
`OWNER_ONLY` after checking the caller's active Personal Library eligibility,
or `APP_KNOWLEDGE` after checking current app MANAGE. Both use quarantine,
malware scanning, and CLEAN admission. Only an application's verified uploader
with current MANAGE can poll the application file's scan status. Hasura
continues to serve eligible personal scan state. Its file branches admit only
the two existing policies. Commands and attachment relationships exclude
APP_KNOWLEDGE files. The File Service checks current document READ independently
of upload and scan status before emitting APP_KNOWLEDGE originals.

Protected file routes use strict token verification and current database grants.
The AI Compose overlay can gate personal and app uploads independently.
[Knowledge API](api.md) · [Application knowledge cutover](../../guides/knowledge/application-knowledge.md)
