<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**An open-source platform for an organization's internal applications**

[![License](https://img.shields.io/badge/license-Apache--2.0-2fb998?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square&color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/docs-online-2fb998?style=flat-square)](https://nguyentin05.github.io/opendx-os/en/get-started/)

[Tiếng Việt](README.md) | **English**

</div>

OpenDX-OS brings an organization's internal processes, such as procurement,
equipment maintenance, and timesheets, onto one self-hosted platform. Each
process is described as a declarative application package: the data it keeps,
the roles that take part, the states a record moves through, and what each role
may see and do. The platform turns that package into a working application,
with its database tables, permissions, approval workflow, and user interface,
and installs it while the system keeps running.

Sign-in, authorization, audit, file storage with virus scanning, and an AI
Assistant are part of the platform, so every application gets them without
writing new backend code. The same configuration runs with Docker Compose on a
single machine or on Kubernetes.

OpenDX-OS is developed by team Devora (Ho Chi Minh City Open University) for the
OLP Open Source Software 2026 competition.

## Features

**Applications as declarations**

- Install an application while the platform is running: copy its package into
  `apps/` (Compose) or apply a `DXApplication` resource (Kubernetes). It is
  served within one reconcile cycle, about 30 seconds, without a build or a
  redeployment.
- Each command declares its source states, target state, allowed roles, and
  record filter. For example, a manager cannot approve their own request.
- The Operator compares the running configuration with each package and
  repairs permissions or metadata that were changed by hand.

**Security and governance**

- Keycloak authenticates every user once for all applications; the platform
  authorizes each request by role and department, and a revoked role stops
  working within seconds.
- Every command is checked against the record's version, so a change based on
  stale data is refused instead of overwriting newer work. Each step records
  who acted, when, and in which role.
- Uploaded files are quarantined and scanned with ClamAV before anyone can
  download them.

**Shared capabilities**

- Human: departments and people, which decide who sees which records.
- Process: versioned commands, attachments, record history, and a personal
  My Work list.
- Intelligence: an AI Assistant that answers from the organization's documents
  with citations, using only documents the person asking may read, and a
  personal document library.
- Data: device data, exports, and business intelligence are planned; see the
  [roadmap](ROADMAP.md) (in Vietnamese).

**Operations**

- Runs on one server with Docker Compose, or on Kubernetes (Amazon EKS, Google
  GKE, Azure AKS, or a self-managed cluster) from the same configuration.
- On Kubernetes, the capability services and ClamAV can scale to zero while
  idle and start on the next request.
- Logs, metrics, and traces use OpenTelemetry.
- Secrets are generated per installation. Every change is scanned with
  gitleaks, Trivy, and CodeQL, and release artifacts carry build provenance
  attestations.

## Screenshots

| Lists by role | Record and history |
| :---: | :---: |
| <img src="docs/assets/landing/list.webp" alt="Procurement request list" width="420"> | <img src="docs/assets/landing/detail.webp" alt="Request record and history" width="420"> |
| **My Work** | **Users and roles** |
| <img src="docs/assets/landing/work.webp" alt="My Work" width="420"> | <img src="docs/assets/landing/people.webp" alt="Users and roles" width="420"> |

The Workspace UI is in Vietnamese.

## Architecture

| Tier | Purpose | Components |
| :--- | :--- | :--- |
| 3. Applications | One package per business process, added or removed while the platform runs | Procurement, equipment maintenance, timesheets |
| 2. Capabilities | Services built once and shared by every application | Human (`cap-hr`), Process (`cap-process`), Intelligence (`cap-ai`), Workspace UI |
| 1. Platform | Identity, authorization, storage, workflows, and the API gateway | PostgreSQL, Keycloak, Hasura, APISIX, Kestra, SeaweedFS, ClamAV |

See the [architecture overview](https://nguyentin05.github.io/opendx-os/en/architecture/)
and the [architecture decision records](https://nguyentin05.github.io/opendx-os/en/adr/).

## Getting started

Requirements: Docker with Docker Compose v2, Git, and Python 3.12 or newer.

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os
scripts/init-env.sh             # write .env with random secrets
docker compose up -d --build
scripts/test-compose.sh         # wait for the stack and check each service

scripts/seed-demo.py seed       # demo accounts, departments, and roles
scripts/seed-demo.py flow       # run one purchase request through approval
```

Open <http://localhost:5173> and sign in as `an.nguyen` (requester),
`cuong.le` (manager), or `giang.vo` (finance). The demo password is printed by
`seed-demo.py`.

The [getting started guide](https://nguyentin05.github.io/opendx-os/en/get-started/)
walks through the first approval. Read the
[installation guide](https://nguyentin05.github.io/opendx-os/en/operations/installation/)
before you make the platform reachable by other people, and the
[Kubernetes guide](https://nguyentin05.github.io/opendx-os/en/operations/kubernetes/)
to deploy to a cluster.

## Development

Building from source requires Go (the version in `operator/go.mod`), Node.js
with npm for `workspace-ui/`, and Python 3.12 with PyYAML.

```bash
make check                                  # repository and architecture checks
python3 -m unittest discover -s tests -v    # Python tests
make test                                   # Go tests, UI tests, and the UI build
```

| Directory | Contents |
| :--- | :--- |
| `platform/` | Tier 1 configuration: database, identity, gateway, and workflows |
| `operator/` | `dxos-operator` and the Kubernetes controller |
| `capabilities/` | Tier 2 services |
| `workspace-ui/` | The React and TypeScript Workspace UI |
| `apps/` | Sample application packages |
| `deploy/` | Kubernetes manifests and overlays |

To write your own application, start with
[adding an application](https://nguyentin05.github.io/opendx-os/en/guides/adding-an-app/).

## Documentation

The documentation is published at <https://nguyentin05.github.io/opendx-os/en/>.

- [Getting started](https://nguyentin05.github.io/opendx-os/en/get-started/)
- [Architecture](https://nguyentin05.github.io/opendx-os/en/architecture/)
- [Adding an application](https://nguyentin05.github.io/opendx-os/en/guides/adding-an-app/)
- [Data contracts](https://nguyentin05.github.io/opendx-os/en/reference/data-contracts/)
- [Operations](https://nguyentin05.github.io/opendx-os/en/operations/)
- [Security and acceptance criteria](https://nguyentin05.github.io/opendx-os/en/reference/security/)

## Community

- Ask questions and discuss ideas on [Discord](https://discord.gg/Mt7zskvcpU).
- Report bugs and propose features in
  [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Read the [contributing guide](CONTRIBUTING.md) (in Vietnamese) before opening a pull
  request. Everyone taking part is expected to follow the
  [code of conduct](CODE_OF_CONDUCT.md) (in Vietnamese).
- Report security vulnerabilities privately, as described in the
  [security policy](SECURITY.md) (in Vietnamese).

## License

OpenDX-OS is licensed under the [Apache License 2.0](LICENSE). See
[NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt), and
[THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) for attribution and
third-party licenses.
