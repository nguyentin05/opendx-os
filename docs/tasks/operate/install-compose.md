---
title: Install with Compose
description: Install from a release archive on one host, or on a development cluster.
diataxis: how-to
status: active
last_reviewed: 2026-12-02
---

# Install with Compose

Goal: install OpenDX-OS from a release archive on one host, or on a
development Kubernetes cluster.

For a first local run, the shorter [Installation](../../get-started/installation.md)
tutorial is enough. This page covers the release archive, a production Compose
deployment, gateway limits, and a development Kubernetes cluster.

A local stack is disposable: PostgreSQL provisions the restricted runtime roles
before Hasura and the capability services start, and Kestra waits until its own
database exists. Record evidence with [Verification](../../contribute/verification.md).
For every environment variable and its default, see
[configuration](../../reference/configuration.md).

The stack uses this Compose file, with `deploy/compose/.env` beside it:

| File | Runs |
| --- | --- |
| `deploy/compose/compose.yaml` | PostgreSQL (with pgvector and PGMQ), Hasura, `dxos-identity`, Keycloak, SeaweedFS, ClamAV, Kestra, the Operator, cap-process, cap-hr, APISIX, the Workspace UI, and the Python AI runtime (`ai-migrate`, `cap-ai`, `cap-ai-worker`). Start with [the AI setup](../administer/ai-models.md#compose-installation) to bind a model. |
| `deploy/compose/compose.prod.yaml` | Overlay for a production install: the same stack from released registry images, with Keycloak in production mode on PostgreSQL ([Production install](#production-install)) |
| `deploy/compose/compose.integration.yaml` | Fixtures for the integration test suite only |

## Before you begin

- Docker Engine and Docker Compose v2
- Go 1.24+ (with `GOTOOLCHAIN=auto` for Go 1.27.4 module builds)
- Node.js 22+ and npm (for building `workspace-ui`)
- Python 3.12+ with `PyYAML` (for contract verification and demo seeding)
- `postgresql-client` version 17 (`psql`, `pg_dump`) for database operations;
  [backup and restore](backup-restore.md#client-version) stop on an older client
- Network access from the host: the first start pulls images from public
  registries and builds the Operator, the capability services, and the
  Workspace UI from source, which downloads Go and npm modules

No host size has been published for Compose. For the measurements made so
far, see [performance](../../reference/performance.md). For what a single host
can and can't provide, see
[availability and scaling](production-checklist.md#availability-and-scaling).

## Out-of-tree archive installation

1. Get the source at the release tag, then build the release archive and
    verify its checksum:

    ```bash
    git clone https://github.com/nguyentin05/opendx-os.git
    cd opendx-os
    VERSION=1.0.0                # the release you install, without the "v"
    git checkout "v$VERSION"
    ./scripts/package_release.sh "$VERSION"
    (cd dist && sha256sum -c "dxos-open-core-$VERSION.tar.gz.sha256")
    ```

    Expected result: the script prints `[package-release] Created
    <path>/dist/dxos-open-core-<version>.tar.gz and <path>.sha256`, and
    `sha256sum` prints `dxos-open-core-<version>.tar.gz: OK`.

2. Extract the archive outside the Git repository and run the installer. The
    installer needs Go, because it builds `bin/dxos-operator` and
    `bin/cap-process` in the target directory. Only root can write to `/opt`,
    so create the target directory for your user first:

    ```bash
    sudo install -d -o "$USER" /opt/opendx-os
    tar -xzf "dist/dxos-open-core-$VERSION.tar.gz" -C /tmp
    "/tmp/dxos-open-core-$VERSION/scripts/install.sh" /opt/opendx-os
    ```

    Expected result: the installer ends with `==> OpenDX-OS (DX-OS Open-Core)
    installation completed successfully at: /opt/opendx-os`. It copies
    `platform`, `apps`, `contracts`, `operator`, `capabilities`,
    `workspace-ui`, `scripts`, `deploy/` (with `deploy/compose/`), the
    `Makefile`, and the license files. It doesn't copy `tests/`; it stays in
    the extracted archive.

    To test the archive, run `/tmp/dxos-open-core-<version>/scripts/test-installation.sh`
    from the extracted archive. It packs and installs the source tree again in a
    temporary directory, so it needs Go and the archive's `tests/`, which
    `install.sh` doesn't copy. In the installed directory, it stops with
    `NOT_RUN`.

3. Configure environment variables and start the services:

    ```bash
    cd /opt/opendx-os
    scripts/init-env.sh      # writes deploy/compose/.env with random secrets
    docker compose -f deploy/compose/compose.yaml up -d
    scripts/test-compose.sh
    ```

    `scripts/init-env.sh` refuses to overwrite an existing
    `deploy/compose/.env`. Its `--force` option replaces the file with new
    secrets, which no longer match a data volume that already exists. An
    installation that kept its `.env` at the repository root moves it to
    `deploy/compose/.env`; its volumes keep their data, and Compose reuses them
    because the project name is still `opendx-os`. In that file, change
    `OPERATOR_APPS_DIR` from `./apps` to `../../apps`, because paths are now
    relative to `deploy/compose/`.

    Expected result: `scripts/test-compose.sh` waits up to 300 seconds
    (`WAIT_SECONDS`) for every service, logs in as each runtime role from
    another container, and probes each HTTP entry point. Its last line is
    `[test-compose] PASS`, or `[test-compose] FAIL: <N> check(s) failed`. It
    expects every package in `apps/` to be Ready, except a package that
    declares a capability that `ENABLED_CAPABILITIES` leaves off, which the
    Operator refuses to install. The first start builds the images, and ClamAV
    downloads its signatures before it reports healthy, so the first run takes
    longer than later ones.

    At first start, PostgreSQL loads the capabilities listed in
    `ENABLED_CAPABILITIES` (default `cap-process,cap-hr,cap-work,cap-data,cap-ai`,
    which the sample apps need), sets the runtime role passwords
    (`HASURA_DATABASE_PASSWORD`, `AUTHZ_DATABASE_PASSWORD`,
    `PROCESS_DATABASE_PASSWORD`, `HR_DATABASE_PASSWORD`, and the `AI_*` ones for
    cap-ai), and creates Kestra's own `dxos_kestra` database
    (`KESTRA_DATABASE_PASSWORD`), all in
    `platform/postgres/init/08_runtime_passwords.sh`. This happens once per data
    volume: changing a value in `deploy/compose/.env` later doesn't change the
    role's password. To change one on a running installation, see
    [Change a database password](#change-a-database-password).
    `docker compose -f deploy/compose/compose.yaml down -v` also applies new
    values, but it deletes every volume, and with them all data, accounts, and
    files.

    `scripts/init-env.sh` also generates the SeaweedFS S3 key pair
    (`S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`). SeaweedFS builds its identity
    from it at start (`platform/seaweedfs/start.sh` fills the template
    `platform/seaweedfs/s3.json`), and cap-process signs with it. Without
    `deploy/compose/.env`, Compose falls back to the `change-me-local-*`
    development values in `deploy/compose/compose.yaml`, which suit only a
    local machine. To change the pair, update `deploy/compose/.env` and run
    `docker compose -f deploy/compose/compose.yaml up -d seaweedfs cap-process`;
    the stored objects are kept.

4. The AI runtime runs with this stack. `ai-migrate` creates the AI roles,
    extensions, capability row and broker queue, then `cap-ai` and
    `cap-ai-worker` start. `scripts/init-env.sh` fills their secrets
    (`AI_*_DATABASE_PASSWORD`, `AI_MODEL_MASTER_KEY`, `RAG_*_CLIENT_SECRET`)
    in `deploy/compose/.env`; the service-account subjects and client ids are
    fixed in the realm. The Personal Library application is installed and
    becomes Ready like the sample apps. To enable generated answers, configure
    an LLM in Workspace AI Management. See
    [AI installation and setup](../administer/ai-models.md).

    Models aren't part of this stack: the organization brings its own. For a
    local trial, `deploy/examples/model-serving/` (in the archive or a Git
    checkout; `install.sh` doesn't copy `deploy/`) is an example that runs Ollama
    for LLM, EMBEDDING, and VLM, and Infinity Python/v2 for RERANKER. See
    [Example: run models locally](../administer/ai-models.md#example-run-models-locally).

5. Set up sign-in and the first operator. Sign-in uses Keycloak (realm `dxos`,
    client `dxos-portal`, browser flow with PKCE).

    - Create accounts in the Keycloak admin console
      (`http://localhost:8085/admin`, `KEYCLOAK_ADMIN`/`KEYCLOAK_ADMIN_PASSWORD`),
      or in the directory that Keycloak federates. A platform operator also
      creates, edits, disables and resets accounts in the Workspace
      ([Manage people](manage-people.md)). The realm import declares the Keycloak
      client `dxos-identity-admin` (create, edit, disable, reset; and read the
      realm's people and role assignments for the mirror) with the secret
      `KEYCLOAK_IDENTITY_SECRET`.
    - People appear in `core.users` as soon as an operator lists accounts, or
      at the next account sync, so you can give roles and a department before their first
      sign-in. An account disabled or deleted in Keycloak is refused within
      minutes (the dxos-identity `ACCOUNT_SYNC_INTERVAL`, default `5m`, which
      `deploy/compose/compose.yaml` doesn't pass). The `dxos-identity-admin` client acts only
      on realm `dxos`.
    - Set `BOOTSTRAP_OPERATOR_EMAIL` in `deploy/compose/.env` to the email of the account that
      administers the installation, and mark that email verified in Keycloak.
      Its first sign-in makes it the platform operator (`role_operator`), once,
      while nobody holds that role. An unverified email is ignored. To check,
      run `docker compose -f deploy/compose/compose.yaml logs identity | grep "now the platform operator"`. It
      shows `<email> is now the platform operator (first sign-in of
      BOOTSTRAP_OPERATOR_EMAIL)`.
    - Users can't change their own email or name, and the realm locks an account
      for a while after five wrong passwords. Keycloak imports
      `realm-export.json` only into a new `keycloak-data` volume, so on an
      existing installation, apply these realm settings in the admin console.

    A database created before release 0.4.0 needs core migration 0008 for the
    account list and the disabled-account check:
    `scripts/migrate-core.sh --database-url-env <VAR> --through 0008`, with
    `<VAR>` naming a variable that holds the administrator's connection URL. A
    new installation already has it.

    Platform operators then grant and revoke roles through
    `/api/auth/users/{id}/roles/{role}`
    ([integrating the UI](../develop/integrate-the-ui.md#8-administration)), and
    users who hold `role_hr_admin` maintain departments and staff through
    `/api/cap/hr`. A revocation stops GraphQL data access at once; a grant
    reaches it at the user's next token refresh (at most 5 minutes, or at once
    with **Làm mới quyền**)
    ([ADR 0017](../../adr/0017-keycloak-holds-roles.md)).

6. If you serve the platform on other addresses, set the browser origins. The
    Workspace UI sends a `Content-Security-Policy` that lets the browser call
    only its own origin and the Keycloak origin in `DXOS_OIDC_ORIGIN` (default
    `http://localhost:<KEYCLOAK_PORT>`). It signs in with the realm in
    `OIDC_ISSUER_URL` (default `http://localhost:<KEYCLOAK_PORT>/realms/dxos`),
    which it reads from `/config.js` at start-up. For other ports on `localhost`,
    only the `*_PORT` values change
    ([other ports](../../get-started/installation.md#other-ports)).

    To serve the platform on host names, put a TLS reverse proxy in front of
    the host, with two host names:

    | Host name | Proxy forwards to |
    | --- | --- |
    | App host, for example `app.example.org` | Workspace UI on `WORKSPACE_UI_PORT` (default `5173`), which passes `/api/` and `/v1/graphql` on to the gateway |
    | Auth host, for example `id.example.org` | Keycloak on `KEYCLOAK_PORT` (default `8085`). Answer `404` for `/admin`, `/realms/master`, and `/`, as the Kubernetes entry point does |

    Published ports listen on `BIND_ADDRESS` (default `127.0.0.1`), so a proxy
    on the same host reaches them and the network doesn't. Keep that default.
    Then set these values in `deploy/compose/.env` (or as container environment variables
    when you run the images elsewhere), for example:

    ```bash
    KEYCLOAK_HOSTNAME=https://id.example.org
    OIDC_ISSUER_URL=https://id.example.org/realms/dxos
    DXOS_OIDC_ORIGIN=https://id.example.org
    DXOS_APP_URL=https://app.example.org
    ```

    `DXOS_APP_URL` is the Workspace UI address that the realm import accepts as a
    sign-in redirect. Like the other realm settings, it only applies to a new
    `keycloak-data` volume. On an existing installation, add
    `<DXOS_APP_URL>/*` to **Valid redirect URIs** of the client `dxos-portal`
    in realm `dxos` in the admin console. Browsers sign in only on HTTPS or
    `localhost`. `DXOS_APP_URL` is also the one browser origin that the gateway answers cross-origin requests
    for (CORS; default `http://localhost:<WORKSPACE_UI_PORT>`), and Hasura sends
    no CORS headers of its own. See [gateway limits](#gateway-limits-and-timeouts).

7. Optional: seed a demo organization with `scripts/seed-demo.py seed`. It
    creates three departments and six Keycloak accounts (password
    `DEMO_PASSWORD`, default `Demo@2026`) with procurement, maintenance, and
    timesheet roles (and the Personal Library role when `cap-ai` is enabled),
    and is safe to re-run. The other subcommands exercise the stack:

    - `scripts/seed-demo.py scopes` files sample purchase requests (each with a
      quote uploaded to cap-process and scanned by ClamAV) and prints what each
      person sees through the gateway.
    - `scripts/seed-demo.py flow` takes one request through submit, department
      approval, and budget approval with cap-process commands, including the
      refusals on the way.
    - `scripts/seed-demo.py admin` has the operator grant and revoke a role and
      shows what the user may do before and after.
    - `scripts/seed-demo.py org` has an HR administrator add a department and
      move someone into it.
    - `scripts/seed-demo.py lines` has finance add a vendor to the
      application's vendor list, files a request with line items, and shows
      who may read and change them before and after it's submitted.

    Use them on local stacks only. Never seed an installation that holds real
    data or real accounts: every demo account has the same known password.

8. Install applications. The `operator` service installs exactly the
    application packages in `OPERATOR_APPS_DIR` (default `../../apps`, the
    repository's `apps/` relative to `deploy/compose/`, mounted read-only),
    checking every `OPERATOR_RECONCILE_INTERVAL` (default `30s`). It
    runs `dxos-operator reconcile --dir /apps --interval 30s`, the same planner
    and apply code as the Kubernetes controller. No container needs recreating:

    - To install a package, copy its directory in. To upgrade, edit it.
    - To uninstall, remove it. The `core.apps` row becomes `Removed`, its Hasura
      permissions and flows are dropped, its packaged knowledge is retired, and
      the domain tables, data, and roles are kept.
    - Hasura metadata changed by hand is repaired on the next pass.

    The Operator also deploys each application's workflows to Kestra and keeps
    them there. A flow deleted or edited in Kestra is put back on the next pass,
    and cap-process starts sending an application's events to its flow as soon
    as it's deployed. Nothing is uploaded by hand
    ([workflow deployment](../../reference/api/events.md#workflow-deployment)).

    Each new or changed package is installed on its own, so a refused one (for
    example, a capability that isn't enabled) doesn't hold back the others. A
    refused package is retried when it changes, or after ten minutes. While any
    package is invalid (for instance, half-copied), nothing is uninstalled.
    Follow the Operator with `docker compose -f deploy/compose/compose.yaml logs -f operator`, and read each
    package's state from the registry:

    ```bash
    docker compose -f deploy/compose/compose.yaml exec -T postgres sh -c \
      'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT app_id, status, last_error FROM core.apps"'
    ```

    Expected result: every installed package shows `Ready` and an empty
    `last_error`.

    In an installed directory, `install.sh` already built `bin/dxos-operator`.
    In a Git checkout without Compose, build the binaries (`make -C operator build` writes
    `operator/bin/dxos-operator` and `operator/bin/dxos-controller`). The build
    stamps the Operator version from `git describe --tags --always --dirty`
    (falling back to `dev`), so `operator/bin/dxos-operator version` reports the
    built revision. Then validate and apply application manifests with your own
    `deploy/compose/.env` values:

    ```bash
    operator/bin/dxos-operator validate apps/procurement/manifest.yaml
    HASURA_URL=http://localhost:8080 HASURA_ADMIN_SECRET=<HASURA_ADMIN_SECRET> \
    DATABASE_URL='postgres://<POSTGRES_USER>:<POSTGRES_PASSWORD>@localhost:5432/<POSTGRES_DB>?sslmode=disable' \
    operator/bin/dxos-operator apply apps/procurement/manifest.yaml
    ```

## Production install

A production install runs released, versioned images pulled from the registry,
not images built on the host, and runs Keycloak in production mode on
PostgreSQL. It is the same stack as above, with the overlay
`deploy/compose/compose.prod.yaml` on top of `deploy/compose/compose.yaml`. The
development steps on this page do not use the overlay and keep building from
source.

The stack still bind-mounts files from `platform/` (`platform/keycloak`,
`platform/postgres/init`, `platform/apisix`, and others), so an installation
needs the source tree of the same release, not images alone. Get the release
either way:

```bash
VERSION=1.1.0                                      # the release you install, without the "v"
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os
git checkout "v$VERSION"
```

or extract the release archive (see
[out-of-tree archive installation](#out-of-tree-archive-installation)).

1. Write the environment file and set the production values:

    ```bash
    scripts/init-env.sh            # writes deploy/compose/.env with random secrets
    ```

    Then set, in `deploy/compose/.env`, the production section at its end:

    ```bash
    DXOS_VERSION=1.1.0
    KEYCLOAK_HOSTNAME=https://id.example.org
    OIDC_ISSUER_URL=https://id.example.org/realms/dxos
    DXOS_OIDC_ORIGIN=https://id.example.org
    DXOS_APP_URL=https://app.example.org
    ```

    `KEYCLOAK_HOSTNAME`, `OIDC_ISSUER_URL` and `DXOS_APP_URL` are the public
    origins described in
    [out-of-tree archive installation](#out-of-tree-archive-installation); they
    are shared by Keycloak, the services and the UI. `DXOS_VERSION` selects the
    release and is required: the overlay refuses to render without it.
    `DXOS_REGISTRY` (default `ghcr.io/nguyentin05`) names the registry namespace
    for forks that republish the images. Keep `BIND_ADDRESS=127.0.0.1`: your TLS
    reverse proxy reaches the published ports on the host, and the network does
    not.

2. Pull the release images and start the stack:

    ```bash
    docker compose -f deploy/compose/compose.yaml -f deploy/compose/compose.prod.yaml pull
    docker compose -f deploy/compose/compose.yaml -f deploy/compose/compose.prod.yaml up -d
    scripts/test-compose.sh
    ```

    The overlay runs every service that `compose.yaml` builds — PostgreSQL,
    `dxos-identity`, `cap-hr`, the Operator, `cap-process`, the Workspace UI and
    the AI runtime's `opendx-cap-ai` image — from
    `<DXOS_REGISTRY>/opendx-<name>:<DXOS_VERSION>`, and never builds on the
    host. Compose v2.24 or later is required for the `!reset` and `!override`
    tags the overlay uses. The rest of the stack (Hasura, Keycloak's image,
    SeaweedFS, ClamAV, Kestra, APISIX) is pinned in `compose.yaml` already.

    Keycloak runs `start` (not `start-dev`) with `--import-realm`, keeping its
    accounts, sessions and realm in its own PostgreSQL database `dxos_keycloak`,
    the way Kubernetes runs it: the one-shot `keycloak-db` service creates the
    login and database idempotently before Keycloak starts. The `keycloak-data`
    volume is not used; only the realm file and `start.sh` are mounted. TLS ends
    at your reverse proxy, which sets `X-Forwarded-*`
    (`KC_PROXY_HEADERS=xforwarded`); the overlay bundles no proxy.

    An installation made before this change kept its accounts in the file store
    on the `keycloak-data` volume. Move them as described under "Keycloak in
    production mode" in `deploy/README.md` before switching, or start a fresh
    Keycloak database and create the accounts again.

3. Set up sign-in, applications and the rest of the platform as in
    [steps 5 to 8](#out-of-tree-archive-installation). They do not differ for a
    production install.

## Upgrade the production install

The images switch by changing `DXOS_VERSION` and pulling again:

```bash
docker compose -f deploy/compose/compose.yaml -f deploy/compose/compose.prod.yaml pull
docker compose -f deploy/compose/compose.yaml -f deploy/compose/compose.prod.yaml up -d
```

Compose recreates only the services whose image changed, and the data volumes
are kept. Apply any core migration the new release adds with
`scripts/migrate-core.sh --database-url-env <VAR> --through <version>`, then run
`scripts/test-compose.sh`.

Changing the images is the mechanical part; upgrading the data volumes from one
release to the next is not yet tested, so the caveat in
[Upgrade the platform](#upgrade-the-platform) still applies. Take a verified
backup first ([Backup and restore](backup-restore.md)) and check the release
notes. To roll back, set `DXOS_VERSION` to the previous release and run the same
two commands.

## Change a database password

The runtime role passwords in `deploy/compose/.env` reach PostgreSQL only when
its data volume is first created. To change one on a running installation,
change the role and the service that logs in with it together:

| `deploy/compose/.env` variable | Role | Service |
| --- | --- | --- |
| `HASURA_DATABASE_PASSWORD` | `dxos_hasura` | `hasura` |
| `AUTHZ_DATABASE_PASSWORD` | `dxos_authz` | `identity` |
| `PROCESS_DATABASE_PASSWORD` | `dxos_process` | `cap-process` |
| `HR_DATABASE_PASSWORD` | `dxos_hr` | `cap-hr` |
| `KESTRA_DATABASE_PASSWORD` | `dxos_kestra` | `kestra` |

1. Open `psql` as the administrator and set the new password on the role, for
    example `dxos_process`. `\password` asks for the value, so it doesn't
    reach your shell history:

    ```bash
    docker compose -f deploy/compose/compose.yaml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    ```

    ```sql
    \password dxos_process
    ```

2. Put the same value in `deploy/compose/.env` (here
   `PROCESS_DATABASE_PASSWORD`).
3. Recreate the service so that it reads the new value:
   `docker compose -f deploy/compose/compose.yaml up -d cap-process`.

Expected result: the service starts, and `scripts/test-compose.sh` passes. The
data volumes are kept.

## Upgrade the platform

No tested in-place upgrade path exists yet for a Compose installation.
`install.sh` copies a release over an existing directory without removing the
files that the new release dropped, and no script upgrades the data volumes
from one release to the next. Until one exists, the supported path is backup,
fresh installation, and restore:

1. Take a verified backup on the current release
   ([Backup and restore](backup-restore.md)).
2. Install the new release with the same `deploy/compose/.env`, on empty
   volumes.
3. Restore the backup. The restored database holds the schema of the earlier
   release, so apply the core migrations that the new release adds with
   `scripts/migrate-core.sh --database-url-env <VAR> --through <version>`. It
   prints `PASS: migrations applied or unchanged`.
4. Run `scripts/test-compose.sh` and the checks of the
   [verified restore](backup-restore.md#verified-restore).

To roll back, restore the same backup on the previous release.

## Gateway limits and timeouts

APISIX (`platform/apisix`, the same files on Kubernetes) applies these limits to
every installation. The rate limits count requests per client address and per route,
over a fixed 60-second window, and answer `429` above it:

| Route | Requests per minute per client address |
| --- | --- |
| `/v1/graphql` | 1,200 |
| `/api/cap/process/*`, `/api/cap/hr/*`, `/api/cap/ai/*` | 600 each |
| `/api/auth/*`, `/api/identity/*` | 300 |
| `/realms/dxos/*` (discovery, tokens, keys) | 120 |

The demo, the Workspace UI, and the test scripts stay well below these. The
client address is the connecting address. Only when that address is in
`APISIX_TRUSTED_PROXY` (one CIDR range) does the gateway read `X-Forwarded-For`,
and then it takes the last address, the one that proxy appended. Compose trusts
no proxy and ignores the header: requests through the Workspace UI count
against the UI container's address, so all its users share one allowance, and
direct calls to the gateway port count against the address the host's clients
reach the Docker network from. These limits guard against runaway clients
rather than enforce a per-user quota. On Kubernetes, set the load balancer's
range ([Gateway client address](deploy-kubernetes.md#gateway-client-address)).

A GraphQL request may hold at most 256 KiB and 100 selection sets (each
`{ ... }` outside strings and arguments counts once), and a JSON-array (batch)
body is refused; both answer `400`. Text with a NUL character, in the
variables or as a `\u0000` escape in the query, answers `422` with the code
`INVALID_CHARACTER` and the `field` (for example
`variables.object.item_description`): Hasura would otherwise store the text cut
at that character. Mutations sent over the WebSocket aren't checked. Hasura CE
2.45 has no depth or node limit of its own: it accepts `set_api_limits` but
doesn't apply it. GraphQL subscriptions over the WebSocket aren't counted. Row counts are bounded by the
`limit` argument the client sends, not by a per-role maximum.

The gateway gives up on a service that it can't connect to within 2 seconds, so
a stopped service answers `502`, `503`, or `504` promptly, and it never retries
a request. Answers may take up to 20 seconds on `/v1/graphql`, 10 on
`/api/auth/*`, 60 on `/api/cap/hr/*`, 120 on `/api/cap/process/*` (uploads and
commands), and 480 on `/api/cap/ai/*` (the Assistant). Only the `dxos` realm is
forwarded: other realms, `master` included, and the admin console answer `404`
on the gateway. Answers on `/api/*` and
`/v1/graphql` carry `X-Content-Type-Options: nosniff` and
`Cache-Control: no-store`. On both new and existing installations, the Keycloak
start-up job also turns on the lockout after five wrong passwords for the
`master` realm.

## Rebuilding an existing model installation

The Alembic deployment command checks the legacy AI migration ledger and schema
before creating any AI objects. It rejects a Go AI database with a clear error.
Keep the original installation and recovery backup available during cutover.

1. Identify the database, Compose project, private object bucket, and deployment
   identities. Coordinate any rebuild with the installation owner.
2. Create a fresh named target. Preserve the Core schema and migration ledger,
   application authority, private file metadata, and original object bytes with
   the installation's reviewed restore procedure.
3. Run the AI deployment against the fresh target. For a rebuild in place,
   prepare a separate DBA-reviewed procedure for retiring only the legacy
   `cap_ai` schema and its `cap-ai` ledger entries after taking a verified backup.
   No startup or installation command removes them.
4. Republish application packages and register private originals again under
   their current owners. Reissue document grants and, if hosted prompts may be
   sent, deliberately enable the required hosted knowledge switches for the
   bound hosted models. Old AI UUIDs, citations, and conversations stop
   resolving. Originals protected by Core stay in their existing storage.
5. Check health, ingestion, current role access, and model admission before
   routing user traffic to the target.

The [AI deployment guide](../administer/ai-models.md) lists the bootstrap
inputs. [ADR 0011](../../adr/0011-python-intelligence-runtime.md) records cutover
ownership and the parser deployment limitation.

## Kubernetes operator (development cluster)

The `dxos-controller` binary (`operator/cmd/dxos-controller`) runs the Operator
as a Kubernetes controller for the cluster-scoped `DXApplication` resource
([ADR 0004](../../adr/0004-kubernetes-crd-operator.md)). The `dxos-operator`
command-line tool above keeps working without a cluster.

1. Create a disposable kind cluster with PostgreSQL, Hasura, and the Operator:

    ```bash
    GOBIN=$PWD/operator/bin go install sigs.k8s.io/kind@v0.33.0
    make -C operator kustomize
    scripts/k8s/dev-cluster.sh up
    ```

    Credentials are generated into Secrets (`dxos-platform-credentials`,
    `dxos-operator-config`). Data lives in an `emptyDir` and is lost with the pod.

2. Publish an application package as a resource and wait until it's ready:

    ```bash
    go -C operator run ./cmd/dxos-operator export-crd ../apps/procurement \
      | kubectl --context kind-dxos-dev apply -f -
    kubectl --context kind-dxos-dev wait dxapplication/procurement --for=condition=Ready
    kubectl --context kind-dxos-dev get dxapplications
    ```

    The capabilities the package declares (procurement: cap-process, cap-hr,
    cap-work, cap-ai) must be enabled; `scripts/k8s/dev-cluster.sh demo` applies the
    package and demonstrates drift repair.

3. Read the status conditions: `Valid`, `SchemaInSync`, `PermissionsInSync`,
   `Published`, `RolesInSync`, `Ready`, plus `status.activeVersion`. A blocked
   schema change keeps the previous version serving. `RolesInSync=False`
   (`KeycloakUnavailable`) means the role definitions could not be copied to
   Keycloak; the application keeps serving and the next reconcile retries.
   Deleting the resource revokes its grants and marks the `core.apps` row
   `Removed`; the domain tables, data, and roles are kept. A resource may set
   `spec.interval` and `spec.suspend`, and the
   `dxos.io/reconcileAt` annotation requests an immediate reconciliation
   ([control plane](../../concepts/architecture/control-plane.md#kubernetes-controller)).
4. Remove the cluster with `scripts/k8s/dev-cluster.sh down`.

For another cluster, create the `dxos-operator-config` Secret (keys `DATABASE_URL`,
`HASURA_URL`, `HASURA_ADMIN_SECRET`) in `dxos-operator-system`, then run
`make -C operator docker-build deploy IMG=<registry>/dxos-controller:<tag>`
(`docker-build` builds the `dxos-controller` image from `Dockerfile.controller`). The
Operator needs its privileged database connection; never reuse runtime
service credentials.
