---
title: Introduction
description: What OpenDX-OS is, who it's for, and where to start.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

# Introduction

OpenDX-OS is an open-source, three-tier platform for internal business
applications. An application is a package of declarations: its data, roles,
commands, workflows, screens, and knowledge. The platform generates and serves
the application from those declarations, without a per-application backend.

The platform has three tiers:

- **Tier 1** is shared infrastructure: PostgreSQL (the database), Hasura (the
  GraphQL API), Keycloak (sign-in and role assignments), `dxos-identity`
  (accounts, the role mirror, and the registry), APISIX (the API gateway),
  Kestra (the workflow engine), SeaweedFS
  (object storage), and ClamAV (virus scanning).
- **Tier 2** is reusable capability services (Human, Process, Data, and
  Intelligence) and the App Shell, the Workspace UI that draws each
  application's screens from its declarations.
- **Tier 3** is the application package: a manifest that declares its data,
  roles, commands, and screens. Workflows and knowledge are optional additions.
  The package contains no service code.

The Operator is a Go program (`dxos-operator`) that sits outside the request
path. It validates and plans a package, generates the SQL tables (DDL) and
Hasura permissions, and installs, upgrades, or removes the package. When the
Operator stops, installed applications keep serving.

The [glossary](../reference/glossary.md) defines the other terms these pages
use, such as capability, command, and work item.

## Who it's for

- **Evaluators** install the stack on one workstation and run a purchase
  request through its approval chain in the demo organization.
- **Application authors** add an application by declaring its tables, roles,
  commands, and screens, and give the application knowledge.
- **End users** work in the installed applications and, when the knowledge
  services run, in a private library with an Assistant.
- **Platform operators** hold the role `role_operator`: they grant roles,
  place people in departments, and manage AI models.
- **Operations engineers** run the same platform with Docker Compose or on
  Kubernetes.

OpenDX-OS is under active development. Some contracts are implemented and
others are planned. Everything these Get started pages describe works today; the
[roadmap](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md) tracks
the planned parts.

## Start here

1. [Install OpenDX-OS](installation.md) on a workstation with Docker Compose.
2. [Run the quickstart](quickstart.md): seed the demo organization, run a
   purchase request through its approval chain with a script, and inspect the
   result in the Workspace UI. An optional part has you submit and approve a
   request yourself.

You need Docker Engine with Docker Compose v2, `bash`, `curl`, `git`, and
Python 3.12 or newer. [What you need](installation.md#what-you-need) lists the
details. You don't need to know the project beforehand.

## Where to go next

| You want to | Go to |
| --- | --- |
| Understand the design before you use it | [Concepts](../concepts/index.md) |
| Build an application step by step | [Tutorials](../tutorials/index.md) |
| Do a specific job | [Tasks](../tasks/index.md) |
| Look up a contract, field, or command | [Reference](../reference/index.md) |
| Read a decision and its rationale | [Design decisions](../adr/index.md) |
| Change the platform itself | [Contribute](../contribute/index.md) |
