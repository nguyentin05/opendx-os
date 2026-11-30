---
title: Application knowledge
description: Enable a library, upload documents, and migrate from package knowledge.
diataxis: how-to
audience: [app-author, operator]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# Manage application knowledge

Declare `cap-process` and `cap-ai` in the app's capabilities and add an
application policy to its manifest. For example:

```yaml
knowledge:
  version: 1
  application:
    allowedRoles: [role_procurement_requester, role_procurement_finance]
    manageRoles: [role_procurement_manager]
```

Validate and apply the manifest with the Operator. The live source test uses
this policy on the disposable procurement app. Select an eligible manager
role in Workspace to open the empty Application Knowledge library. Choose a
PDF or Markdown file up to 20 MiB, select the reading mode and document roles,
and submit. The File Service scans the file before cap-ai registers it.
Choose RESTRICTED to grant access individually to users who hold an eligible
role. The library shows indexing progress once registered. Use deletion and a
new upload to replace a document. For details, see the [knowledge contract](../../reference/rag/knowledge-contract.md).

## Upgrade from package knowledge

Perform the cutover in a maintenance window. Back up PostgreSQL and separately
retain the package artifact volume until the new stack is qualified. Stop the old
Operator publish process, package dispatcher, AI API and workers, and keep new
application uploads disabled. Wait for package job and publication leases to
expire. Review the package documents, versions, artifact references, and pending
outbox events printed by the cleanup script.

```sh
psql -X -f scripts/cleanup-package-knowledge.sql
```

Set PostgreSQL connection settings for the chosen installation before running
the command. The script requires AI revision `0014` and previews by rolling
back. Apply it with `-v apply=true` only after reviewing the inventory and
authorizing deletion. It deletes scoped package documents, dependent grants,
jobs and chunks, and their outstanding publication events. Keep the output from
the successful run. It lists the old version artifact paths for cleanup from
the dedicated volume. Inventory any staged-only artifacts from the saved old
app publication snapshots as well. Remove only these artifacts after the
database transaction succeeds and retention requirements are met. Retire the old
Keycloak dispatcher client on installations that already imported it.

Apply checksum-verified Core migrations through `0010` using
`scripts/migrate-core.sh --database-url-env AI_MIGRATION_DATABASE_URL --through 0010`.
Run Alembic through `0015`, bring up matching services, and apply manifests with
the new policies. Alembic refuses to proceed while package rows remain. Existing
Personal Library files, IDs, history and compatible derived indexes are retained.
The standard migration applies to a fresh installation without a cleanup step.

Complete the [live source checks](../../contribute/verification.md#stack-test-scripts)
before enabling application uploads with `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true`
on the matching stack. Qualify upload itself on a disposable stack with that
setting enabled. An installation that has admitted APP_KNOWLEDGE files must keep
matching readers and attachment guards. Restore the backed-up stack and data
together if a rollback to the old service versions is necessary. To populate the
new library, upload the desired originals through Workspace.
