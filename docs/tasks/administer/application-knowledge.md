---
title: Application knowledge
description: Enable a library, upload documents, and migrate from package knowledge.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
---

# Manage application knowledge

Declare `cap-process` and `cap-ai` in the app's capabilities and add an
application policy to its manifest. The procurement app ships this policy:

```yaml
spec:
  knowledge:
    version: 1
    application:
      allowedRoles:
        - role_procurement_requester
        - role_procurement_manager
        - role_procurement_finance
      manageRoles:
        - role_procurement_knowledge_manager
```

`allowedRoles` may read the library and `manageRoles` may upload, change access
and delete; managing doesn't grant reading. Every role in both lists must be
declared in `spec.roles`. Validate and apply the manifest with the Operator. In
the demo data, `cuong.le` holds the manage role.

1. Choose **Trung tâm tri thức** (Knowledge Center) in the Workspace sidebar,
   then the **Tri thức ứng dụng** (application knowledge) tab, and select the
   application. Workspace picks your role automatically and prefers a manage
   role; to act in another role, use **Đổi phạm vi truy cập** (change access
   scope).
2. In **Tệp tài liệu** (document file), choose a PDF or Markdown file up to
   20 MiB, select **Chế độ đọc** (reading mode) and the document roles, and
   submit. The File Service scans the file before cap-ai registers it.
3. Choose `RESTRICTED` to grant access individually, with **Cấp quyền cho từng
   người** (grant access to individual people), to users who hold an eligible
   role.

The library shows indexing progress once registered. Use deletion and a new
upload to replace a document. For details, see the
[knowledge contract](../../reference/rag/knowledge-contract.md).

## Upgrade from package knowledge

Perform the cutover in a maintenance window. Uploads stay disabled until the
last step. The commands below are for Docker Compose. `PROJECT` is the Compose
project the AI stack runs as (`opendx-os-ai` after `make ai-up`, unless
`COMPOSE_PROJECT_NAME` is set), and `DC` stands for
`docker compose -p "$PROJECT" -f compose.yaml -f compose.rag.yaml`.

1. Back up the installation ([backup and restore](../operate/backup-restore.md)).
   Keep the `package-artifacts` volume until the new stack is qualified.
2. Stop the old Operator, the dispatcher and the AI services:

    ```sh
    $DC stop operator knowledge-dispatcher cap-ai cap-ai-worker
    ```

3. Get the new release and preview the cleanup **with the new release's**
   `scripts/cleanup-package-knowledge.sql` (the old release doesn't ship it)
   while the database is still at AI revision `0014`. Point `psql` at the
   installation database as `POSTGRES_USER` (set `PGHOST`, `PGPORT`, `PGUSER`,
   `PGPASSWORD` and `PGDATABASE` from `.env`):

    ```sh
    psql -X -f <new-release>/scripts/cleanup-package-knowledge.sql
    ```

    The preview prints the package documents, versions, artifact paths and
    pending outbox events, then rolls back. Review it, then apply:

    ```sh
    psql -X -v apply=true -f <new-release>/scripts/cleanup-package-knowledge.sql
    ```

    The apply refuses while a package job or publication lease is still active
    ("let their leases expire"); wait and run it again. Keep the output: it
    lists the artifact paths to remove later.
4. Install the new release into the installation directory with its
   `scripts/install.sh <installation-dir>`. The installer keeps `.env`.
5. Migrate every manifest that declares `knowledge.sources` to
   `knowledge.application` (and raise its version) **before** the new Operator
   starts. The new Operator refuses `sources` and logs a reconcile error each
   pass.
6. Apply the Core migrations through `0010`. Compose applies Core migrations
   only when it creates a new database, so this step is required:

    ```sh
    AI_MIGRATION_DATABASE_URL="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@127.0.0.1:$POSTGRES_PORT/$POSTGRES_DB" \
      scripts/migrate-core.sh --database-url-env AI_MIGRATION_DATABASE_URL --through 0010
    ```

7. Build the new images, run the AI migration through `0015`, and start the
   stack. Alembic refuses to proceed while package rows remain.

    ```sh
    $DC build
    $DC run --rm --no-deps ai-migrate
    make ai-up
    ```

8. Retire the dispatcher:
    - delete the `dxos-rag-dispatcher` client in the Keycloak admin console
      (realm `dxos`, **Clients**);
    - remove the stopped dispatcher container with `$DC up -d --remove-orphans`;
    - remove `AI_DISPATCHER_DATABASE_PASSWORD` and the `RAG_DISPATCHER_*`
      values from `.env`;
    - after the new stack is qualified, remove the `<project>_package-artifacts`
      volume and the artifact paths the cleanup listed. `docker compose down -v`
      no longer removes that volume because no service declares it.
9. Complete the [live source checks](../../contribute/verification.md#stack-test-scripts),
   then set `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true` in `.env` and recreate
   cap-process and cap-ai with `$DC up -d cap-process cap-ai`. To populate the new library,
   upload the desired originals through Workspace.

Existing Personal Library files, IDs, history, and compatible derived indexes
are kept. A fresh installation applies the same migrations without a cleanup
step. Once APP_KNOWLEDGE files are admitted, the installation must keep matching
readers and attachment guards: to roll back to the old service versions,
restore the backed-up stack and data together.

On Kubernetes, apply the new `DXApplication` CRD, migrate the manifests, apply
the Core migrations through `0010` against the cluster database, and then roll
out the new images. This order was verified on a kind cluster upgraded from the
v0.4.0 controller. The base deployment does not run cap-ai; an application that
declares `knowledge.application` needs `cap-ai` enabled in the installation, or
the Operator refuses its policy.
