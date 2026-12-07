---
title: Deploy on Kubernetes
description: Day-to-day operation of the Kubernetes deployment, from updates and secrets to demo data, checks, and backups.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
---

# Deploy on Kubernetes

Goal: keep a running Kubernetes deployment updated, checked, and backed up.

The Kubernetes deployment lives in
[`deploy/k8s`](https://github.com/nguyentin05/opendx-os/tree/main/deploy/k8s).
Its [README](https://github.com/nguyentin05/opendx-os/blob/main/deploy/README.md)
covers what a cluster needs, how to write an overlay, the secrets file, and the
first deployment in full. This page summarizes the first deployment, then
covers what comes after: updating, secrets, demo data, checks, and backups. The
commands assume namespace `dxos` and the secrets file `~/dxos-k8s.env` given to
`deploy/k8s/apply.sh`.

## First deployment

The cluster needs the following:

- `amd64` nodes: the controller image is built for `linux/amd64` only.
- About 5 GiB of memory requested and up to about 12 GiB used, for example two
  nodes of 2 vCPU and 8 GiB.
- A default StorageClass with `ReadWriteOnce` volumes, preferably with
  `reclaimPolicy: Retain`.
- An Ingress controller or a Gateway API implementation, a TLS certificate,
  and two host names: one for the Workspace UI and gateway, one for Keycloak.
- `kubectl` 1.27 or later.

Only the `eks` overlay has run on a cluster; `gke`, `aks`, and `onprem` are
reference examples. To deploy, follow these steps:

1. Copy the example overlay in `deploy/k8s/overlays` that is closest to your
   cluster, and set its six `dxos-public` values and
   `APISIX_TRUSTED_PROXY` ([gateway client address](#gateway-client-address)).
   The README lists the paths the entry point must route, and the ones it must
   refuse.
2. Write the secrets file outside the repository:
   `scripts/init-env.sh ~/dxos-k8s.env`. Keep it: PostgreSQL takes its
   passwords only when it first initializes its volume.
3. Apply the overlay and wait for the pods:

    ```bash
    deploy/k8s/apply.sh deploy/k8s/overlays/<your-overlay> ~/dxos-k8s.env
    kubectl -n dxos get pods -w
    ```

4. Point both host names at the entry point's address with your DNS provider:
   `kubectl -n dxos get ingress dxos` with an Ingress overlay, or
   `kubectl -n dxos get gateway dxos` with a Gateway API overlay.
5. Pin the images by digest (step 1 of [Update](#update)), then install the
   applications (step 4 of the same section).
6. Run the [checks](#check).

## What runs

Tier 1 (PostgreSQL, Keycloak, Hasura, APISIX, Kestra, SeaweedFS) and the
identity service
always runs. With the optional component `components/keda`, cap-hr,
cap-process, and ClamAV run only while they have work, and start when work
arrives. The first request after a quiet period then takes a few seconds, and
the first virus scan takes a minute or two. Without the component, every service
always runs.

Every workload runs one replica, with no failover. See
[availability and scaling](production-checklist.md#availability-and-scaling).

## Gateway client address

The gateway's rate limits ([Gateway limits and
timeouts](install-compose.md#gateway-limits-and-timeouts)) count per client
address. APISIX reads `X-Forwarded-For` only from a connection whose address is
in `APISIX_TRUSTED_PROXY` in `dxos-public`, and then counts its last address,
the one the load balancer appended. The base default, `127.0.0.1/32`, trusts no
proxy on the network, so every request through a load balancer counts against
the load balancer's own address. Set the range that your load balancer or
Ingress controller connects from:

- The `eks` overlay sets `192.168.0.0/16`, eksctl's default VPC range, from
  which the ALB connects. Use your VPC's range if it differs.
- The `gke`, `aks`, and `onprem` overlays keep the default: set the subnet of
  your load balancer or the pods of your Ingress controller.

Trust only addresses that clients can't connect from directly, and a proxy
that appends the connecting address to `X-Forwarded-For`.

## Update

1. Pin the new images by digest in your overlay (`images:` with `digest:`). The
   base uses the `:main` tags, which move, and a node keeps a cached `:main`
   image across pod restarts. The third-party images (PostgreSQL, Hasura,
   Keycloak, APISIX, Kestra, SeaweedFS, ClamAV) are already pinned in the
   base as `name:tag@sha256:<digest>`, with the same pins as `compose.yaml`.
   To move one, change both files together.
   `scripts/k8s/check-compose-parity.py` fails when an image has no digest or
   the two files pin it differently.
2. Run `deploy/k8s/apply.sh <overlay> ~/dxos-k8s.env`. It recreates the three
   Secrets (and `dxos-keda` when `KEDA_DATABASE_PASSWORD` is set), runs the
   setup Jobs again (`keycloak-master`, `keda-setup`), then applies the
   overlay server-side.
3. If the release adds a core migration, apply it to the running database:

    ```bash
    kubectl -n dxos port-forward svc/postgres 15432:5432 &
    export MIGRATE_URL="postgres://dxos_admin:<POSTGRES_PASSWORD>@localhost:15432/dxos_db?sslmode=disable"
    scripts/migrate-core.sh --database-url-env MIGRATE_URL --through <version>
    ```

    A new installation runs every migration when PostgreSQL first initializes.

4. Install or upgrade an application:

    ```bash
    (cd operator && go run ./cmd/dxos-operator export-crd ../apps/<app>) | kubectl apply -f -
    kubectl get dxapplications -w
    ```

Each apply leaves the previous generation of the generated ConfigMap
`dxos-public-<hash>` behind. Delete the ones that no pod uses anymore.

## Python AI cutover

The base overlay doesn't deploy Python AI. If your installation adds AI,
prepare an overlay for the API and Celery worker that uses the same locked
image, plus a one-shot Alembic migration Job. Follow the authority and deployment
boundaries in [ADR 0011](../../adr/0011-python-intelligence-runtime.md).

1. Schedule downtime for the legacy AI API and workers, stop new AI work, and
   back up PostgreSQL and private object storage. Verify the restore before you
   start the cutover.
2. Confirm the target PostgreSQL 17 server provides pgvector and PGMQ. The
   stock PostgreSQL image in the base overlay needs an extension-capable
   replacement or an equivalent managed database. Enable `vector` and
   `pgmq` in the application database. Provision the AI database roles and
   the `dxos_ai_ingest` queue with its restricted broker grants before you
   start the new runtime.
3. Apply pending Core migrations separately. Alembic refuses a legacy
   `cap_ai` schema without `cap_ai.alembic_version` or legacy `cap-ai`
   entries in `core.schema_migrations`. Use a fresh AI baseline, or have
   the database owner approve an AI-only rebuild that addresses those legacy
   markers. Preserve Core data and Core migration history, application data,
   file metadata, and original private objects. Treat legacy AI data as
   outside the in-place migration path, including queued jobs, indexes, model
   settings, and conversation history. Re-register app packages and private
   originals under current authority and re-ingest where needed.
4. Run `alembic upgrade head` once with `AI_MIGRATION_DATABASE_URL` set to
   the migration login. The Job manages only `cap_ai` and must succeed before
   the API and worker start. Verify readiness and ingestion against the new
   baseline before reopening AI traffic.

## Secrets

Every secret comes from `~/dxos-k8s.env`, which is kept outside Git. That file
is the only copy, so back it up. For the secrets and the settings that each one
feeds, see [configuration](../../reference/configuration.md#kubernetes). A Pod
reads a secret when it starts. After you change one, run `apply.sh` and restart
what reads it:

```bash
kubectl -n dxos rollout restart deployment
```

Three Keycloak-related secrets matter here. `KEYCLOAK_IDENTITY_SECRET` is the
secret of the client `dxos-identity-admin` (create, edit, disable and reset
accounts, and read the realm's people and role assignments);
`KEYCLOAK_OPERATOR_SECRET` is the secret of the client `dxos-operator-keycloak`,
which keeps the role definitions as client roles of `dxos-runtime`. The realm
import declares both clients and resolves their secrets from these variables in
the Keycloak Pod's environment, on a fresh install. The Job `keycloak-master`
only tunes the `master` realm, which is never imported.
Hasura has no secret of its own for tokens: it verifies them with
`HASURA_GRAPHQL_JWT_SECRET` (Keycloak's JWKS URL, issuer, audience
`dxos-runtime`, and the `claims_map`), which its Deployment sets from
`dxos-public` and fixed values, not from `dxos-secrets`.
`KEDA_DATABASE_PASSWORD` is set on the login `dxos_keda` by `keda-setup` in the
same way, and `KEYCLOAK_DATABASE_PASSWORD` on the login `dxos_keycloak` by the
init container of the Keycloak Pod, at its next start.

## Accounts

Platform operators create, edit, disable and reset accounts in the Workspace
([Manage people](manage-people.md)), with the client secret
`KEYCLOAK_IDENTITY_SECRET`. People can also be created in Keycloak, or in the
directory that Keycloak federates. The admin console isn't public; reach
it with `kubectl -n dxos port-forward svc/keycloak 8085:8085` and
`http://localhost:8085/admin`. dxos-identity reads the realm every five minutes and
when an operator lists accounts, so a new person can get roles and a department
before their first sign-in, and an account disabled or deleted in Keycloak is
refused within that time (its data access stops at once, because Hasura checks
`core.users` on every permission). Grant roles in the Workspace UI
(**Người dùng & quyền**), and manage departments under **Tổ chức**.

## Demo data

```bash
scripts/k8s/seed-demo.sh ~/dxos-k8s.env seed   # accounts, departments, roles
scripts/k8s/seed-demo.sh ~/dxos-k8s.env flow   # one request through the approval chain
```

The script reaches Keycloak and the gateway through port-forwards, and
PostgreSQL through `kubectl exec`. It takes the other commands of
`scripts/seed-demo.py` too. Use it only on a deployment that holds no real
data.

## Check

Run these checks after each deployment:

- Rollout:
  `kubectl -n dxos get pods` and `kubectl get dxapplications` show every
  workload and application ready (with `components/keda`, cap-hr, cap-process,
  and ClamAV may show zero replicas).
- Sign-in and gateway, from outside the cluster:

    ```bash
    OIDC_ISSUER_URL=https://<auth host>/realms/dxos APISIX_URL=https://<app host> scripts/test-identity.sh
    ```

- Public surface: `http://` redirects to `https://`; the auth host answers 404 on
  `/admin`, `/realms/master`, and `/`; the app host sends
  `Strict-Transport-Security`; only ports 80 and 443 answer.

## Back up

Take these backups before a demo, a release, or an upgrade. Keep them outside
the cluster, readable only by the operators (they hold personal data and
password hashes, hence the `umask`):

```bash
umask 077
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_db -Fc' > dxos_db.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_kestra -Fc' > dxos_kestra.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -d dxos_keycloak -Fc' > dxos_keycloak.dump
kubectl -n dxos exec postgres-0 -c postgres -- sh -c 'pg_dumpall -U "$POSTGRES_USER" --roles-only --no-role-passwords' > roles.sql
```

Check a dump by restoring it into a throwaway PostgreSQL 17 (`pg_restore`). The
dumps keep object owners and grants: create the roles from `roles.sql` first,
and restore without `--no-owner` or `--no-privileges`, or the services lose
their access to the restored objects. The role passwords aren't in the dump;
they come from the secrets file.

`dxos_keycloak` holds Keycloak's accounts, sessions, and realm settings,
including password hashes and client secrets, so protect that dump like a
secret.

The dumps don't include attachments. Copy the attachment bucket at the same
time, while nothing writes to it, or snapshot the SeaweedFS PersistentVolume
with your provider. The bucket is `dxos-attachments` on the Service
`seaweedfs`, port `8333`, which `kubectl -n dxos port-forward svc/seaweedfs 8333:8333`
makes reachable for an S3 client. The keys are `S3_ACCESS_KEY_ID` and
`S3_SECRET_ACCESS_KEY` in the secrets file. The project ships no command for
this copy. [Backup and restore](backup-restore.md) describes the full
procedure, including object storage, for Compose.

## Restore

No scripted or tested restore exists for Kubernetes yet. A restore follows the
same order as on Compose:

1. Stop the workloads that write (scale them to zero).
2. Create the roles from `roles.sql`, then restore `dxos_db`, `dxos_kestra`,
   and `dxos_keycloak` with `pg_restore`, without `--no-owner` or
   `--no-privileges`.
3. Copy the objects back into the bucket, or restore the volume snapshot.
4. Scale the workloads back up, and run the [checks](#check).

Rehearse it on a throwaway cluster before you rely on it.

## Remove

Volumes use a `Retain` StorageClass in the example overlays. Deleting the
namespace or the cluster keeps the disks, and they stay billed until you delete
them with your provider. Remove the load balancer's DNS records and
certificates too, and rotate every secret of the file.
