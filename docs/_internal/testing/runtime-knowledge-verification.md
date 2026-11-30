---
title: Runtime Knowledge verification
description: Verification evidence for the transition from package sources to file-backed application knowledge.
diataxis: explanation
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# Runtime Knowledge verification

The refactor started from `a9cc41e`. The verification candidate is `40529ca`.
Run integration checks on disposable PostgreSQL 17 and use the
[cutover procedure](../../guides/knowledge/application-knowledge.md#upgrade-from-package-knowledge)
for an installation that still contains package knowledge. Live upload is
gated by `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED`.

| Check | Result |
| --- | --- |
| `make test-integration` with `scripts/ci/provision-test-db.sh` on disposable PostgreSQL 17 | PASS. Includes Operator policy generation, rollback and removal, and File Service upload, status, attachment exclusion, direct read, delegation and revocation. |
| `scripts/test-platform.sh` on empty disposable PostgreSQL 17 | PASS. Core, cap-hr and cap-work schema and SQL contracts. |
| Focused runtime AI authority, lifecycle, upgrade and memory tests on disposable PostgreSQL 17 with pgvector and PGMQ | PASS. Ten cases passed, including the mixed-schema cutover, proof binding, grant/ACL revision race and memory revocation. |
| `scripts/test-rag.sh source` | NOT_RUN. The command exited at the disposable Stack prerequisite check. The live Hasura, gateway, Keycloak, SeaweedFS and ClamAV source gate remains required for release. |
| Static boundary check against `a9cc41e` | PASS. Agent, models, processing, parser, indexing, retrieval, access, readiness, rebuild and dispatch paths have no production diff. The ingestion diff is limited to obtaining the original. Applied predecessor migrations retain their content. |

## Acceptance evidence

| Scenario | Evidence |
| --- | --- |
| Empty application policy and manifest role validation | Operator manifest and schema tests and `TestRuntimeKnowledgeReconcileWithoutDispatcher`. |
| Manager upload and clean registration | File Service PostgreSQL integration, runtime registration tests and scanner contract. |
| Document ACL, named grants and revocation | `test_app_grant_fences`, HTTP lifecycle/revision tests, original READ revalidation and Assistant memory revocation. |
| Safe MANAGE and personal owner isolation | API redaction, owner-only regression suite, current binding checks and uploader departure in source SQL tests. |
| Immutable file policy, indirect path denial and worker fencing | Policy migration test, real attachment trigger, Hasura planner filters, Go and AI delegation checks. Live Hasura source qualification remains outstanding. |
| Forward upgrade and old source withdrawal | Mixed package/personal test verifies preview, lease guard and explicitly scoped cleanup. The personal file, active version and chunk identity, stored vector, replay ledger and conversation survive the upgrade. The legacy version stops qualifying. |
| Advanced RAG V2 and hosted application classification | Existing retrieval, rebuild, readiness, model admission and Agent suites exercise the same source SQL boundaries. |
| Workspace flows | App upload/scan/register, invalid and infected input, stale ACL, cross-page revocation, navigation and Personal Library tests. |

The local checks ran against synthetic fixtures and fake model providers. No
test migrated or cleaned the user's installation.
