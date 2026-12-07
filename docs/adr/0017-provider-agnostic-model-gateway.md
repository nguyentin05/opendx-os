---
title: Provider-agnostic model gateway
description: A protocol registry, fresh probes, safe ordered fallback, and socket-level egress checks govern model calls.
diataxis: explanation
status: active
last_reviewed: 2026-12-07
---

# ADR 0017: Provider-agnostic model gateway

Accepted on 2026-12-07.

## Context

The gateway originally understood a small fixed set of provider protocols and
stored that set in application branches and a database constraint. Adding a
provider required coordinated code and schema changes. A single successful
probe could also remain the basis for a binding indefinitely, and the injected
HTTP client did not cover sockets opened by other protocol clients.

Fallback can improve availability only when the previous candidate is known not
to have processed the request. It must preserve the data-processing boundary
between local and hosted execution and keep the `UNCERTAIN` no-replay guarantee.

## Decision

1. Store supported provider protocols in a `ProtocolSpec` registry. Each entry
defines its LiteLLM prefix, transport client, supported purposes, default base
URL, and allowed request parameters. The registry is exposed to administrators;
protocol selection is validated against the model purpose.
2. Store bounded per-revision request parameters and declared capabilities.
Derive tools and vision support from LiteLLM's bundled catalog when available;
only an explicitly unsupported capability blocks a call before send.
3. Require a recent `SUCCEEDED` probe when binding a model or adding a fallback.
The default freshness window is 30 days and is configurable. Existing successful
model operations are backfilled during migration `0022`.
4. Allow ordered fallback revisions only for `LLM`, `VLM`, and `RERANKER`,
within the primary's execution class. A new candidate is used only after a
provider rejection classified as proven-unsent or a local capability mismatch.
An uncertain send, policy refusal, authority failure, budget failure, or pinned
revision ends the call. Retries and candidates share one deadline. `EMBEDDING`
never falls back.
5. Keep the HTTP request hook's exact URL and pinned-address check, and add a
thread-scoped `socket.connect` guard for other client paths. `enforce` blocks an
unlisted destination; `audit` records its address and port for rollout. Database
fence work suspends the egress scope.
6. Accept a comma-separated `AI_MODEL_MASTER_KEY` rotation list. The first key
encrypts new credentials; all listed keys can decrypt existing credentials.

## Consequences

Administrators can add supported protocols without a protocol-enumeration
migration, but must register a successful probe within the freshness window
before changing bindings or fallback lists. Ordered fallback improves recovery
from definitive provider failures while never switching tiers or replaying an
ambiguous send. The socket guard can catch paths the injected client cannot, at
the cost that strict enforcement can reveal an unmodelled socket path during
rollout; `audit` provides a temporary observation mode. Key rotation requires
both AI services to share the same ordered key list until credentials have been
re-encrypted with the first key.
