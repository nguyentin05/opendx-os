# Roadmap

[Tiếng Việt](ROADMAP.md) | **English**

This roadmap lists what each OpenDX-OS release delivers and what is planned
next. The changes in each release are recorded in [CHANGELOG.md](CHANGELOG.md),
and open work is tracked in
[GitHub Issues](https://github.com/nguyentin05/opendx-os/issues). Planned items
and dates can change.

## v0.1.0: Core platform, Operator, and process capability

Released 2026-11-09.

- [x] Three-tier boundaries (`platform/`, `operator/`, `capabilities/`, `workspace-ui/`, `apps/`), data contracts, and the `S01`–`S08` acceptance scenarios.
- [x] Open-source metadata, SPDX headers, and tier boundary checks.
- [x] PostgreSQL core schema, Hasura, Keycloak, APISIX, SeaweedFS, and ClamAV.
- [x] `dxos-operator` with `validate`, `plan`, `apply`, and `reconcile`.
- [x] `cap-process`: version-checked commands, idempotency receipts, and the file quarantine lifecycle.
- [x] Out-of-tree installer, backup and restore scripts, and the first CI workflow.

## v0.2.0: Organization model, Kubernetes controller, and knowledge

Released 2026-11-16.

- [x] One organization per installation, with application- and department-scoped data ([ADR 0005](docs/adr/0005-department-and-application-data-model.md)).
- [x] Keycloak authenticates and `dxos-authz` authorizes ([ADR 0007](docs/adr/0007-keycloak-authenticates-platform-authorizes.md)).
- [x] Multi-table manifests, command payloads, and Kestra workflow deployment ([ADR 0006](docs/adr/0006-where-application-business-logic-lives.md), [ADR 0008](docs/adr/0008-an-application-declares-several-tables.md)).
- [x] `DXApplication` CRD and controller with Hasura drift repair ([ADR 0004](docs/adr/0004-kubernetes-crd-operator.md)).
- [x] `cap-hr`, and native knowledge ingestion in `cap-ai` with scoped retrieval ([ADR 0009](docs/adr/0009-native-rag-identity-and-source-boundaries.md)).
- [x] Cross-department procurement application and demo organization.
- [x] Bilingual documentation site.

## v0.3.0: Workspace UI and delivery pipeline

Released 2026-11-23.

- [x] Workspace UI: application discovery, schema-driven lists and forms, record actions, attachments, and My Work (#104).
- [x] Workspace Assistant across application and personal knowledge (#103).
- [x] Record history (#41), department-scoped work items, and an action inbox derived from record state (#42).
- [x] Access-token refresh in memory, without remounting open screens (#38).
- [x] Vietnamese Workspace UI copy and sample application labels (#45).
- [x] Controller split into the `dxos-controller` binary and image (#106).
- [x] Required CI checks, security scans, image builds, and an attested release workflow started only by a pushed tag (#84, #87, #101, #137).
- [x] Third-party license inventory and texts, Hasura community edition, and license files in every image (#48).

## v0.4.0: Kubernetes deployment, AI runtime, and hardening

Planned for 2026-11-30.

- [x] Kubernetes deployment for any cluster, tested on Amazon EKS, with Keycloak in production mode and day-to-day operations (#173, #196, #197).
- [x] Optional scale to zero for Tier 2 services and ClamAV with KEDA (#192).
- [x] Python AI runtime for `cap-ai`, with provider and model management in the Workspace UI, required embeddings, and durable model operations (#199, #213, #212, #136).
- [x] Assistant conversation memory and context limits, and the second retrieval engine (#255, #259).
- [x] Optional local model serving with Ollama and Infinity, and model setup from a file (#215, #258).
- [x] People and roles administration, the organization screen, and Keycloak account sync (#191, #194).
- [x] Live updates of lists and records over GraphQL subscriptions (#200, #164).
- [x] OpenTelemetry traces, metrics, and logs (#204).
- [x] Hardening from the pre-release test round: backup and restore, gateway limits, secret generation, workflow redelivery, and drift repair in both directions (#230–#243, #252).
- [x] `dxos-operator version` reports the build version (#138), and a refreshed documentation and UI toolchain (#139).

## v1.0.0: First stable release

- [ ] README quickstart and screenshots (#47).
- [ ] Restructured documentation site.
- [ ] Acceptance test round on Compose and Kubernetes, with the results published.

## v1.1.0: Data capability

- [ ] `cap-data` service in the Compose stack: OT ingestion (`S02`), Parquet export (`S07`), and BI lineage (`S08`). The handlers still write the retired `core` tables and must be ported to the `cap_data` schema first (#111).

## Later

- [ ] `cap-work` service and Kanban board (#27, #44).
- [ ] Semantic concept ownership from [ADR 0002](docs/adr/0002-semantic-schema-governance-and-cross-app-data-sync.md).
- [ ] Argo CD GitOps example (#28).
- [ ] Audit hash-chain checkpoints anchored outside the database.
