---
title: Backup and restore
description: Back up and restore database metadata, object storage, and audit state together.
diataxis: how-to
audience: [operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Backup and restore

An installation keeps its state in four stores, and they must be backed up and
restored together:

| Store | Compose location | Backup file |
| --- | --- | --- |
| Platform database (`POSTGRES_DB`) | `pg-data` volume | `database.sql` |
| Kestra database (`dxos_kestra`) | `pg-data` volume | `kestra.sql` |
| Attachment bucket (`S3_BUCKET`) | `seaweedfs-data` volume | `objects/` |
| Keycloak accounts and realm settings | `keycloak-data` volume (file store) | `keycloak/` |

`core.files` stores immutable SHA-256 digests and object keys, so a restore that
changes the database or the bucket alone breaks file verification. `core.users`
refers to Keycloak account ids, so a restore without the Keycloak store leaves
users who cannot sign in.

`scripts/backup.sh` and `scripts/restore.sh` work on directories and database
URLs:

- `DATABASE_URL` (required): the platform database, as the administrator
  (`POSTGRES_USER`).
- `OBJECTS_DIR` (required): a directory that holds each object of the attachment
  bucket at its `object_key` path (`<app_id>/<file id>`). SeaweedFS's own data
  directory stores volumes, not files by key, so copy the bucket into such a
  directory with an S3 client before the backup, and back into the bucket after
  the restore. The Compose stack does not publish the SeaweedFS S3 port; run the
  client inside the Compose network.
- `KESTRA_DATABASE_URL`: the `dxos_kestra` database on the same server, as the
  administrator. Without it, `backup.sh` warns and leaves Kestra out.
- `KEYCLOAK_DATA_DIR`: a copy of Keycloak's file store
  (`/opt/keycloak/data/h2` in the `keycloak` container). Without it,
  `backup.sh` warns and leaves Keycloak out.

`restore.sh` refuses a backup that holds `kestra.sql` or `keycloak/` when the
matching variable is unset, and empties `OBJECTS_DIR` and `KEYCLOAK_DATA_DIR`
before copying the backup in.

The backup holds personal data, account e-mail addresses and password hashes.
`backup.sh` creates the backup directory with mode `0700` and its files with
mode `0600`; keep it on storage only the operators can read. The staging
directories (`OBJECTS_DIR`, `KEYCLOAK_DATA_DIR`) hold the same data: create
them with `umask 077`, so they get mode `0700` (`docker compose cp` keeps the
container's file modes).

## Client version

The scripts need the PostgreSQL 17 client (`psql`, `pg_dump`): the server is
PostgreSQL 17, and `pg_dump` refuses a newer server. Ubuntu 24.04 ships version
16; install `postgresql-client-17` from the
[PostgreSQL apt repository](https://www.postgresql.org/download/linux/ubuntu/).
Both scripts check the client version and stop with a message when it is too
old.

Without a version 17 client on the host, run the scripts with the client of a
`postgres:17` container, mounting the directories they use at the same paths:

```bash
docker run --rm --network host --user "$(id -u):$(id -g)" \
  -v "$PWD/scripts:/scripts:ro" -v /var/lib/opendx-os:/var/lib/opendx-os \
  -v /var/backups/opendx-os:/var/backups/opendx-os \
  -e DATABASE_URL -e KESTRA_DATABASE_URL -e OBJECTS_DIR -e KEYCLOAK_DATA_DIR \
  postgres:17 /scripts/backup.sh /var/backups/opendx-os/snapshot-01
```

For a single command, the `postgres` service has the same client:
`docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'`.

## Quiesced backup

1. Stop the services that write, so the stores agree with each other. Keycloak
   must be stopped for a consistent copy of its file store:

   ```bash
   docker compose stop cap-process cap-hr cap-ai cap-ai-worker knowledge-dispatcher kestra keycloak
   ```

   (`cap-ai`, `cap-ai-worker` and `knowledge-dispatcher` run only with
   `compose.rag.yaml`.)

2. Copy the bucket into `OBJECTS_DIR` and the Keycloak store into
   `KEYCLOAK_DATA_DIR`, then run the backup script:

   ```bash
   umask 077
   mkdir -p /var/lib/opendx-os/keycloak
   docker compose cp keycloak:/opt/keycloak/data/h2/. /var/lib/opendx-os/keycloak
   DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
   KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
   OBJECTS_DIR=/var/lib/opendx-os/objects \
   KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
   ./scripts/backup.sh /var/backups/opendx-os/snapshot-01
   ```

   The database dumps keep object owners and grants, so the runtime roles
   (`dxos_hasura`, `dxos_authz`, `dxos_process`, `dxos_hr`, the AI roles and
   `dxos_kestra`) keep their access after a restore. The roles themselves, and
   their passwords, come from the target installation.

3. Resume services:

   ```bash
   docker compose start keycloak kestra cap-hr cap-process cap-ai cap-ai-worker knowledge-dispatcher
   ```

Record the application revision and enabled capabilities outside the backup
set. Audit chains are not anchored outside PostgreSQL yet, so a snapshot alone
does not prove that its audit history was not rewritten. Kestra's internal
storage (`kestra-data`: task output files) is not in the backup; flows and
execution history are in `dxos_kestra`.

## Verified restore

Restore into an installation started from the same release and `.env`, with
the same Compose files: its PostgreSQL init scripts create the runtime roles
and passwords that the dumps refer to.

1. Start only PostgreSQL. On empty volumes this runs the init scripts:

   ```bash
   docker compose stop        # an installation that is running
   docker compose up -d postgres
   ```

   With `compose.rag.yaml`, also create the AI roles that own `cap_ai`:
   `docker compose -f compose.yaml -f compose.rag.yaml run --rm ai-migrate`.
   Without them the replay stops at `role "dxos_ai_owner" does not exist`
   and leaves the database unchanged.

2. Run the restore script with the same variables as the backup:

   ```bash
   DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
   KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
   OBJECTS_DIR=/var/lib/opendx-os/objects \
   KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
   ./scripts/restore.sh /var/backups/opendx-os/snapshot-01
   ```

   `restore.sh` returns `0` only when all of these pass:

   - the digests of the dumps, `objects/` and `keycloak/` match;
   - each dump replays in one transaction (a failed replay leaves the database
     as it was);
   - every `core.files` record has matching object bytes and SHA-256 digest;
   - each runtime role can read what its service needs first (for example
     `SET ROLE dxos_authz; SELECT ... FROM core.users`). A refusal stops the
     restore with the role and the statement.

3. Copy the objects back into the bucket (start `seaweedfs` for the S3 client),
   and the Keycloak store back into its volume:

   ```bash
   docker compose up -d seaweedfs
   docker compose up --no-start keycloak
   docker compose cp /var/lib/opendx-os/keycloak/. keycloak:/opt/keycloak/data/h2
   docker compose run --rm --no-deps --user root --entrypoint chown keycloak -R keycloak /opt/keycloak/data/h2
   ```

   Keycloak imports `realm-export.json` only when the realm is missing, so the
   restored realm and accounts are kept.

4. Start the stack with the same Compose files, and follow the operator until it
   reports the applications ready:

   ```bash
   docker compose up -d
   docker compose logs -f operator
   ```

   With `compose.rag.yaml`, `ai-migrate` runs again on start; on the restored
   schema it changes nothing and re-applies the AI grants.

5. Check sign-in, a GraphQL read, a command and a file download, then record the
   result with [Verification](../contribute/verification.md), including the
   revision, environment, and any checks that could not run.

## Model operation state

For optional semantic retrieval, model processing settings and durable
operation state, follow [model retrieval and answers](../guides/knowledge/models.md).
Keep model features disabled until predecessor and model gates pass. There is
no reservation or settlement to reconcile and no monetary account to release.
An operation row in `MAY_HAVE_SENT` or `UNCERTAIN` records that a call may
have reached the provider: never resend it, and never treat an expired period
as permission to retry. If the database applied the earlier model migration
checksums, restore is not a valid upgrade path; rebuild a named database as
described in [installation](installation.md#rebuilding-an-existing-model-installation).

## Global processing settings cutover

Alembic revision `0009` replaces `cap_ai.processing_policies` with the
`cap_ai.processing_settings` singleton. The upgrade removes legacy policy rows
and starts both hosted knowledge switches disabled; it does not convert a
legacy allow into a global allow. To cut over:

1. Back up the database and `cap_ai.model_audit`; this change is destructive
   to old policy rows and is not reversible with an automatic Alembic downgrade.
2. Review legacy denies. If hosted prompts must stay blocked, disable or unbind
   every hosted model slot before the cutover, because QUERY prompts need no
   separate approval once a hosted model is bound.
3. Stop the old AI API, worker and dispatcher together; there is no rolling
   compatibility or policy shim.
4. Apply the migration with the current deployment mechanism (`ai-migrate`
   runs `alembic upgrade head`).
5. Deploy a compatible API, worker, dispatcher and Workspace UI together and
   verify both switches read disabled.
6. Deliberately enable only the required hosted knowledge classes after review.

Rollback after the table removal requires a tested backup and restore
procedure and a matching older code deployment, not an automatic schema
downgrade. No production migration is authorized by planning documentation
alone.
