---
title: Installation
description: Install OpenDX-OS on one workstation with Docker Compose.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

# Installation

This tutorial installs OpenDX-OS on one workstation with Docker Compose and
checks that every service answers. For a release archive, a production Compose
deployment, or Kubernetes, use [Install with Compose](../tasks/operate/install-compose.md)
or [Deploy on Kubernetes](../tasks/operate/deploy-kubernetes.md).

## What you need

A workstation with:

- Docker Engine 24 or newer and Docker Compose v2.
- At least 8 GB of RAM available to Docker (16 GB recommended).
- Internet access on the first start, to download the container images.
- Ports `5173`, `5432`, `8080`, `8082`, `8085`, `8091`, and `9080` free, or the
  matching `*_PORT` values changed in `.env` (see [Other ports](#other-ports)).
- `bash`, `curl`, and `git`. The project's scripts are `bash` scripts, and its
  automated tests run on Linux.
- Python 3.12 or newer, for the demo seeding script in the
  [Quickstart](quickstart.md). It needs only the standard library.

Optional tools:

- `make`, only for `make ai-up`, which starts the knowledge services. Without
  `make`, run `scripts/ai-up.sh` instead.
- Go (the version in each module's `go.mod`, currently 1.27) and Node.js 22+,
  only if you build the Operator or UI outside Compose.
- PyYAML, only for the Python test suite.
- `postgresql-client` for direct database inspection.

!!! warning "Local evaluation only"
    The stack binds published ports to `127.0.0.1` by default. Don't expose it
    to an untrusted network. Demo credentials and seeded data are for local
    evaluation only.

## Start the stack

1. Get the code and change into the repository root:

    ```bash
    git clone https://github.com/nguyentin05/opendx-os
    cd opendx-os
    ```

    Run every later command on this page and in the Quickstart from this
    directory.

2. Write `.env` with random secrets:

    ```bash
    scripts/init-env.sh          # writes .env with random secrets
    ```

    The script prints `[init-env] wrote <path>/.env with <n> random secrets (mode 600)`.
    It doesn't overwrite an existing `.env`; pass `--force` to replace it.

3. Optional: adjust `.env` before the first start.

    - If one of the default ports is taken on your machine, change the
      matching `*_PORT` value. [Other ports](#other-ports) lists the variables.
    - If you plan to use the installation without the demo data, set
      `BOOTSTRAP_OPERATOR_EMAIL` to the email of the first administrator.
      [First platform operator](#first-platform-operator) explains the rest.

4. Build and start the services:

    ```bash
    docker compose up -d --build
    ```

    The first start creates the database and loads the capabilities listed in
    `ENABLED_CAPABILITIES` in `.env`. The Operator then installs the sample
    application packages under `apps/`. The list includes `cap-data`: the first
    start creates its database schema, but no `cap-data` service runs in this
    stack yet (see [Limits](../concepts/architecture/index.md#limits)).

    <!-- vale Google.We = NO -->
    On our test machine this command took 82 seconds; downloading the container
    images for the first time can add to that.
    <!-- vale Google.We = YES -->

5. Wait for the services and probe each entry point:

    ```bash
    scripts/test-compose.sh      # waits for services and probes each entry point
    ```

    The script waits up to 300 seconds for the services (set `WAIT_SECONDS` to
    change that). It prints a `PASS` or `FAIL` line for each check, including
    `PASS  procurement Ready` for each installed sample application, and ends
    with `[test-compose] PASS` when every check passes.

PostgreSQL applies the database passwords in `.env` and creates the Kestra
database only when it initializes a new data volume. If you change a database
password in `.env` later, recreate the volume with `docker compose down -v`
(this deletes all data).

## Other ports

Each published port has a variable in `.env`. Change it after step 2 and before
the first start (step 4):

| Variable | Default port | Service |
| --- | --- | --- |
| `WORKSPACE_UI_PORT` | `5173` | Workspace UI |
| `POSTGRES_PORT` | `5432` | PostgreSQL |
| `HASURA_PORT` | `8080` | Hasura GraphQL API |
| `KESTRA_PORT` | `8082` | Kestra |
| `KEYCLOAK_PORT` | `8085` | Keycloak |
| `CAP_PROCESS_PORT` | `8091` | cap-process |
| `APISIX_GATEWAY_PORT` | `9080` | API gateway (APISIX) |

Two of them also change addresses that contain the port, unless `.env` sets
those addresses itself:

| Variable | Addresses that follow it |
| --- | --- |
| `KEYCLOAK_PORT` | `OIDC_ISSUER_URL` (`http://localhost:<port>/realms/dxos`), `KEYCLOAK_HOSTNAME`, and `DXOS_OIDC_ORIGIN` (`http://localhost:<port>`) |
| `WORKSPACE_UI_PORT` | `DXOS_APP_URL` (`http://localhost:<port>`): the sign-in redirect the realm accepts and the one browser origin the gateway allows |

- Keycloak reads `DXOS_APP_URL` only when it imports the realm into a new
  `keycloak-data` volume. After you change `WORKSPACE_UI_PORT` on an existing
  stack, run `docker compose down -v` (this deletes its data), or add the new
  address to the `dxos-portal` client in the Keycloak admin console (the
  [What is running](#what-is-running) table gives its sign-in variables).
- Open the Workspace UI on `http://localhost:<WORKSPACE_UI_PORT>`. Use
  `localhost`, not `127.0.0.1`: the realm accepts `127.0.0.1` only on the
  default port `5173` and on `15173`, the port of the integration test stack.
- A variable exported in your shell overrides `.env`.

??? note "A `.env` from an older release"
    A `.env` written from an older `.env.example` sets `OIDC_ISSUER_URL` and
    `KEYCLOAK_HOSTNAME` to port `8085`. Delete those two lines, or change them
    together with `KEYCLOAK_PORT`.

To serve the platform on other host names, see
[Install with Compose](../tasks/operate/install-compose.md#out-of-tree-archive-installation).

## What is running

| Service | Local address | Sign-in |
| --- | --- | --- |
| Workspace UI (App Shell) | <http://localhost:5173> | A demo account; none exist until you run `scripts/seed-demo.py seed` in the [Quickstart](quickstart.md#seed-the-demo-organization) |
| API gateway (APISIX) | <http://localhost:9080> | A token from Keycloak |
| Hasura GraphQL API (the console is disabled) | <http://localhost:8080> | A token from Keycloak |
| Keycloak admin | <http://localhost:8085/admin> | `KEYCLOAK_ADMIN` and `KEYCLOAK_ADMIN_PASSWORD` in `.env` |
| Kestra | <http://localhost:8082> | `KESTRA_USER` and `KESTRA_PASSWORD` in `.env` |
| cap-process (direct; clients go through the gateway) | <http://localhost:8091> | A token from Keycloak |
| PostgreSQL | `localhost:5432` | `POSTGRES_USER` and `POSTGRES_PASSWORD` in `.env` |

`scripts/init-env.sh` generated the passwords. To read the Keycloak admin
sign-in, run:

```bash
grep -E '^KEYCLOAK_ADMIN(_PASSWORD)?=' .env
```

These are the default ports. If you set other `*_PORT` values in `.env`, use
those instead ([Other ports](#other-ports)).

The knowledge services (cap-ai, the Personal Library, and the Assistant) aren't
part of this stack. `make ai-up` starts them in a separate Compose project,
`opendx-os-ai`. That project has its own new volumes and uses the same host
ports. It starts with an empty Keycloak, so to switch to it:

1. Stop this stack with `docker compose down`. Its volumes stay.
2. Add these two lines to `.env`, so that `docker compose` commands, including
   the ones on these pages and in `scripts/seed-demo.py`, reach the new project:

    ```text
    COMPOSE_PROJECT_NAME=opendx-os-ai
    COMPOSE_FILE=compose.yaml:compose.rag.yaml
    ```

    Without them, pass `-p opendx-os-ai -f compose.yaml -f compose.rag.yaml` to
    each `docker compose` command.

3. Run `make ai-up`. It ends with
   `[ai-up] Personal Library is available.`
4. Seed the demo organization again with `scripts/seed-demo.py seed`.

No AI model is bound yet: search and the Assistant work only after a platform
operator binds models, as [AI models](../tasks/administer/ai-models.md)
describes. Its [Compose installation](../tasks/administer/ai-models.md#compose-installation)
section covers the extra credentials and services.

The `operator` service reconciles `apps/` every 30 seconds
(`OPERATOR_RECONCILE_INTERVAL`): it compares the
packages with what is installed and fixes any difference. It installs new or
changed packages, deploys their workflows to Kestra, and repairs Hasura metadata
that someone changed by hand. To follow its log, run:

```bash
docker compose logs -f operator
```

When the Operator stops, installed applications keep serving; runtime services
don't call it on each request.

## Check the installation

1. Probe the entry points and list the services:

    ```bash
    scripts/test-compose.sh
    docker compose ps
    ```

    `scripts/test-compose.sh` ends with `[test-compose] PASS`. In the
    `docker compose ps` output, every service shows `Up` in the `STATUS`
    column, followed by `(healthy)` for services that have a health check.

2. Check that the Operator installed the sample applications:

    ```bash
    docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
      -c "SELECT app_id, status FROM core.apps ORDER BY app_id"'
    ```

    Each package under `apps/` shows the status `Ready`. A package that needs
    a capability `ENABLED_CAPABILITIES` leaves off is not installed, and
    `test-compose.sh` reports it as `not installed`.

3. If a service is unhealthy, inspect its logs before you change configuration:

    ```bash
    docker compose logs --tail=100 <service>
    ```

The [troubleshooting guide](../tasks/operate/troubleshooting.md) lists the
failures that most often stop a first installation.

## First platform operator

The demo seed in the [Quickstart](quickstart.md) gives `quan.tri` the role
`role_operator`. Without the demo data, nobody can grant roles until you create
the first platform operator:

1. Set `BOOTSTRAP_OPERATOR_EMAIL` in `.env` to the administrator's email. If
   the stack already runs, apply the change with `docker compose up -d`.
2. In the Keycloak admin console, create a user with that email in the `dxos`
   realm, turn on **Email verified**, and set a password. An unverified email
   doesn't count.
3. Sign in to the Workspace UI with that account once.

The account receives `role_operator` on that sign-in, but only while nobody
holds the role. [Users and roles](../tasks/administer/users-and-roles.md)
describes what a platform operator does next. Once that operator exists,
[Manage people](../tasks/operate/manage-people.md) creates further accounts from
the Workspace instead of the console.

## Stop or reset

```bash
docker compose down       # stop, keep the database and object store
docker compose down -v    # stop and delete the volumes
```

!!! danger "`down -v` deletes all data"
    Use it only when you intend to start from an empty installation, for example
    after you change database passwords.

Next: [run the quickstart](quickstart.md).
