---
title: RAG authorization
description: Source authorization and identity model for native RAG.
diataxis: reference
status: active
last_reviewed: 2026-12-03
---

# RAG authorization and source trust

## Document access

Core owns ACTIVE user status, role membership, enabled capabilities, and
Ready applications. Application source reads require a qualifying
app-owned role within the manifest ceiling. RESTRICTED mode also requires
a named-user grant for the current document access epoch and the app's
policy generation. MANAGE is checked independently and does not confer READ.
Personal knowledge requires the current owner and live library eligibility.
The platform operator does not bypass either path.

Search applies source authority and embedding readiness before lexical or
vector ranking and rechecks both before returning content. The same
readiness gate applies to live citation previews and Assistant memory reuse.
Originals check live source version and authority independently of embedding.
Withdrawing an app immediately removes its sources from retrieval. Changing
the policy updates current role eligibility and invalidates old named grants.

## Assistant source selection and historical transcripts

The Assistant resolves qualifying roles from the caller's current Core
membership for each source app. Its search tool can narrow results to
personal or one application. Historical messages are visible only to
their owner. Current reads and model egress reauthorize retained
provenance. Revoked or unprovable derived context is dropped before
reuse. Access to a historical message never grants live citation access.

If any summary source becomes ineligible, the Assistant drops the whole
summary and considers eligible turns after its coverage cursor. Normal
generation and compaction carry the provenance of all included memory.
Derived search queries and later generations retain the provenance of
sources previously supplied to the model, even when the corresponding
observations are no longer packed.

Turn capabilities govern which tools can be called and whether memory can be
used. The knowledge tool rechecks current availability and the pinned LLM
revision before retrieval. The gateway independently checks processing
admission before each send. It applies the hosted knowledge fence to generation
for a turn with knowledge search or memory enabled, as well as to compaction
and derived retrieval, even when a payload has no source references. Tool
visibility grants no source access or processing permission. Any future tool
that sends business data to a model must carry trusted provenance and satisfy
the applicable processing policy. A policy recovery uses only the caller's
original question and a trusted instruction. See [Assistant behavior](answers.md).

## Service and database authority

API, worker, and broker logins are distinct. Core access uses narrow SQL
grants and source-authority functions. The File Service serves ingestion bytes
after checking the worker identity, exact lease and original metadata. Its
application original route checks live READ against cap-ai before and after
fetching the object. Internal paths are outside the public APISIX route.

## Model-processing policy

Two installation-wide switches in `cap_ai.processing_settings`,
`allow_hosted_personal` and `allow_hosted_application`, govern model-processing
admission. All four purposes (LLM, EMBEDDING, VLM, and RERANKER) and every app
share them:

| Data class | Local model | Hosted model |
| --- | --- | --- |
| QUERY | Allowed | Allowed |
| PERSONAL | Allowed | Allowed when `allow_hosted_personal` is true |
| APPLICATION | Allowed | Allowed when `allow_hosted_application` is true |

An empty context or an unknown data class is denied on both. A mixed context
must pass for every class it contains, and QUERY never overrides a denied
source. Both switches default to false, and a missing
settings row denies hosted knowledge.

This table covers model-processing admission only. Current actor or job
authority, live source READ and readiness, provenance, a valid model binding,
destination security, and operation replay protection still apply. An
applicable denial takes precedence. A current platform operator registers the
provider endpoint, and that registration is the destination authority; it
does not by itself authorize sending tenant data. Enforce purpose limits,
exact transport URL, DNS-pinned connections, address-class rules, and no
redirects before sending credentials or content. A stale decision cannot
authorize a later send: the gateway rechecks admission under the shared lock
immediately before transport. See
[ADR 0014](../../adr/0014-global-model-processing-policy.md).

The persisted operation key protects against replay after uncertainty.
Run no second send for the key after an uncertain outcome, including retries
from the task executor, SDK, or graph. A definitive provider rejection is
different: the gateway may resend it within the same key, at most twice, and
records the call unsent because nothing was processed. The provider key is
encrypted in PostgreSQL and remains write-only at the API. See
[Model administration](../../tasks/administer/ai-models.md).
