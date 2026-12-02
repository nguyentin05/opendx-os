---
title: Reference
description: Canonical contracts for the manifest, data model, security, API, operator commands, and RAG.
diataxis: reference
status: active
last_reviewed: 2026-11-30
---

# Reference

Reference pages describe required behavior. When a page and the implementation
disagree, treat the page as the requirement and report the gap rather than
copying the implementation into the contract.

| Area | Covers |
| --- | --- |
| [Data contracts](data-contracts/index.md) | Identity, roles, tables, writes, versions, files, OT, BI |
| [Manifest](manifest/index.md) | `DXApplication` fields, and the installation and upgrade lifecycle |
| [Security and acceptance](security/index.md) | Invariants, protocol responses, S01–S08 |
| [API](api/index.md) | Capability routes, command boundary, events |
| [`dxos-operator`](cli/dxos-operator.md) | Operator commands, environment, and `dxos-controller` flags |
| [RAG](rag/index.md) | Knowledge API, source authorization, model gateway |
| [Runtime rules](runtime-rules.md) | The subset services re-check before acting |
| [Configuration](configuration.md) | Environment variables and settings of an installation |
| [Performance](performance.md) | Benchmark method and measured results |
| [Glossary](glossary.md) | The terms used across the documentation |

Machine-readable files remain at the repository root under `contracts/`.
