---
title: Tasks
description: Find the page for the job you need to do.
diataxis: how-to
status: active
last_reviewed: 2026-11-30
---

# Tasks

Each page here covers one specific job. The pages assume that the platform is
installed. If it isn't, start with
[Installation](../get-started/installation.md). To learn by building, use
[Tutorials](../tutorials/index.md).

## Find your page

| Role | To… | Read |
| --- | --- | --- |
| An employee | Create, submit, or follow a purchase request | [Requests](use/requests.md) |
| A manager or finance reviewer | Approve, reject, or track the records that wait for you | [My Work](use/my-work.md) |
| A knowledge user | Upload documents, search your library, or ask the Assistant | [Library and Assistant](use/library-and-assistant.md) |
| A platform operator | Create accounts, grant roles, place people in departments, and set up an approval chain | [Users and roles](administer/users-and-roles.md) |
| A platform operator | Connect hosted or local models, decide what is sent to them, and tune timeouts | [AI models](administer/ai-models.md) |
| A frontend developer | Connect a screen to the runtime API | [Integrate the UI](develop/integrate-the-ui.md) |
| An app author | Declare and debug a workflow | [Run workflows](develop/run-workflows.md) |
| An app author | Change an installed application safely | [Upgrade an application](develop/upgrade-an-application.md) |
| An operations engineer | Install from an archive or on one host | [Install with Compose](operate/install-compose.md) |
| An operations engineer | Update, scale, or inspect a cluster | [Deploy on Kubernetes](operate/deploy-kubernetes.md) |
| An operations engineer | Back up or restore data and files | [Backup and restore](operate/backup-restore.md) |
| An operations engineer | Collect traces, metrics, and logs | [Observability](operate/observability.md) |
| An operations engineer | Prepare a real deployment | [Production checklist](operate/production-checklist.md) |
| Anyone | Diagnose a failure | [Troubleshooting](operate/troubleshooting.md) |

## How these pages name things

The Workspace UI is in Vietnamese. These pages show each on-screen label in
bold exactly as it appears, followed by an English gloss the first time, for
example **Việc của tôi** (My Work). Identifiers, API field names, and URLs stay
as published.

The administration pages assume the platform role `role_operator`, whose holder is
the *platform operator*. The operate pages are for the *operations engineer*
who deploys and runs the stack. Managing departments in **Tổ chức** (organization) also
needs `role_hr_admin`. Accounts live in Keycloak; roles and departments live in
the platform. For the contracts behind the operate pages, use
[Reference](../reference/index.md).

## Not a task?

- If you're new to the project, start with the
  [Introduction](../get-started/index.md).
- To understand the design, read [Concepts](../concepts/index.md).
- To look up a field, route, or command-line flag, use
  [Reference](../reference/index.md).
