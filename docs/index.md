---
title: OpenDX-OS documentation
description: Learn what OpenDX-OS is, install it, build an application, and find the first page for your role.
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# OpenDX-OS documentation

OpenDX-OS is an open-source, three-tier platform for internal business
applications. You describe an application as a declarative package: its data,
roles, commands, workflows, screens, and knowledge. The Operator, a Go program
(`dxos-operator`), installs that package onto shared infrastructure and reusable
capabilities, so no application needs its own backend.

To see the platform work, start with [Get started](get-started/index.md): you
install the stack on one machine and run a purchase request through its
approval chain. Otherwise, find your role in [Start by role](#start-by-role).

## Documentation sections

| Section | What you find there |
| --- | --- |
| [Get started](get-started/index.md) | What OpenDX-OS is, a single-machine installation, and a purchase request approved in the demo organization |
| [Concepts](concepts/index.md) | Architecture, building blocks, data, security, and intelligence, and the reasons behind the design |
| [Tutorials](tutorials/index.md) | Guided builds from an empty package to a working application |
| [Tasks](tasks/index.md) | Steps for one job at a time: using, administering, developing, and operating |
| [Reference](reference/index.md) | Exact contracts: manifest, data model, API, security, the `dxos-operator` command, configuration, and glossary |

## Start by role

| Role | Start with | Then |
| --- | --- | --- |
| End user | [Requests](tasks/use/requests.md) | [Library and Assistant](tasks/use/library-and-assistant.md), [My Work](tasks/use/my-work.md) |
| Platform operator (administrator) | [Users and roles](tasks/administer/users-and-roles.md) | [AI models](tasks/administer/ai-models.md) |
| Developer | [Your first application](tutorials/first-application.md) | [Integrate the UI](tasks/develop/integrate-the-ui.md), [Run workflows](tasks/develop/run-workflows.md), [Manifest reference](reference/manifest/index.md) |
| Operations engineer | [Install with Compose](tasks/operate/install-compose.md) | [Deploy on Kubernetes](tasks/operate/deploy-kubernetes.md), [Production checklist](tasks/operate/production-checklist.md), [Troubleshooting](tasks/operate/troubleshooting.md) |
| Evaluator | [Installation](get-started/installation.md) | [Quickstart](get-started/quickstart.md), [Three tiers](concepts/architecture/tiers.md), [Security model](concepts/security/index.md) |

## Most-used pages

- [Installation](get-started/installation.md)
- [Quickstart](get-started/quickstart.md)
- [Your first application](tutorials/first-application.md)
- [Manifest schema](reference/manifest/schema.md)
- [Capability routes](reference/api/capability-routes.md)
- [Data contracts](reference/data-contracts/index.md)
- [Troubleshooting](tasks/operate/troubleshooting.md)

## Releases and community

- Download the [latest release](https://github.com/nguyentin05/opendx-os/releases/latest)
  and read the [changelog](https://github.com/nguyentin05/opendx-os/blob/main/CHANGELOG.md).
- Ask questions and follow the project on [Discord](https://discord.gg/Mt7zskvcpU).
- Report a problem in [GitHub issues](https://github.com/nguyentin05/opendx-os/issues),
  or read [Contribute](contribute/index.md) to change the platform itself.
