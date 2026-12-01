---
title: Tutorials
description: Guided builds that end with a working application or knowledge package.
diataxis: tutorial
status: active
last_reviewed: 2026-11-30
---

# Tutorials

Each tutorial walks you through a complete build. It starts from a working
installation and ends with something that you can open in the Workspace UI. For
a single job rather than a full build, use [Tasks](../tasks/index.md).

| Tutorial | You build | You need |
| --- | --- | --- |
| [Your first application](first-application.md) | A declarative package with a table, a role, a command, and a screen | A running stack with the demo organization, the repository, and Go |
| [Approval workflow](approval-workflow.md) | A multi-step approval with roles, commands, and a workflow effect | The first application |
| [Application knowledge](application-knowledge.md) | A knowledge-enabled package with published sources and access rules | The AI services (`make ai-up`) |

If you haven't installed the platform yet, start with
[Installation](../get-started/installation.md) and the
[quickstart](../get-started/quickstart.md). The quickstart shows the finished
procurement approval that the [approval workflow](approval-workflow.md) tutorial
rebuilds at a smaller scale.

Before you start, read [Applications](../concepts/building-blocks/applications.md) for the
package model and [Capabilities](../concepts/building-blocks/capabilities.md) for what each
capability provides. The exact field contract is in the
[manifest reference](../reference/manifest/index.md).
