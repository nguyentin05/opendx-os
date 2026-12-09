---
title: Backup and restore
description: Back up and restore database metadata, object storage, and audit state together.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
---

# Backup and restore

Goal: take a consistent backup of an installation and restore it with verified
results.

An installation keeps its state in four stores. Back them up and restore them
together:

| Store | Compose location | Backup file |
| --- | --- | --- |
| Platform database (`POSTGRES_DB`) | `pg-data` volume | `database.sql` |
| Kestra database (`dxos_kestra`) | `pg-data` volume | `kestra.sql` |
| Attachment bucket (`S3_BUCKET`) | `seaweedfs-data` volume | `objects/` |
| Keycloak accounts and realm settings | `compose.prod.yaml`: `dxos_keycloak` database in `pg-data`; `compose.yaml`: `keycloak-data` volume (file store) | `keycloak.sql` or `keycloak/` |

`core.files` stores immutable SHA-256 digests and object keys, so a restore that
changes the database or the bucket alone breaks file verification. `core.users`
refers to Keycloak account IDs, so a restore without the Keycloak store leaves
users who can't sign in.

`scripts/backup.sh` and `scripts/restore.sh` work on directories and database
URLs that you pass in these variables:

- `DATABASE_URL` (required): the platform database, as the administrator
  (`POSTGRES_USER`).
- `OBJECTS_DIR` (required): a directory that holds each object of the attachment
  bucket at its `object_key` path (`<app_id>/<file id>`). SeaweedFS's own data
  directory stores volumes, not files by key, so copy the bucket into such a
  directory with an S3 client before the backup, and back into the bucket after
  the restore. See [Copy the attachment bucket](#copy-the-attachment-bucket).
- `KESTRA_DATABASE_URL`: the `dxos_kestra` database on the same server, as the
  administrator. Without it, `backup.sh` warns and leaves Kestra out.
- `KEYCLOAK_DATABASE_URL`: the `dxos_keycloak` database on the same server, as
  the administrator. Production Compose (`compose.prod.yaml`) keeps Keycloak
  there; use this variable for it.
- `KEYCLOAK_DATA_DIR`: a copy of Keycloak's file store, for development Compose
  (`compose.yaml`), where Keycloak uses an embedded H2 database. See
  [Copy the Keycloak store](#copy-the-keycloak-store).

Without either Keycloak variable, `backup.sh` warns and leaves Keycloak out.

`restore.sh` refuses a backup that holds `kestra.sql`, `keycloak.sql` or
`keycloak/` when the matching variable is unset, and empties `OBJECTS_DIR` and `KEYCLOAK_DATA_DIR`
before copying the backup in.

The backup holds personal data, account email addresses, and password hashes.
`backup.sh` creates the backup directory with mode `0700` and its files with
mode `0600`. Keep it on storage that only the operators can read. The staging
directories (`OBJECTS_DIR`, `KEYCLOAK_DATA_DIR`) hold the same data. Only root
can write to `/var/lib` and `/var/backups`, so create the directories that the
examples on this page use once, with mode `0700`, for your user:

```bash
sudo install -d -m 0700 -o "$USER" /var/lib/opendx-os/objects /var/lib/opendx-os/keycloak /var/backups/opendx-os
```

## Compose project and files

Run every command on this page with the Compose project and file that the stack
was started with: project `opendx-os` from `deploy/compose/compose.yaml`, with
`deploy/compose/.env` beside it. Plain
`docker compose -f deploy/compose/compose.yaml` reaches it. The Python AI runtime
is part of the same project, so a backup covers it and the rest of the platform
together.

## Client version

The scripts need the PostgreSQL 17 client (`psql`, `pg_dump`): the server is
PostgreSQL 17, and `pg_dump` refuses a newer server. Ubuntu 24.04 ships version
16; install `postgresql-client-17` from the
[PostgreSQL apt repository](https://www.postgresql.org/download/linux/ubuntu/).
Both scripts check the client version and stop with a message when it's too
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
`docker compose -f deploy/compose/compose.yaml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'`.

## Copy the bucket and the Keycloak store

The project ships no command for these two copies, and none has been tested.
The facts that a command needs are below.

### Copy the attachment bucket

Copy every object of the bucket to `OBJECTS_DIR`, at its key as a relative
path, and copy them back after a restore. Use an S3 client that runs on the
Compose network, because the stack doesn't publish the SeaweedFS S3 port:

| Setting | Value |
| --- | --- |
| Network | The project's default network, `opendx-os_default` |
| Endpoint | `http://seaweedfs:8333` (`S3_ENDPOINT`) |
| Bucket | `S3_BUCKET` in `deploy/compose/.env`, default `dxos-attachments` |
| Region | `S3_REGION`, default `us-east-1` |
| Credentials | `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` in `deploy/compose/.env` |

`seaweedfs` must be running for the copy, and nothing may write to the bucket
during it, which the [quiesced backup](#quiesced-backup) ensures.

### Copy the Keycloak store

This section applies to development Compose only. Production Compose keeps
Keycloak in the `dxos_keycloak` database, which `KEYCLOAK_DATABASE_URL` covers
with no copy step.

Development Compose Keycloak keeps its accounts in an embedded H2 database in the
`keycloak-data` volume, mounted at `/opt/keycloak/data` in the `keycloak`
container. Keycloak's default puts the database files in `h2/` there; this
repository doesn't set that path, so check it on your installation. Copy the
files only while Keycloak is stopped:

- For a backup, copy them into `KEYCLOAK_DATA_DIR`.
- For a restore, remove the database files from the volume first, so that no
  file from the replaced store stays. Then copy the contents of
  `KEYCLOAK_DATA_DIR` in, and give the files to the container's `keycloak`
  user.

## Quiesced backup

1. Stop the services that write, so the stores agree with each other. Keycloak
    must be stopped for a consistent copy of its file store.

    ```bash
    docker compose -f deploy/compose/compose.yaml stop cap-process cap-hr cap-ai cap-ai-worker kestra keycloak
    ```

2. Copy the bucket into `OBJECTS_DIR`
    ([Copy the attachment bucket](#copy-the-attachment-bucket)) and the
    Keycloak store into `KEYCLOAK_DATA_DIR`
    ([Copy the Keycloak store](#copy-the-keycloak-store)). Then run the backup
    script:

    ```bash
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
    OBJECTS_DIR=/var/lib/opendx-os/objects \
    KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
    ./scripts/backup.sh /var/backups/opendx-os/snapshot-01
    ```

    With production Compose, replace `KEYCLOAK_DATA_DIR` with
    `KEYCLOAK_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_keycloak?sslmode=disable'`
    and skip the Keycloak store copy.

    Expected result: the last line is `[backup] Coordinated database and object
    store backup saved to /var/backups/opendx-os/snapshot-01`, with no
    `WARNING` line before it.

    The database dumps keep object owners and grants, so the runtime roles
    (`dxos_hasura`, `dxos_authz`, `dxos_process`, `dxos_hr`, the AI roles, and
    `dxos_kestra`) keep their access after a restore. The roles themselves, and
    their passwords, come from the target installation.

3. Resume the services.

    ```bash
    docker compose -f deploy/compose/compose.yaml start keycloak kestra cap-hr cap-process cap-ai cap-ai-worker
    ```

The services that write stay stopped from step 1 to step 3, so schedule the
backup in a maintenance window.

Record the application revision and enabled capabilities outside the backup
set. Audit chains aren't anchored outside PostgreSQL yet, so a snapshot alone
doesn't prove that its audit history wasn't rewritten. Kestra's internal
storage (`kestra-data`: task output files) isn't in the backup; flows and
execution history are in `dxos_kestra`.

## Schedule and data loss

A backup is a snapshot of one point in time. Restoring it loses every change
made after it was taken: records, uploads, workflow runs, and account changes.
There is no WAL archiving or point-in-time recovery. Choose the interval from
the data loss that the installation can accept, for example a daily backup in
a maintenance window. Keep several generations on storage outside the host,
and rehearse a [verified restore](#verified-restore) regularly, for example
every month, into a separate installation.

## Verified restore

Restore into an installation started from the same release and
`deploy/compose/.env`, with the same Compose project: its PostgreSQL init
scripts create the runtime roles and passwords that the dumps refer to. For a newer release, see
[Upgrade the platform](install-compose.md#upgrade-the-platform).

The dumps drop and re-create each object that they hold, but leave objects
created after the backup in place. For a clean result, restore into empty
volumes. On the same host, `docker compose -f deploy/compose/compose.yaml down -v`
empties them by deleting every volume of the project, so run it only with a
verified backup at hand.

1. Start only PostgreSQL. On empty volumes this runs the init scripts:

    ```bash
    docker compose -f deploy/compose/compose.yaml stop        # an installation that is running
    docker compose -f deploy/compose/compose.yaml up -d postgres
    ```

    Also create the AI roles that own `cap_ai`:
    `docker compose -f deploy/compose/compose.yaml run --rm ai-migrate`.
    Without them, the replay stops at `role "dxos_ai_owner" does not exist`
    and leaves the database unchanged.

2. Run the restore script with the same variables as the backup:

    ```bash
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    KESTRA_DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/dxos_kestra?sslmode=disable' \
    OBJECTS_DIR=/var/lib/opendx-os/objects \
    KEYCLOAK_DATA_DIR=/var/lib/opendx-os/keycloak \
    ./scripts/restore.sh /var/backups/opendx-os/snapshot-01
    ```

    With production Compose, pass `KEYCLOAK_DATABASE_URL` instead of
    `KEYCLOAK_DATA_DIR`, with Keycloak stopped. The `dxos_keycloak` login and
    database must exist first: `keycloak-db` creates them on a fresh
    installation.

    Expected result: `[restore] Coordinated database and object store restore
    verified.` `restore.sh` returns `0` only when all of these pass:

    - the digests of the dumps, `objects/`, and `keycloak/` match;
    - a restored `keycloak.sql` holds Keycloak's `realm` and `user_entity`
      tables;
    - each dump replays in one transaction (a failed replay leaves the database
      as it was);
    - every `core.files` record has matching object bytes and SHA-256 digest;
    - each runtime role can read what its service needs first (for example
      `SET ROLE dxos_authz; SELECT ... FROM core.users`). A refusal stops the
      restore with the role and the statement.

3. Start `seaweedfs` with
    `docker compose -f deploy/compose/compose.yaml up -d seaweedfs`, and copy the objects
    from `OBJECTS_DIR` back into the bucket
    ([Copy the attachment bucket](#copy-the-attachment-bucket)). Then, with
    Keycloak stopped, replace its store with `KEYCLOAK_DATA_DIR`
    ([Copy the Keycloak store](#copy-the-keycloak-store)).

    Keycloak imports `realm-export.json` only when the realm is missing, so the
    restored realm and accounts are kept.

4. Start the stack, and follow the Operator until every application is
    `Ready`:

    ```bash
    docker compose -f deploy/compose/compose.yaml up -d
    docker compose -f deploy/compose/compose.yaml logs -f operator
    ```

    The `core.apps` query in
    [Install with Compose](install-compose.md#out-of-tree-archive-installation)
    (step 8) shows each application's state.

    With AI, `ai-migrate` runs again on start. On the restored
    schema, it changes nothing and re-applies the AI grants.

5. Run `scripts/test-compose.sh` (expected last line: `[test-compose] PASS`).
   Then check sign-in, a GraphQL read, a command, and a file download, and
   record the result with [Verification](../../contribute/verification.md),
   including the revision, environment, and any checks that couldn't run.

## Model operation state

[Model retrieval and answers](../administer/ai-models.md) covers optional
semantic retrieval, model processing settings, and durable operation state.
There is no reservation or settlement to reconcile and no monetary account to
release.
An operation row in `MAY_HAVE_SENT` or `UNCERTAIN` records that a call may
have reached the provider. Never resend it, and never treat an expired period
as permission to retry. If the database applied the earlier model migration
checksums, restore isn't a valid upgrade path; rebuild a named database as
described in [installation](install-compose.md#rebuilding-an-existing-model-installation).

## Global processing settings cutover

Alembic revision `0009` replaces `cap_ai.processing_policies` with the
`cap_ai.processing_settings` singleton. The upgrade removes legacy policy rows
and starts both hosted knowledge switches disabled; it doesn't convert a
legacy allow into a global allow. To cut over, follow these steps:

1. Back up the database and `cap_ai.model_audit`. This change is destructive
   to old policy rows and isn't reversible with an automatic Alembic downgrade.
2. Review legacy denies. If hosted prompts must stay blocked, disable or unbind
   every hosted model slot before the cutover, because QUERY prompts need no
   separate approval once a hosted model is bound.
3. Stop the old AI API and worker together. There is no rolling
   compatibility or policy shim.
4. Apply the migration with the current deployment mechanism (`ai-migrate`
   runs `alembic upgrade head`).
5. Deploy a compatible API, worker, and Workspace UI together, and
   verify that both switches read disabled.
6. Deliberately enable only the required hosted knowledge classes after review.

Rollback after the table removal requires a tested backup and restore
procedure and a matching older code deployment, not an automatic schema
downgrade. No production migration is authorized by planning documentation
alone.
