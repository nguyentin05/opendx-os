<div align="center">

<img src="assets/logo.png" alt="OpenDX-OS" width="320">

# OpenDX-OS

**Open-Core Digital Transformation Operating System**

An open-source platform for organizations to build, deploy, and operate business applications on a unified foundation.

[![License](https://img.shields.io/badge/license-Apache--2.0-2f6fdf?style=flat-square)](LICENSE)
[![CI](https://img.shields.io/github/actions/workflow/status/nguyentin05/opendx-os/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/nguyentin05/opendx-os/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nguyentin05/opendx-os?style=flat-square)](https://github.com/nguyentin05/opendx-os/releases)
[![Documentation](https://img.shields.io/badge/docs-online-2f6fdf?style=flat-square)](https://nguyentin05.github.io/opendx-os/docs/en/)

[Tiếng Việt](README.md) | **English**

[Documentation](https://nguyentin05.github.io/opendx-os/docs/en/) · [Quick Start](https://nguyentin05.github.io/opendx-os/docs/en/get-started/quickstart/) · [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues)

</div>

---

## What is OpenDX-OS?

OpenDX-OS is an open-source platform for organizations that want to digitize internal processes such as procurement, equipment maintenance, and timesheet management on a shared system.

Instead of building a separate software product for every business process, an organization describes each application through declarative packages. OpenDX-OS provisions the data structures, permissions, workflows, and runtime interface.

The project is developed by **Team Devora at Ho Chi Minh City Open University** for the OLP Open Source Software 2026 competition.

## Why OpenDX-OS?

Internal applications are often built independently. This leads to fragmented data, inconsistent workflows, and increasing integration and maintenance costs.

OpenDX-OS addresses these challenges through:

- **A shared platform:** business applications reuse identity, data, storage, and workflow infrastructure.
- **Declarative applications:** applications are described through manifests and related resources.
- **Reusable capabilities:** shared capabilities can serve multiple applications.
- **Lifecycle management:** the Operator deploys, upgrades, and reconciles application configuration.
- **Access control:** backend services enforce access based on identity and roles.
- **Flexible deployment:** supports the available Docker Compose and Kubernetes deployment paths.

## Key Features

| Capability | Description |
| --- | --- |
| Declarative Applications | Describe applications using manifests, workflows, and knowledge resources. |
| Dynamic Application Runtime | The App Shell renders applications from their published configuration. |
| Application Lifecycle Management | The Operator validates, plans, applies, and periodically reconciles application state. |
| Identity & Access Control | Centralized sign-in through Keycloak with role-based access enforcement. |
| Workflow Automation | Integrates Kestra to execute business workflows. |
| Data & File Management | PostgreSQL manages application data; SeaweedFS stores files and ClamAV scans them. |
| AI & Knowledge Assistant | `cap-ai` provides knowledge retrieval and an AI Assistant with document-level access controls. |

> Capability availability may vary by deployment. Consult the documentation and roadmap to distinguish implemented functionality from work in progress.

## System Architecture

OpenDX-OS is organized into three tiers, together with a **Control Plane** for application lifecycle management:

- **Tier 1 – Headless Open-Core Platform:** shared infrastructure for identity, data, API gateway, workflows, and storage.
- **Tier 2 – Reusable Capabilities:** shared H-P-D-I capabilities and the App Shell.
- **Tier 3 – Declarative Applications:** business applications packaged with manifests and related resources.
- **Control Plane:** the Operator validates, plans, deploys, and reconciles application packages. It stays outside the normal synchronous request path.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture/system-dark.png">
  <img src="assets/architecture/system-light.png" alt="OpenDX-OS system architecture" width="100%">
</picture>

## AI Agent Architecture

The AI Assistant is provided as a shared Tier 2 capability through `cap-ai`. Tier 3 applications declare knowledge policies and provide documents; they do not need a separate AI backend for each application.

The main request flow is:

1. A user submits a question from the Workspace UI.
2. The Assistant API authenticates the request, checks access, and manages the conversation turn.
3. The Agent Runtime orchestrates the model and available tools.
4. The Tool Registry selects an appropriate tool and checks permissions at execution time.
5. RAG searches only the knowledge sources the user is allowed to access; retrieved context is used to generate an answer with citations.
6. The Model Gateway manages model calls to configured providers.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/architecture/ai-agent-dark.png">
  <img src="assets/architecture/ai-agent-light.png" alt="OpenDX-OS AI Agent architecture" width="100%">
</picture>

## Technology Stack

| Area | Technology |
| --- | --- |
| Identity | Keycloak |
| API Gateway | Apache APISIX |
| Data & GraphQL | PostgreSQL, Hasura |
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

# Wait for services to become ready
scripts/test-compose.sh

# Seed demo data
scripts/seed-demo.py seed

# Run a sample procurement workflow
scripts/seed-demo.py flow
```

Open [http://localhost:5173](http://localhost:5173) to access the Workspace UI. Demo accounts are `an.nguyen`, `cuong.le`, and `giang.vo`; the `seed-demo.py` script prints their password when seeding the environment.

To configure the AI Assistant, see the [installation guide](https://nguyentin05.github.io/opendx-os/docs/en/get-started/installation/).

## For Developers

Want to build a business application on OpenDX-OS?

1. Explore the [platform architecture](https://nguyentin05.github.io/opendx-os/docs/concepts/architecture/).
2. Follow the [first application tutorial](https://nguyentin05.github.io/opendx-os/docs/tutorials/first-application/).
3. Read the [Manifest Reference](https://nguyentin05.github.io/opendx-os/docs/reference/manifest/).
4. Understand the [Data Contracts](https://nguyentin05.github.io/opendx-os/docs/reference/data-contracts/).

## Documentation

- [Documentation – English](https://nguyentin05.github.io/opendx-os/docs/en/)
- [Documentation – Vietnamese](https://nguyentin05.github.io/opendx-os/docs/)
- [Quick Start](https://nguyentin05.github.io/opendx-os/docs/en/get-started/quickstart/)
- [Installation](https://nguyentin05.github.io/opendx-os/docs/en/get-started/installation/)
- [Docker Compose deployment](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/install-compose/)
- [Kubernetes deployment](https://nguyentin05.github.io/opendx-os/docs/en/tasks/operate/deploy-kubernetes/)
- [Roadmap](ROADMAP.md)

## Community & Contributing

- Join the discussion on [Discord](https://discord.gg/Mt7zskvcpU).
- Report bugs or request features through [GitHub Issues](https://github.com/nguyentin05/opendx-os/issues).
- Read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting a pull request.
- Report security vulnerabilities according to [SECURITY.md](SECURITY.md).

## License

OpenDX-OS is released under the [Apache License 2.0](LICENSE). Third-party attributions and licenses are listed in [NOTICE](NOTICE), [COPYRIGHT.txt](COPYRIGHT.txt), and [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).
