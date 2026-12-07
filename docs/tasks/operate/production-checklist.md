---
title: Production checklist
description: What to confirm before exposing an installation to real users and data.
diataxis: how-to
status: active
last_reviewed: 2026-12-01
---

# Production checklist

Goal: confirm that an installation is ready before it serves real people or
real data.

This list summarizes requirements that the linked pages state in full. It
doesn't replace the [acceptance scenarios](../../reference/security/acceptance.md).

## Network and identity

- [ ] The stack isn't bound to a public interface directly. Compose binds
      published ports to `127.0.0.1` by default; expose it through a TLS reverse
      proxy, and keep only ports 80 and 443 reachable
      ([Kubernetes checks](deploy-kubernetes.md#check)).
- [ ] On Compose, `BIND_ADDRESS` stays `127.0.0.1`. Only the TLS reverse proxy
      reaches the Workspace UI (`WORKSPACE_UI_PORT`) and Keycloak
      (`KEYCLOAK_PORT`). PostgreSQL (`5432`), Hasura (`8080`), Kestra
      (`8082`), cap-process (`8091`), and the gateway (`9080`) are never
      reachable from the network.
- [ ] On Compose, the production install runs the overlay
      `deploy/compose/compose.prod.yaml`, so Keycloak runs `start` on its own
      PostgreSQL database instead of `start-dev` on the embedded H2 file store
      ([Production install](install-compose.md#production-install)). A
      development stack keeps `start-dev`; don't expose one to real users.
- [ ] `http://` redirects to `https://`, and the app host sends
      `Strict-Transport-Security`.
- [ ] The Keycloak admin console isn't public. On Kubernetes, reach it by
      port-forward; the gateway answers `404` for `/admin`, `/realms/master`,
      and any realm other than `dxos`.
- [ ] Keycloak lockout is enabled, and the `dxos` realm uses the intended
      identity provider and SMTP settings.
- [ ] `BOOTSTRAP_OPERATOR_EMAIL` names a real operator, and that account's
      password isn't a demo password.
- [ ] Accounts are created through the Workspace
      ([Manage people](manage-people.md)), in Keycloak, or in the federated
      directory.

## Secrets and configuration

- [ ] `deploy/compose/.env` (Compose) or `~/dxos-k8s.env` (Kubernetes) was generated from
      `scripts/init-env.sh` or an equivalent secret source, is outside Git, and
      is backed up. On Kubernetes, it's the only copy.
- [ ] On Compose, `deploy/compose/.env` exists. Without it, Compose falls back
      to the Keycloak administrator `admin`/`admin` and the
      `change-me-local-*` development secrets in `deploy/compose/compose.yaml`.
- [ ] Database passwords were set on the first data volume. Changing them later
      means changing each role's password too
      ([Change a database password](install-compose.md#change-a-database-password)).
- [ ] `ENABLED_CAPABILITIES` matches what the installation uses. It's applied
      only on first initialization.
- [ ] Runtime database logins are least privilege. In Compose, only the Operator
      uses `POSTGRES_USER`; no request-serving service or Hasura does.
- [ ] The AI model master key (`AI_MODEL_MASTER_KEY`) is stored outside the
      database and backed up separately. Rotating it follows the
      [provider-credential procedure](../administer/ai-models.md#credentials-and-model-operation-logs).
- [ ] No secret, token, password, or record content appears in logs or traces
      ([observability privacy](observability.md#privacy)).

## Data protection

- [ ] Database metadata and object bytes are backed up together; a database dump
      alone can't restore files.
- [ ] A restore was verified into a throwaway PostgreSQL 17 instance, and
      `restore.sh` returned `0` after checking every `core.files` record.
- [ ] The Keycloak dump is treated as sensitive.
- [ ] Backups are taken before a release, an upgrade, or a demo, and kept
      outside the host or cluster.
- [ ] The audit chain isn't anchored outside PostgreSQL, so a database
      superuser can rewrite history. Treat the database as a trust boundary.

## AI and knowledge

- [ ] Hosted processing is a deliberate decision: `allow_hosted_personal` and
      `allow_hosted_application` both default to `false`, and each enabled flag
      applies to every app and model revision.
- [ ] A hosted provider is registered and bound only after its destination and
      data class are reviewed. Local providers need no hosted switch.
- [ ] Model timeouts cover the slowest provider in use; a timeout is recorded as
      uncertain and is never retried, while a definitive provider rejection is
      retried at most twice within the call's time limit.
- [ ] The parser trust boundary is accepted. Docling runs in the worker without
      a sandbox in this increment, so a parser compromise can reach worker
      credentials.
- [ ] The embedding index for every searchable version is complete; a revision
      switch re-embeds saved text.

## Kubernetes

- [ ] The OpenDX-OS images are pinned by digest in the overlay; the base
      `:main` tags move. The third-party images are already pinned in the base.
- [ ] `APISIX_TRUSTED_PROXY` names the range the load balancer connects from,
      so the gateway rate limits count per client
      ([gateway client address](deploy-kubernetes.md#gateway-client-address)).
- [ ] `deploy/k8s/apply.sh` recreated the Secrets and setup Jobs, and the
      workloads that read a changed secret were restarted.
- [ ] Core migrations for the release were applied to the running database.
- [ ] `kubectl get dxapplications` shows every application `Ready`.
- [ ] Volumes use the intended reclaim policy; deleting a namespace doesn't
      silently delete data that you need.

## Verification before hand-off

- [ ] The revision passed the relevant checks in
      [Verification](../../contribute/verification.md); a `NOT_RUN` isn't a
      pass.
- [ ] The S01–S08 acceptance groups were run or explicitly recorded as not
      implemented. S02, S07, and S08 need the cap-data service (v1.1.0); S06 has
      no OCR path to check.
- [ ] `scripts/test-compose.sh` (Compose) or `scripts/test-identity.sh`
      (Kubernetes) passes from outside the installation.
- [ ] A real purchase request was created, submitted, and approved through the
      gateway, including an attachment scan.

## Availability and scaling

Plan operations around these limits:

- Every component runs as a single instance. On Kubernetes, every workload in
  `deploy/k8s/base` has `replicas: 1`, PostgreSQL included (one StatefulSet
  replica). On Compose, each service is one container on one host, and
  Keycloak runs `start-dev` on an embedded H2 file store.
- There is no failover and no replication: no PostgreSQL replica, no second
  Keycloak, and no second object store. Losing a node, a volume, or the host
  means restoring from the last backup
  ([Backup and restore](backup-restore.md),
  [Kubernetes backups](deploy-kubernetes.md#back-up)), and everything written
  after it is lost.
- The only automatic scaling is the optional KEDA component on Kubernetes. It
  scales cap-hr and ClamAV between zero and one replica, and cap-process
  between zero and three. Nothing else scales.
- No sizing has been published beyond the measurements in
  [performance](../../reference/performance.md).
- On Compose, every Workspace UI user counts against the UI container's
  address at the gateway, so all users share one allowance: 1,200 GraphQL
  requests per minute in total
  ([gateway limits](install-compose.md#gateway-limits-and-timeouts)).

## Known gaps

State these gaps rather than implying that they're done:

- The platform has no high availability
  ([availability and scaling](#availability-and-scaling)).
- No tested in-place platform upgrade exists for Compose
  ([Upgrade the platform](install-compose.md#upgrade-the-platform)).

- OT/BI and the cap-data service are planned for v1.1.0.
- Audit checkpoint anchoring outside PostgreSQL isn't implemented.
- Kanban, Calendar, and OT/BI views aren't implemented in the App Shell.
- OCR is English-only, and the parser isn't sandboxed.
- The platform ships no model serving; the bundled example isn't a supported
  component.
