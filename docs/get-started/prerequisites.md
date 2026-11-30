---
title: Prerequisites
description: Docker, Compose, and the tools required before starting the tutorial.
diataxis: tutorial
audience: [evaluator, operator]
status: active
owner: platform
last_reviewed: 2026-11-29
---

# Prerequisites

You need a workstation with:

- Docker Engine 24 or newer and Docker Compose v2;
- at least 8 GB of RAM available to Docker (16 GB recommended);
- ports `5173`, `5432`, `8080`, `8082`, `8085`, `8091` and `9080` free, or the
  matching `*_PORT` values overridden in `.env` (see [other ports](#other-ports));
- `bash`, `curl`, and `git`.

Optional tools:

- Go 1.24+ and Node.js 22+ only if you build the Operator or UI outside Compose;
- Python 3.12+ with PyYAML for the Python test suite and demo seeding;
- `postgresql-client` for direct database inspection.

The stack binds published ports to `127.0.0.1` by default. Do not expose it to an
untrusted network. Demo credentials and seeded data are for local evaluation only.

## Other ports

Set the `*_PORT` values in `.env` before the first start. The addresses that
contain a port follow them unless `.env` sets them itself:

| Port | Follows it |
| --- | --- |
| `KEYCLOAK_PORT` | `OIDC_ISSUER_URL` (`http://localhost:<port>/realms/dxos`), `KEYCLOAK_HOSTNAME` and `DXOS_OIDC_ORIGIN` (`http://localhost:<port>`) |
| `WORKSPACE_UI_PORT` | `DXOS_APP_URL` (`http://localhost:<port>`): the sign-in redirect the realm accepts and the one browser origin the gateway allows |

- A `.env` written from an older `.env.example` sets `OIDC_ISSUER_URL` and
  `KEYCLOAK_HOSTNAME` to port `8085`. Delete those two lines, or change them
  together with `KEYCLOAK_PORT`.
- Keycloak reads `DXOS_APP_URL` only when it imports the realm into a new
  `keycloak-data` volume. After changing `WORKSPACE_UI_PORT` on an existing
  stack, run `docker compose down -v` (this deletes its data), or add the new
  address to the `dxos-portal` client in the Keycloak admin console.
- Open the Workspace UI on `http://localhost:<WORKSPACE_UI_PORT>`. The realm
  accepts `127.0.0.1` only on ports `5173` and `15173`.
- A variable exported in your shell wins over `.env`.

To serve the platform on other host names, see
[installation](../operations/installation.md#out-of-tree-archive-installation).

Next: [run the local stack](local-stack.md).
