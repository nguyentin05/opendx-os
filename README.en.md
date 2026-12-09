<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="400">

**An open-source platform for an organization's internal applications**

[![License](https://img.shields.io/badge/license-Apache--2.0-2f6fdf?style=flat)](LICENSE)
[![CI](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://badgen.net/github/release/nguyentin05/opendx-os?color=2fb998)](https://github.com/nguyentin05/opendx-os/releases)
[![Docs](https://img.shields.io/badge/docs-online-2fb998?style=flat)](https://nguyentin05.github.io/opendx-os/docs/en/)

[Tiếng Việt](README.md) | **English**

</div>

## Overview

OpenDX-OS is an open-source platform for building, deploying, and operating internal business applications on one shared foundation. Each process, such as procurement, equipment maintenance, or timesheets, is described as a declarative application package. The platform provides identity, access control, data, file storage, workflows, and the user interface.

OpenDX-OS is developed by team Devora at Ho Chi Minh City Open University for the OLP Open Source Software 2026 competition.

## The Challenge

When each department runs its own software, organizations typically face:

- Fragmented data that is hard to consolidate and reconcile across systems.
- Inconsistent processes and access rules.
- Integration, maintenance, and licensing costs that grow with every new application.

## Business Value

- **One platform, many applications:** applications share identity, data, storage, and workflow infrastructure, which lowers integration cost.
- **Faster delivery of new applications:** an application is described with a manifest and related resources instead of being built from scratch.
- **Centralized access governance:** single sign-on through Keycloak, with role-based access enforced in the backend.
- **Automated operations:** the Operator validates, deploys, and upgrades applications, and periodically corrects configuration drift.
- **Control over infrastructure and data:** self-host on Docker Compose or Kubernetes; the source is open under the Apache License 2.0.
- **Governed AI:** the AI Assistant searches only documents the user may read and answers with source citations. Administrators decide whether documents may be sent to external model providers, and every model call is recorded.

## Key Capabilities

| Capability | Description |
| --- | --- |
| Declarative applications | Describe applications with manifests, workflows, and knowledge resources. |
| Dynamic UI (App Shell) | Renders each application from its published configuration. |
| Application lifecycle management | The Operator validates, plans, applies, and periodically reconciles application state. |
| Identity and access control | Centralized sign-in through Keycloak with role-based access control. |
| Workflow automation | Runs business workflows on Kestra. |
| Data and files | PostgreSQL stores business data; SeaweedFS stores files, which ClamAV scans before they are used. |
| Knowledge and AI Assistant | `cap-ai` provides knowledge search and an AI Assistant with per-document access control. |

> Capability availability may vary by deployment. See the documentation and the [Roadmap](ROADMAP.md) to distinguish completed functionality from work in progress.

## System Architecture

OpenDX-OS consists of three tiers and a **Control Plane** that manages the application lifecycle:

- **Tier 1 Headless Open-Core Platform:** shared infrastructure for identity, data, API gateway, workflows, and storage.
- **Tier 2 Reusable Capabilities:** H-P-D-I capabilities and the App Shell, shared by all applications.
- **Tier 3 Declarative Applications:** business applications packaged with manifests and related resources.
- **Control Plane:** the Operator accepts application packages, then validates, plans, deploys, and reconciles their configuration. It stays outside the user request path.

<img src="assets/architecture/system-light.png#gh-light-mode-only" alt="General Architecture OpenDX-OS" width="100%">
<img src="assets/architecture/system-dark.png#gh-dark-mode-only" alt="General Architecture OpenDX-OS" width="100%">

## Technology Stack

| Area | Technology |
| --- | --- |
| Identity | Keycloak |
| API Gateway | Apache APISIX |
| Data and GraphQL | PostgreSQL, Hasura |
| Workflow | Kestra |
| Object Storage | SeaweedFS |
| File Security | ClamAV |
| AI Runtime | Python, FastAPI, LangGraph |
| Model Gateway | LiteLLM |
| Frontend | React |
| Operator | Go |

## Quick Start with Docker Compose

### Requirements

- Docker Engine and Docker Compose v2 or newer.
- Git.
- Python 3.12 or newer.

### Start the platform

```bash
git clone https://github.com/nguyentin05/opendx-os.git
cd opendx-os

# Generate environment variables and random passwords
scripts/init-env.sh

# Start the services
docker compose -f deploy/compose/compose.yaml up -d --build

# Wait for the services to become ready
scripts/test-compose.sh

# Seed demo data
scripts/seed-demo.py seed

# Run a sample procurement workflow
scripts/seed-demo.py flow
```

Open the Workspace UI at [http://localhost:5173](http://localhost:5173). The demo accounts are `an.nguyen`, `cuong.le`, and `giang.vo`; `seed-demo.py` prints their password when it seeds the data.

To configure the AI Assistant, see the [installation guide](https://nguyentin05.github.io/opendx-os/docs/en/get-started/installation/). For production deployments, see the [Kubernetes guide](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/deploy-kubernetes/).

## For Developers

To build a business application on OpenDX-OS:

1. Learn the [platform architecture](https://nguyentin05.github.io/opendx-os/docs/concepts/architecture/).
2. Follow the [first application tutorial](https://nguyentin05.github.io/opendx-os/docs/tutorials/first-application/).
3. Consult the [Manifest Reference](https://nguyentin05.github.io/opendx-os/docs/reference/manifest/).
4. Review the [Data Contracts](https://nguyentin05.github.io/opendx-os/docs/reference/data-contracts/).

## Documentation

- [Documentation (English)](https://nguyentin05.github.io/opendx-os/docs/en/)
- [Documentation (Vietnamese)](https://nguyentin05.github.io/opendx-os/docs/)
- [Quick Start](https://nguyentin05.github.io/opendx-os/docs/en/get-started/quickstart/)
- [Installation](https://nguyentin05.github.io/opendx-os/docs/en/get-started/installation/)
- [Docker Compose deployment](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/install-compose/)
- [Kubernetes deployment](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/deploy-kubernetes/)
- [Roadmap](ROADMAP.md)

## Community and Support

- Talk to the development team on [Discord](https://discord.gg/Mt7zskvcpU).
- Report bugs or request features through [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a pull request.
- Report security vulnerabilities through the process in [SECURITY.md](SECURITY.md).

## License

OpenDX-OS is released under the [Apache License 2.0](LICENSE). Third-party attributions and licenses are listed in [NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt), and [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
