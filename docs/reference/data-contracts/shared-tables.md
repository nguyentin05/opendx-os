---
title: Shared tables
description: The core tables and capability-owned storage every installation shares.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Shared tables

Tier 1 (`core`) never references Tier 2 or Tier 3 tables. Entity IDs are UUIDs;
audit IDs are BIGSERIAL.

| Table | Fields and constraints |
| --- | --- |
| `core.users` | `id` (= Keycloak `sub`), `email` (unique, case-insensitive), `display_name`, `status` (`ACTIVE`/`DISABLED`). A one-way mirror of Keycloak identity: `dxos-identity` inserts the row on a user's first request and updates `email` and `display_name` when the token shows a change. With `KEYCLOAK_IDENTITY_SECRET` set (the `dxos-identity-admin` client) it also syncs `email`, `display_name`, and `status` with the directory every `ACCOUNT_SYNC_INTERVAL` (default 5 minutes); without it, an account disabled in Keycloak keeps working until its access token expires. A `DISABLED` account is refused. No runtime role may delete a row. The `DISABLED` sync needs `core.mirror_account_status`, which `0008_account_status.sql` installs; an existing installation applies it with `scripts/migrate-core.sh --database-url-env DATABASE_URL --through 0008`. Writes go through the login `dxos_authz`, which keeps its name because applied migrations are checksum-verified |
| `core.roles` | `name`, owner `app_id` or `cap_id` (at most one; neither for platform roles), `description`. The operator copies these names to client roles of `dxos-runtime` in Keycloak |
| `core.user_roles` | `(user_id, role_name)`, `granted_by`, `granted_at`: the mirror of Keycloak client-role mappings of `dxos-runtime`, written by `dxos-identity`. Platform operators change it through the service, which maps the Keycloak client role first; each change is audited in the `core` chain |
| `core.apps` | `app_id`, `display_name`, `version`, validated `spec`, `status` (`Pending`/`Applying`/`Ready`/`Failed`/`Removed`), `last_error`. Rows are never deleted |
| `core.capabilities` | `cap_id`, `display_name`, `category_hpdi` (`H`, `P`, `D`, or `I`), `base_route`, `enabled` |
| `core.app_capabilities` | `(app_id, cap_id)`; a capability cannot be disabled while an installed app uses it |
| `core.app_deployments` | One row per install or upgrade attempt: it starts `Applying` and ends `Ready` or `Failed`, with `last_error` |
| `core.app_workflows` | The flows the Operator deployed for each application workflow (`namespace`, `flow_id`, `definition`, `revision`); cap-process routes events by it |
| `core.schema_migrations` | The ledger of `platform/postgres/migrations/core/` (scope `core`) applied to this database, with a checksum that detects an edited migration. For that reason the `dxos_authz` login keeps its name |
| `core.files` | `id`, `app_id`, `bucket`, `object_key`, `file_name`, `scan_status`, `sha256_hash`, `uploaded_by`, `mime_type`, `size_bytes`, `read_policy` (`APP_ATTACHMENT` or `OWNER_ONLY`), scan scheduling; identity and content columns and `read_policy` are immutable |
| `core.audit_logs` | Append-only, hash-chained per application (`chain` = `app_id`, or `core`): `actor_id`, `acting_role`, `action`, `entity_type`, `entity_id`, `entity_version`, `payload` |
| `core.outbox_events` | Durable events with `app_id`, entity identity and version, payload, and delivery state |

The Operator or the assigned service writes the registry, audit, and outbox
tables; user roles read only what their application grants (`sharedAccess`).

[ADR 0002](../../adr/0002-semantic-schema-governance-and-cross-app-data-sync.md)
places domain attributes such as `skill_level` and `work_shift` in application
tables; a shared user does not grant cross-app traversal.

## Capability storage

[ADR 0003](../../adr/0003-modular-capability-schema-separation-for-iot-data.md)
separates the kernel from capability SQL in `platform/postgres/capabilities/`,
loaded for the capabilities listed in `ENABLED_CAPABILITIES`. Each capability
owns its schema and registers itself in `core.capabilities`.

| Capability | Tables |
| --- | --- |
| `cap-hr` | `cap_hr.org_units` (departments, optional parent), `cap_hr.staff` (one department per user, `position`). Users holding the capability role `role_hr_admin` maintain them through the cap-hr service, which changes them only through audited functions (`cap_hr.create_org_unit`, `update_org_unit`, `assign_staff`, `remove_staff`); each change is in the `core` audit chain |
| `cap-work` | `cap_work.work_items`: `app_id`, `title`, `description`, `priority`, `board_column`, `assignee_id`, source record (`source_type`, `source_id`), `created_by` |
| `cap-process` | `cap_process.command_receipts` (command idempotency), `cap_process.processed_workflow_steps` (effect deduplication) |
| `cap-data` | `cap_data.devices`, `cap_data.ot_events`, `cap_data.export_batches`, `cap_data.data_lineage`. The cap-data service handlers still target retired core tables and are scheduled for v1.1.0 (#111) |
| `cap-ai` | `cap_ai.*`: documents, versions, grants, and chunks; ingestion jobs; model providers, models, slots, and operations; global processing settings; Assistant conversations and messages. The Alembic migrations in `capabilities/ai/migrations/` create them ([RAG reference](../rag/index.md)) |

Apps that do not declare a capability get no permissions or relationships on its
tables. Removing access or disabling a capability does not by itself authorize
deleting its stored data.
