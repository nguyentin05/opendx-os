---
title: Knowledge contract
description: The knowledge v1 manifest, publication envelope, and private files.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Knowledge contract

## Knowledge v1

`spec.knowledge` is optional, explicitly versioned (`version: 1`), and requires
cap-ai. `personalLibrary` declares `enabled` and nonempty `allowedRoles` drawn
from the app-owned roles. An installation permits a single enabled library. A
validated enabled library or nonempty `sources` permits `tables: []` (no table
commands or workflows). This refines ADR 0008; a library owns no dummy
table.

`sources` entries declare `id`, safe relative `path` under `knowledge/`,
`mediaType` (`text/markdown` or `application/pdf`), `indexingProfile`
(`standard-text-v1`), and nested `access`. Paths may not traverse or resolve
symlinks outside the package root. `access.mode` is `ROLE` or `RESTRICTED`;
`access.allowedRoles` is nonempty and app-owned. `RESTRICTED` requires
`access.grantsManagedBy` naming a `grantPolicies` map entry whose nonempty
`allowedRoles` lists app-owned manager roles. Management does not grant READ.
`ROLE` has no manager policy. Flat aliases, unknown fields or versions, and
cross-app roles are invalid. Publication and indexing are separate. The Python
API verifies the current Core declaration before serving content or staging a
version.

The Operator stores a server-only `spec._publication` envelope; it is never
accepted in user manifests or CRDs. It contains `generation`, `spec_digest`,
`package_digest`, and `sources`, each binding `source_id`, `incarnation`,
`authorization_generation`, `declaration_hash`, `artifact_ref`, `sha256`,
`source_path`, `media_type`, `size_bytes`, `parser_profile`, and `safety_state`.
`core.apps.publication_generation` matches the envelope. Stored-spec decoders
retain it across unrelated application changes; public declaration schemas do not
expose artifact references or permit generation selection.

A successful changed publication increments its generation in the registry
transaction; an identical reconcile keeps it. A continuously declared source
keeps its incarnation; removing and reintroducing it replaces the incarnation.
Changes to mode, sorted allowed-role set, manager-policy ID, or resolved
manager-role set increment the source authorization generation, including
A → B → A. Content-only changes preserve that generation. Failed staging or
publication preserves the previously active definition.
The full apply is serialized across Operators, including DDL and Hasura snapshot
handling; this does not place the Operator on user request paths.

Before publication, the Operator opens package bytes relative to a confined
package root, bounds them to 20 MiB, verifies them against the declared MIME
type, and scans them locally with ClamAV. The Operator requires
deployment-owned `RAG_PACKAGE_ARTIFACT_ROOT` (private local storage) and
`CLAMAV_ADDRESS`; without them, package publication is denied.
Approved bytes are copied to immutable app/source/hash references and verified;
mutable package files and Operator uptime are no longer source-read dependencies.
This admission does not establish parser support for arbitrary PDFs. Unreferenced
staged artifacts are retained until a cleanup policy is approved.

The registry transaction writes a `knowledge.publication` durable outbox event
containing only `(app_id, generation, spec_digest)`. The workflow publisher does
not claim these events. A dedicated knowledge dispatcher must validate current
Core authority; the notification and delayed cap_ai state never authorize a source.

`core.files.read_policy` is immutable: `APP_ATTACHMENT` (default, including
legacy rows) or `OWNER_ONLY`. Original identity, owner, app, content hash, and
policy cannot be relabeled. `POST /api/cap/process/files/private/upload` accepts
only `app_id` and `file` multipart fields; the server stamps `OWNER_ONLY` and
the verified owner. It requires current DB membership in a Ready library's
declared `allowedRoles` and enabled dependencies, with no admin bypass. Ordinary
upload keeps `APP_ATTACHMENT`. Downloads independently enforce policy, CLEAN
status, and hash, and repeat current private authorization after bounded object
retrieval before emitting bytes.
Protected file routes use strict JWT verification and uncached shared authz;
identity mirroring remains a sign-in responsibility. Tokens require platform email
claims; legacy identity-only tokens are incompatible with these protected routes.

Hasura file permission branches constrain `OWNER_ONLY` to the owner, current
ACTIVE user, current role membership, Ready app, and enabled dependencies.
Attachment relationships cannot widen the private branch. Hasura tracks no
`cap_ai` table. The AI Compose overlay enables private upload; an installation
can disable it with `RAG_PRIVATE_UPLOAD_ENABLED=false`. Verify the live Core
source gate. Disabling private upload preserves originals and private guards and
performs no destructive rollback.
