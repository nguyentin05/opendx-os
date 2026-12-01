---
title: Concepts
description: "The ideas behind the platform, grouped by the question each group answers, with a suggested reading path."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Concepts

OpenDX-OS is a composable platform for business applications. An application
declares its data, permissions, workflows, and UI configuration in a package; the
platform generates and serves it without a per-application backend.

These pages explain the design and, where it matters, say which parts are
implemented and which are planned. The
[roadmap](https://github.com/nguyentin05/opendx-os/blob/main/ROADMAP.md) tracks
the planned parts. For the exact contracts, use [Reference](../reference/index.md);
for steps, use [Tasks](../tasks/index.md).

## Reading path

1. Start with [Three tiers](architecture/tiers.md) for the overall shape.
2. Read [Capabilities](building-blocks/capabilities.md) and
   [Applications](building-blocks/applications.md) to see what an application
   is made of.
3. Read the [Security model](security/index.md) before you design roles or
   review an installation.
4. Continue with the group that matches your work: data, intelligence, or the
   control plane and runtime.
5. Check [Design decisions](../adr/index.md) and
   [Anti-patterns](design/anti-patterns.md) before you propose a change.

## Groups

| Group | Answers | Pages |
| --- | --- | --- |
| [Architecture](architecture/index.md) | How is the platform layered, and what runs where? | [Three tiers](architecture/tiers.md), [Control plane](architecture/control-plane.md), [Runtime](architecture/runtime.md) |
| [Building blocks](building-blocks/index.md) | What is an application made of? | [Applications](building-blocks/applications.md), [Capabilities](building-blocks/capabilities.md), [Commands and states](building-blocks/commands-and-states.md), [Workflows and events](building-blocks/workflows-and-events.md), [Files](building-blocks/files.md) |
| [Data](data/index.md) | Who owns a piece of data, and how does it change over time? | [Ownership and versions](data/ownership-and-versions.md), [Semantic concepts](data/semantic-concepts.md) |
| [Security](security/index.md) | Who is the caller, what may they do, and what is recorded? | [Identity](security/identity.md), [Authorization](security/authorization.md), [Audit](security/audit.md) |
| [Intelligence](intelligence/index.md) | How do knowledge, models, and the Assistant fit in? | [Knowledge sources](intelligence/knowledge-sources.md), [Models and gateway](intelligence/models-and-gateway.md), [Data processing](intelligence/data-processing.md), [Assistant memory](intelligence/assistant-memory.md) |
| Design | Why is it built this way, and what should be avoided? | [Design decisions](../adr/index.md), [Anti-patterns](design/anti-patterns.md) |
