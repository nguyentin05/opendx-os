---
title: Manifest lifecycle
description: Installation, upgrade, registry rows, and runtime consumers.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Manifest lifecycle

## Installation and registry

After an application's DDL and Hasura metadata succeed, installing it writes the
`core.apps` row (`Ready`), its roles in `core.roles`, and its capabilities in
`core.app_capabilities` in one transaction. `core.app_deployments` records each
attempt. A failed upgrade keeps the previous version `Ready` and records
`last_error`; a failed first install leaves the row `Failed`. The Operator
refuses an application before any change if it declares a role owned by another
app, a capability, or the platform, or a capability that is not enabled. At most
one `Ready` application may enable the personal library.

Uninstalling marks the row `Removed`, drops its Hasura permissions, retires its
packaged knowledge, and releases its capabilities. It keeps the domain tables,
data, roles in `core.roles`, and role assignments in `core.user_roles`.

An install or upgrade that no longer declares a role deletes that role from
`core.roles`, and the foreign key deletes every assignment of it from
`core.user_roles` in the same transaction.

An upgrade may add a table, a nullable column, or a state, and the system
columns a new declaration needs when they have a default (for example `status`
when a table gains a state machine). A table that is no longer declared loses
its Hasura permissions and keeps its rows. A changed type
or nullability, a new required column, a column that is no longer declared, or
a state removed while records use it refuses the upgrade, and the previous
version keeps serving.
[Upgrade an application](../../tasks/develop/upgrade-an-application.md) walks
through a safe upgrade. Capability services refuse a `core.apps` row written in
the single-table shape that preceded ADR 0008 until the application is
reinstalled.

## Consumers

cap-process reads `Ready` rows of `core.apps` whose capabilities are all
enabled ([runtime rules](../runtime-rules.md#rules-the-services-enforce)).
A command runs on the table that declares it. cap-process accepts it only on a
record the acting role can read under that table's `select` scope and record
filter, and records the acting role in the audit row and the event
([contracts](../runtime-rules.md#identity-roles-and-commands)).
