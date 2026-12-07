<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**An open-source platform for an organization's internal applications**

[![License](https://img.shields.io/badge/license-Apache--2.0-2fb998?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square&color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/docs-online-2fb998?style=flat-square)](https://nguyentin05.github.io/opendx-os/docs/en/)

[Tiếng Việt](README.md) | **English**

</div>

## What is OpenDX-OS?

OpenDX-OS is an open-source platform that helps organizations digitize internal processes such as procurement, equipment maintenance, and timesheets on one system. Instead of buying or writing separate software for each task, an organization describes each process as a declaration package, and the platform takes care of the rest.

Built by team Devora at Ho Chi Minh City Open University for the OLP Open Source
Software 2026 competition.

## Core features

- **Applications generated from declarations.** The data schema, permissions,
  approval workflow, and user interface are generated from a single
  declaration. Applications are installed, upgraded, or removed while the
  system stays in operation.
- **Continuous configuration reconciliation.** The operator regularly compares
  the system with its declarations, reverts changes made outside the process,
  and refuses changes that risk data loss.
- **Declared business rules.** Approval authority, step order, and separation
  of duties (a requester cannot approve their own request) are defined in the
  declaration and enforced on every request.
- **Concurrency control and audit trail.** Every state transition is checked
  against the record's version to prevent lost updates, and records who acted,
  when, and in which role.
- **Centralized access control.** Users sign in once through Keycloak. Access
  is determined by role and department, and a revoked role stops working
  within seconds.
- **Unified workspace.** All applications share one interface, a personal work
  list, malware-scanned attachments, and real-time data updates.
- **Permission-aware AI Assistant.** The Assistant answers from internal
  documents, limited to those the person asking is allowed to access. It is an
  optional component, currently supported on Docker Compose.
- **Flexible deployment.** Docker Compose for single-server environments and
  Kubernetes for clusters, with the same application packages.

| Lists by role | Record and history |
| :---: | :---: |
| <img src="docs/assets/landing/list.webp" alt="Procurement request list" width="420"> | <img src="docs/assets/landing/detail.webp" alt="Request record and history" width="420"> |
| **My Work** | **Users and roles** |
| <img src="docs/assets/landing/work.webp" alt="My Work" width="420"> | <img src="docs/assets/landing/people.webp" alt="Users and roles" width="420"> |

The UI is in Vietnamese.

## Kubernetes-native

OpenDX-OS extends the Kubernetes API with the `DXApplication` custom resource
and manages applications with the operator pattern. Each business application
is a resource; `dxos-controller` runs in the cluster, continuously reconciles
the actual state with the declared state, and applies only the difference to
the database, permissions, and workflows.

- **Standard Kubernetes lifecycle.** Install, upgrade, and remove applications
  with `kubectl`. Progress is reported in the resource's status and in
  Kubernetes events.
- **Safe changes.** New configuration is published only after it has been fully
  applied, and a failed upgrade leaves the running version in place. On
  removal, a finalizer revokes permissions and workflows while the data is
  kept.
- **Managed like infrastructure.** Declarations live in Git, are reviewed in
  pull requests, and RBAC limits who may apply them.
- **Off the request path.** The controller takes no part in serving users, so
  applications keep running while it is paused.

On Docker Compose, the same reconciliation runs periodically over the `apps/`
directory.

## Architecture

| Tier | Role | Components |
| :--- | :--- | :--- |
| 3. Applications | Business processes, one declaration package each | Procurement, equipment maintenance, timesheets |
| 2. Capabilities | Services shared by every application | cap-hr, cap-process, cap-ai |
| 1. Platform | Identity, authorization, data, workflows, and the gateway | PostgreSQL, Keycloak, dxos-identity, Hasura, APISIX, Kestra, SeaweedFS, ClamAV |

## Quickstart

### Requirements

- Docker Compose v2 or newer.
- Git.
- Python 3.12 or newer.

### Run with Docker Compose

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os
scripts/init-env.sh          # write deploy/compose/.env with random passwords
docker compose -f deploy/compose/compose.yaml up -d --build
scripts/test-compose.sh      # wait until the services are ready
scripts/seed-demo.py seed    # demo accounts and departments
scripts/seed-demo.py flow    # run one purchase request
```

Open <http://localhost:5173> and sign in as `an.nguyen` (requester),
`cuong.le` (manager), or `giang.vo` (finance). `seed-demo.py` prints the
password. To turn on the AI Assistant, see
[Installation](https://nguyentin05.github.io/opendx-os/docs/en/get-started/installation/).

## Documentation

Bilingual documentation: [English](https://nguyentin05.github.io/opendx-os/docs/en/) and
[Vietnamese](https://nguyentin05.github.io/opendx-os/docs/).

- [Quickstart](https://nguyentin05.github.io/opendx-os/docs/en/get-started/quickstart/)
- [Your first application](https://nguyentin05.github.io/opendx-os/docs/en/tutorials/first-application/)
- [Install with Docker Compose](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/install-compose/)
- [Deploy to Kubernetes](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/deploy-kubernetes/)
- [Performance](https://nguyentin05.github.io/opendx-os/docs/en/reference/performance/)

## Community and license

Ask questions on [Discord](https://discord.gg/Mt7zskvcpU), and report bugs or
propose features in [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
Before sending a pull request, read the [contributing guide](CONTRIBUTING.md)
and the [code of conduct](CODE_OF_CONDUCT.md) (both in Vietnamese). Report
security issues privately as described in the [security policy](SECURITY.md).
Planned work is in the [roadmap](ROADMAP.md).

OpenDX-OS is released under the [Apache License 2.0](LICENSE). Third-party
attribution and licenses are in [NOTICE](NOTICE),
[COPYRIGHT.txt](COPYRIGHT.txt), and
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
