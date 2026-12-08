---
title: Troubleshooting
description: Diagnose the failures that most often stop an installation or a request.
diataxis: how-to
status: active
last_reviewed: 2026-12-03
---

# Troubleshooting

Goal: find the cause of a failure from evidence, and fix it.

Start with the evidence, not with a configuration change:

```bash
docker compose -f deploy/compose/compose.yaml ps
docker compose -f deploy/compose/compose.yaml logs --tail=100 <service>
scripts/test-compose.sh
```

The Python AI runtime is part of the same project, so these commands cover it
too.

On Kubernetes, use `kubectl -n dxos get pods`, `kubectl get dxapplications`, and
`kubectl -n dxos logs <pod>`. Record the exact command, revision, and error
before you change anything; a fix without evidence is a guess.

## First installation

| Symptom | Likely cause | Action |
| --- | --- | --- |
| A port is already in use | Another service on the host | Override the matching `*_PORT` in `deploy/compose/.env`, or stop the other service |
| A service restarts or stays unhealthy | Missing dependency, bad credential, or a first-start race | Read its logs; `scripts/test-compose.sh` reports which entry point failed |
| Database login fails after changing a password | Passwords are applied only on the first data volume | Change the role's password to match ([Change a database password](install-compose.md#change-a-database-password)). `docker compose -f deploy/compose/compose.yaml down -v` also works, but it deletes all data |
| The UI loads but sign-in fails | Keycloak not ready, wrong issuer, or clock skew | Check `KEYCLOAK_HOSTNAME`, the realm `dxos`, and that the browser can reach the issuer |
| Keycloak shows `Invalid parameter: redirect_uri` | The Workspace UI address changed after the `keycloak-data` volume was created; `DXOS_APP_URL` applies only to a new volume | Add `<DXOS_APP_URL>/*` to **Valid redirect URIs** of the client `dxos-portal` in the admin console |
| Sign-in fails on a host name over `http://` | Browsers sign in only on HTTPS or `localhost` | Serve the host names through a TLS reverse proxy ([Install with Compose](install-compose.md#out-of-tree-archive-installation), step 6) |
| One user can't sign in after wrong passwords | The realm locks an account for a while after five wrong passwords | Wait for the lock to end (at most 15 minutes), or clear it on the user's page under **Users** in the admin console |
| One user is refused although the password is right | The account is disabled in Keycloak or in the federated directory | Enable it there. dxos-identity refuses a disabled account within `ACCOUNT_SYNC_INTERVAL` (default `5m`), and Hasura's `ACTIVE` check stops its data access at once |
| The first operator gets no `role_operator` | The account's email isn't `BOOTSTRAP_OPERATOR_EMAIL`, isn't verified, or someone already holds the role | Mark the email verified in Keycloak and sign in again. `docker compose -f deploy/compose/compose.yaml logs identity` shows `is now the platform operator` on success |
| An AI service exits at start | `AI_*_DATABASE_PASSWORD` or `AI_MODEL_MASTER_KEY` is empty in `deploy/compose/.env` | Run `scripts/init-env.sh --force` on a fresh install, or set the missing value; the AI container log names it |
| Nothing works after `down -v` | The volume was deleted; the database is empty | Start again and wait for the Operator to install `apps/` |

## An application is missing or not Ready

1. Follow the Operator: `docker compose -f deploy/compose/compose.yaml logs -f operator`. It reconciles every
   30 seconds.
2. Validate and plan the package before you install it:

    ```bash
    go -C operator run ./cmd/dxos-operator validate ../apps/<app>/manifest.yaml
    go -C operator run ./cmd/dxos-operator plan ../apps/<app>/manifest.yaml
    ```

3. Check `last_error` on the application row. Common refusals include the
   following:
    - a capability that the installation hasn't enabled;
    - a destructive or incompatible schema change;
    - a role or table that the manifest doesn't declare correctly.
4. Fix the package, and let the next pass retry. A failed first install is
   `Failed`; a failed upgrade keeps the previous version serving.

## The UI doesn't show an application

- You hold no role in it. Ask an operator to grant one
  ([Users and roles](../administer/users-and-roles.md)).
- The grant is new. Use **Làm mới quyền** (Refresh permissions). The portal
  sees the change on the next request; commands follow within 5 seconds by
  default (`ROLE_CACHE_TTL`), and an open live list within 60 seconds.
- You're acting as a role that can't read the table. Switch the acting role.

## Request errors

| Response | Meaning | What to do |
| --- | --- | --- |
| `400` | Malformed body, missing required payload, or a batch GraphQL body | Fix the request; a rejection needs a reason |
| `401` | Missing or expired token | Sign in again |
| `403` | The role or record filter refuses the command | Check the acting role; nobody approves their own request |
| `404` | The record is unknown **or not visible to you** | Check the scope; another department's record is deliberately hidden |
| `409` | Stale version or state, or a reused idempotency key with a different payload | Reload the record and retry with the current version |
| `422` | A required attachment is missing or not scanned clean, or text holds a NUL character (`INVALID_CHARACTER`, with the refused `field`) | Wait for the scan, upload a clean file, or remove the character |
| `429` | A gateway rate limit | Back off; limits are per client address and route |
| `502`/`503`/`504` | The gateway couldn't reach the service, or it timed out | Check the service and its logs; the gateway doesn't retry |

## The inbox or My Work is empty

- The inbox is derived from record state: a draft is private to its requester,
  and a record leaves the inbox when its state changes.
- Work items appear a few seconds after the command that triggers the workflow.
- A failed role query shows a partial list; retry after refreshing permissions.
- My Work hides items whose `board_column` is `DONE`.

## AI and knowledge

| Symptom | Meaning | Action |
| --- | --- | --- |
| `MODEL_UNAVAILABLE` | No model is bound, or the bound model is unavailable | Register and bind a model in **Quản trị AI** |
| `MODEL_PROCESSING_DENIED` | The hosted knowledge class is disabled | Enable `allow_hosted_personal` or `allow_hosted_application` deliberately |
| `MODEL_CALL_UNCERTAIN` | A call may have reached the provider | Don't resend; confirm and retry through the authorized path |
| Indexing stays pending | No embedding model, or a denied class | Bind an `EMBEDDING` model and check the switch |
| Search misses an indexed document | Its index for the active embedding revision is incomplete | Wait for the worker to finish indexing, or retry from the library |
| Assistant says it lacks current evidence | The available evidence does not support an answer | Check that the document is ready and that you can read it |
| Assistant returns `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN` | A model call, such as the query embedding, may have been sent and its outcome is unknown | Raise `AI_MODEL_TIMEOUT_SECONDS` if the model is slow ([slow providers](../administer/ai-models.md#slow-providers)) |
| Assistant returns `UNAVAILABLE` with `MODEL_INPUT_TOO_LARGE` | The question and its required context don't fit the working context limit | Raise the limit in **Quản trị AI** ([working context](../administer/ai-models.md#assistant-working-context)) |
| The synthetic probe ends `UNCERTAIN` | The provider exceeded the timeout | Raise the timeout within its range and recreate `cap-ai` and `cap-ai-worker` |
| Old AI installation fails to start | The Alembic ledger rejects the legacy Go schema | Follow the named rebuild in [Install with Compose](install-compose.md#rebuilding-an-existing-model-installation) |

## Kubernetes

| Symptom | Likely cause | Action |
| --- | --- | --- |
| A pod keeps an old image | The base uses moving `:main` tags and the node cached one | Pin the image by digest in the overlay |
| A changed secret has no effect | Pods read secrets at start | Run `apply.sh` and restart the workload |
| cap-hr, cap-process, or ClamAV have zero replicas | The KEDA component scales them to zero when idle | The first request takes a few seconds; this is expected |
| An application isn't installed after `kubectl apply` | The controller hasn't reconciled, or the spec is invalid | Run `kubectl get dxapplications` and read the status conditions |
| A core migration is missing | The release added one after the database was created | Apply it with `scripts/migrate-core.sh` |

## Backup and restore

| Symptom | Cause | Action |
| --- | --- | --- |
| Restore stops on `objects.sha256` | The backup's own `objects/` no longer matches the manifest written at backup time: the copy is damaged or was edited | Restore from an intact copy of the backup. `restore.sh` fills `OBJECTS_DIR` itself |
| Restore stops on a `core.files` record | Database metadata and object bytes are from different points in time | Restore both from the same backup |
| An old model installation can't be restored | Legacy AI checksums and the Alembic ledger are incompatible | Use the named rebuild; don't restore `cap_ai` wholesale |
| Audit history looks different after a restore | There is no external checkpoint anchor | Treat the database as the trust boundary and keep the backup chain |

## When to stop

Don't keep changing configuration without evidence. If the same failure
survives two evidence-based attempts, record the command, revision, logs, and
what you tried. Then hand it off with the
[Verification](../../contribute/verification.md) evidence rules. A `NOT_RUN`
check isn't a pass.
