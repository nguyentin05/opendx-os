---
title: Glossary
description: The terms used across the platform documentation.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Glossary

Abbreviations in this table also get a hover definition on every page. This page
adds the longer explanation and the link to the canonical contract.

| Term | Meaning |
| --- | --- |
| **Acting role** | The one role a request acts as, named in `X-Hasura-Role` (or the role switcher in the UI). It is accepted only if `core.user_roles` grants it to the caller. |
| **ADR** | Architecture Decision Record. A dated record of a decision and its rationale; see [Design decisions](../adr/index.md). |
| **App Shell** | The React/TypeScript Workspace UI that renders applications from their published manifest. |
| **Application** | A declarative Tier 3 package: a `manifest.yaml` with optional workflows and knowledge. It has no backend service. |
| **Capability** | A reusable Tier 2 service that owns a schema and its rules, such as `cap-process` or `cap-ai`. |
| **Child table** | A table whose rows belong to a parent record; it is edited inside the parent and may be deleted. |
| **Command** | A declared state transition with an expected version, allowed roles, optional payload, and optional record filter. |
| **CRD** | Custom Resource Definition. `DXApplication` is the cluster-scoped resource the Kubernetes controller reconciles. |
| **Data class** | The label the Model Gateway gives each part of a model payload: `QUERY` (text the user typed), `PERSONAL` (from a personal library document), or `APPLICATION` (from application knowledge). Derived content keeps its source's class. See [Data processing](../concepts/intelligence/data-processing.md). |
| **`dxos-identity`** | The Tier 2 service that mirrors Keycloak accounts and role assignments into `core.users` and `core.user_roles`, serves `/api/auth/*` and the application registry, and administers accounts and roles through the Keycloak Admin API. |
| **DDL** | Data Definition Language: the SQL that creates and alters tables. The Operator generates it from the manifest. |
| **Domain table** | A table in `domain.*` owned by one application. It is a process, plain, or child table. |
| **Effect** | A business step a workflow asks cap-process to run for a committed event, such as opening or closing a work item. It runs at most once per event and step. |
| **Execution class** | Where a model provider runs. `LOCAL`: the endpoint resolves only to private or loopback addresses. `HOSTED`: an HTTPS endpoint that resolves only to public addresses, such as a third-party model API. It is fixed when the provider is registered. |
| **FTS** | Full-text search. PostgreSQL lexical ranking stays available when no embedding model is bound. |
| **H-P-D-I** | Human, Process, Data, Intelligence: the four capability areas. `cap-work` is cross-cutting rather than a fifth letter. |
| **Hosted knowledge switch** | One of the two installation-wide booleans of the processing policy, `allow_hosted_personal` (**Tri thức cá nhân**) and `allow_hosted_application` (**Tri thức ứng dụng**), that permit sending that knowledge class to a hosted model. A platform operator sets them in AI Management. Both default to false. |
| **Idempotency key** | A caller-supplied key scoped to actor, app, entity, and command. Replaying it with the same payload returns the recorded result; a different payload returns `409`. |
| **JWKS** | JSON Web Key Set: the public keys a service uses to verify tokens. |
| **Knowledge source** | A document uploaded to an application's library by a manager, or a private document in a personal library. |
| **Model Gateway** | The only code path that dispatches a request to a model provider; it records a durable operation before egress. |
| **Model slot** | One of `LLM`, `EMBEDDING`, `VLM`, or `RERANKER`. Each slot has at most one active immutable revision. |
| **Operator** | `dxos-operator` (Compose) or `dxos-controller` (Kubernetes): the control plane that validates application packages, generates DDL and permissions, and publishes them. Not the platform operator, a person. |
| **Operation ledger** | `cap_ai.model_operations`: the durable state of each model call (`MAY_HAVE_SENT`, `SUCCEEDED`, `FAILED_UNSENT`, `UNCERTAIN`), with its purpose, model revision, and token counts. It stores no prompt or answer text. |
| **OT** | Operational Technology: device and sensor data. The contract exists; the cap-data service is planned for v1.2.0, the release after v1.1.0. |
| **Outbox** | `core.outbox_events`: the table where a command writes its event in the same transaction as the state change. A background publisher in cap-process delivers the events to workflows later, retrying until they arrive. |
| **Personal library** | A user's private documents in cap-ai. Only the current owner can search or read them; no role grants access. |
| **PGMQ** | PostgreSQL Message Queue: the queue inside PostgreSQL that carries cap-ai's indexing jobs (its Celery broker). |
| **Plain table** | A table without a state machine, such as a vendor list. |
| **Operations engineer** | The person who deploys and runs the stack with Docker Compose or on Kubernetes. Not a role in the platform. |
| **Platform operator** | A person who holds the platform role `role_operator`. They grant and revoke roles and manage AI models. Workspace UI messages refer users to the **quản trị viên** (administrator), and cap-ai messages call the role Platform Admin. Not the same as the Operator, `dxos-operator`, which installs applications, or an operations engineer. |
| **Process table** | A table with a state machine, commands, and a record history. |
| **RAG** | Retrieval-Augmented Generation: retrieve authorized evidence, then optionally generate an answer with citations. |
| **`Ready`** | The `core.apps` status of an application with a published version that runtime services serve. During an upgrade, the previous version stays `Ready` until the new one is published. |
| **Receipt** | A command receipt in `cap_process.command_receipts`: the stored response for one actor, application, record, command, and `Idempotency-Key`, written in the command's transaction. A retry with the same key gets it back after access is checked again. |
| **Reconcile** | The Operator's pass that compares the declared application packages with what is installed, applies the difference, and repairs drift in grants and permissions. Under Compose it runs every 30 seconds. |
| **Record filter** | A `recordFilter` condition on a record's columns. In a role's access rule it narrows the scope, so other records are invisible (`404`). On a command it restricts only that command (`403`). |
| **Record inbox** | **Chờ tôi xử lý** (waiting for your action): records whose current state lets the acting role run a command. It is derived from state, not from work items. |
| **Role** | A named grant owned by one application, capability, or the platform. The caller names it in `X-Hasura-Role`; the platform accepts it only if `core.user_roles` grants it now. |
| **Scope** | The reach of an access rule: `own`, `department`, or `organization`, optionally narrowed by the rule's `recordFilter`. |
| **Shared table** | A table in the closed catalog an application may read through `spec.sharedAccess`, such as `core.users` or `cap_hr.org_units`. |
| **Tier** | Tier 1 is shared infrastructure, Tier 2 is capabilities and the App Shell, and Tier 3 is application packages. |
| **Uncertain** | A model call whose network result is unknown. It is never resent; callers see `MODEL_CALL_UNCERTAIN`. |
| **Work item** | A task opened and closed by a workflow effect, read through Hasura and shown in **Việc của tôi** (My Work). |

The hover definitions come from `docs/_snippets/abbreviations.md`, which is
appended to every page. When you add an abbreviation that readers meet before
this page, change both files.
