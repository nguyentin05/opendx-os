---
title: Advanced RAG v2 verification
description: Commands, results and NOT_RUN items for the advanced RAG engine v2 development branch.
diataxis: how-to
audience: [platform-developer, operator]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# Advanced RAG v2 verification

This records the functional checks for the `advanced-rag-engine-v2` work on
`feature/advanced-rag-engine-v2` (baseline `86c6e78`, implementation through
`261bcc7`, plus this documentation commit). It is development-branch evidence,
not a release-candidate round under the [release test plan](test-plan.md), and
it makes no accuracy claim: benchmark, Gold Dataset and real-model quality
testing are reserved for the owner after implementation.

## Environment

- Linux host, Docker 29.9, PostgreSQL 17 disposable Compose database with
  pgvector and PGMQ.
- Python 3.12, locked `uv` environment, pinned Docling layout and TableFormer
  assets, Tesseract with `eng` and `vie`.
- All model transports in tests are deterministic doubles; no inference
  endpoint was called.

## Results

| Check | Command | Status | Result |
| --- | --- | --- | --- |
| Canonical AI suite | `make test-ai` | PASS | exit 0; 462 passed, 5 skipped; disposable stack removed afterwards |
| Source hygiene | `make check-hygiene` | PASS | SPDX, metadata and text encoding verified |
| Tier boundaries | `python3 scripts/check_architecture.py` | PASS | runtime code stays domain-agnostic (the untracked local `.venv` is moved aside, since it is not source) |
| Documentation contracts | `python3 -m unittest tests.test_docs` | PASS | 11 passed |
| Core RAG file gate | `scripts/test-rag.sh source` | NOT_RUN | needs a full running Compose installation with demo accounts, Hasura, File Service and S3; not started under the low-resource policy |
| Strict docs build | `DOCS_SOCIAL=false mkdocs build --strict` | NOT_RUN | MkDocs is not installed in this environment |
| AI image runtime assets | `docker compose build cap-ai` then in-image `tesseract --list-langs` | NOT_RUN | not built here; `make test-ai` exercises host Tesseract and the pinned parser assets |
| Semantic/quality evaluation | owner manual test | NOT_RUN | explicitly out of scope for this plan; no measured accuracy improvement is claimed |

The 5 skips require additional disposable databases or `TEST_DATABASE_URL`;
none is counted as PASS.

## Observations

- Fresh-database and `0012`/`0013` upgrade paths are covered by
  `test_index_rebuild.py`; the development reset is exercised only against a
  disposable `_test` database.
- Live revocation, source withdrawal and model-switch paths are covered by the
  retrieval, readiness and Agent suites.
- The persisted test database accumulates rows across repeated runs, so one
  failure listing test is not hermetic; it passes on a freshly provisioned
  database. Canonical `make test-ai` always provisions a fresh database.
