---
title: Models and gateway
description: How providers, the four model slots, immutable model revisions and the audited Model Gateway decide where model data goes.
diataxis: explanation
status: active
last_reviewed: 2026-12-08
---

# Models and gateway

A model is not part of the platform. The organization runs or buys it, and a
platform operator (`role_operator`) registers it in **Quản trị AI** (AI Management). Registration
records where the model lives (a provider), what exactly is being called (an
immutable model revision), and what it is used for (a slot). Every model call in
`cap-ai` then goes through one component, the Model Gateway, which checks
authority, the processing policy, and the destination immediately before it sends, and
records a durable outcome. No other code calls a model SDK.

## Providers, revisions, and slots

```mermaid
flowchart LR
    subgraph Registry["Registry (platform operator)"]
        P["Provider<br/>execution, endpoint, protocol,<br/>encrypted key"]
        R["Model revision<br/>name, dimension,<br/>input and output limits"]
        S["Slot<br/>LLM | EMBEDDING | VLM | RERANKER"]
        P --> R --> S
    end
    S --> G["Model Gateway"]
    G --> D{"Checks before send"}
    D -->|allowed| X["Provider endpoint<br/>pinned address"]
    D -->|denied| N["Explicit outcome<br/>no send"]
```

**A provider** is a destination. Its execution class is `HOSTED` or `LOCAL`:

| Execution | Endpoint rule |
| --- | --- |
| `HOSTED` | HTTPS; resolves only to globally routable addresses |
| `LOCAL` | HTTP or HTTPS; resolves only to private or loopback addresses |

For both, cloud metadata services and link-local, multicast, and unspecified
addresses are refused. The endpoint, execution class, and protocol of a provider
cannot change after registration; replacing a destination means registering a
new provider and a new model revision
([ADR 0012](../../adr/0012-dynamic-provider-management.md)). A provider can be
renamed, disabled, or given a new API key. Keys are encrypted with a
deployment-held Fernet key (`AI_MODEL_MASTER_KEY`) and are write-only through
the API; the registry shows only whether a key exists.

**A model revision** is an immutable record of one model at one provider: its
name, its output dimension (embedding models only, 1 to 4,096), the largest
request it accepts in characters (`input_chars`, default 24,000), and its output
limit (`output_tokens`, default 1,024). Changing any of these means a new
revision, so everything indexed or answered can name the exact revision that
produced it.

**A deployment** is one enabled provider attached to a revision. A revision may
have several deployments — replicas, endpoint variants, or distinct API keys —
each with a routing `weight`, a `priority`, and optional per-minute request
(`rpm`) and token (`tpm`) limits. Deployments can mix `LOCAL` and `HOSTED`
providers under the same revision. The registry keeps them in
`cap_ai.model_deployments`; `POST /models` creates the first one automatically,
and administrators add, tune, or remove the rest. The gateway's load balancer
spreads calls across a revision's deployments by `weight`, and readiness and
vector search follow every enabled deployment, so removing an old deployment or
deleting its provider leaves the others serving. Because
`cap_ai.models.provider_id` is nullable with `ON DELETE SET NULL`, an old
provider can be deleted once its deployment is gone.

**A slot** holds at most one active revision for each purpose:

| Slot | Used for | Protocol |
| --- | --- | --- |
| `LLM` | Assistant turns and evidence-grounded application answers | OpenAI-compatible |
| `EMBEDDING` | Vectors for indexing and the query side of search | OpenAI-compatible |
| `VLM` | Optional picture descriptions during indexing | OpenAI-compatible |
| `RERANKER` | Optional reordering of search candidates | Cohere or Infinity |

Binding a revision requires an enabled provider and a matching purpose.
Clearing a slot turns that purpose off; disabling a provider stops all dispatch
through it at once. The platform never selects a public-cloud route on its own.

## Probes

A probe sends a fixed synthetic input (a greeting, a sample sentence, a one-pixel
image, or a two-document rerank) to a registered revision before or after
binding it. It carries no tenant data, is recorded in the audit log and the
operation ledger like any other call, and reports `SUCCEEDED`, `FAILED_UNSENT`,
or `UNCERTAIN`. A successful probe shows that the destination answers in the
expected shape within the time limit.

## The gateway's checks

```mermaid
sequenceDiagram
    participant C as Caller (search, worker, Assistant)
    participant G as Model Gateway
    participant DB as cap_ai (registry, ledger)
    participant P as Provider
    C->>G: purpose, payload, processing context
    G->>DB: read bound revision under shared lock
    G->>G: authority and processing policy
    G->>DB: claim operation key (MAY_HAVE_SENT)
    alt key already used
        G-->>C: MODEL_CALL_UNCERTAIN, no send
    end
    G->>G: payload size and context budget
    G->>G: final fence: same binding, policy, exact URL, pinned address
    G->>P: POST, no redirects
    P-->>G: response or rejection
    alt transient rejection (429, 503, 500/502)
        G->>G: quarantine failed deployment, re-check lease and policy
        G->>P: fail over to another deployment, at most two retries
    end
    G->>G: validate shape (dimension, indexes)
    G->>DB: SUCCEEDED, FAILED_UNSENT or UNCERTAIN
    G-->>C: result or explicit error
```

Before anything leaves the process, the gateway:

1. Reads the currently bound revision for the purpose. If none is bound, or the
   caller pinned a different revision, the result is `MODEL_UNAVAILABLE`.
2. Applies the [processing policy](data-processing.md): the caller or indexing
   job must still hold its authority, every source in the payload must still be
   readable, and the payload's data classes must be allowed for this execution
   class. Otherwise the result is `MODEL_PROCESSING_DENIED`.
3. Claims a durable operation key in the ledger with the state `MAY_HAVE_SENT`.
4. Checks the payload against the revision's `input_chars` and, for Assistant
   calls, the working context budget (`MODEL_INPUT_TOO_LARGE`).
5. Resolves the endpoint, requires every resolved address to fit the execution
   class, and pins one address for the connection while still verifying the
   HTTPS host name.
6. Immediately before transport, repeats the binding and policy checks, then
   allows only a `POST` to the registered scheme, host, port, and path.

The SDK runs with retries, fallbacks, caching, proxies from the environment,
and redirects all turned off. The gateway embeds an in-process `litellm.Router`
to choose a deployment for each attempt, honor its `weight`, and quarantine a
deployment that keeps failing. The gateway itself retries only a *rejected*
response: an explicit HTTP rejection that proves the provider answered without
processing the call (429 without `insufficient_quota`, 503, and 500/502). A 429
or 503 is a definitive refusal; a 500/502 is treated as transient, though a
provider could in principle generate before failing, which the bounded retry
accepts. On a retryable rejection the gateway fails over immediately to another
healthy deployment of the same revision, without sleeping; it waits a short
exponential backoff only when it must retry the same deployment. Each attempt
re-checks the call's time limit and the binding and policy fence, and the
gateway never switches model or revision, with at most two retries and all
attempts sharing one time limit. Repeated failures move a deployment into a
cooldown, and when every eligible deployment is cooling down the call fails with
`MODEL_UNAVAILABLE` before any operation key is claimed. A timeout or dropped
connection stays ambiguous and is never resent. Permanent rejections (context
window exceeded, authentication, permission, bad request, not found,
unprocessable input, and content policy) fail at once, mapping to
`MODEL_INPUT_TOO_LARGE` or `MODEL_UNAVAILABLE`. The gateway checks responses
before use: an embedding must have the registered dimension and finite values,
and a reranker must return valid, distinct indexes (`MODEL_INVALID_RESPONSE`
otherwise).

## Uncertain operations are never replayed

A call can fail after the request left the process: a timeout, a dropped
connection, a provider error. The gateway cannot know whether the provider
processed it, and a second send could duplicate cost or disclosure. A rejected
response is different: the provider answered, so nothing was processed. That is
the only case the gateway retries, and it stays bounded. Every call therefore
ends in one ledger state:

| State | Meaning |
| --- | --- |
| `MAY_HAVE_SENT` | Claimed; the outcome is not yet recorded |
| `SUCCEEDED` | The response arrived and passed validation; token counts are kept when reported |
| `FAILED_UNSENT` | No model result was processed: the call stopped before sending, or the provider definitively rejected it |
| `UNCERTAIN` | The request may have reached the provider and failed afterwards |

An operation key can be claimed only once. A caller that retries with the same
key receives `MODEL_CALL_UNCERTAIN` without a send. Indexing that meets an
uncertain batch waits for an authorized user to confirm a new attempt, and an
Assistant turn ends as `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN`. The ledger
records outcomes and token observations, not prompt content
([ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md)).

## Time limits

Each call has a time limit, read by `cap-ai` and `cap-ai-worker` at start-up:

| Setting | Default | Allowed | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | over 0, up to 120 | Interactive calls: Assistant turns, query embedding and reranking, `LLM` and `RERANKER` probes |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | over 0, up to 180 | Worker calls: embedding and picture descriptions while indexing, `EMBEDDING` and `VLM` probes |

The upper bounds follow the surrounding budgets: an Assistant turn holds its
lease for 200 seconds across all its calls, and a worker task stops after 240
seconds. A call that exceeds its limit after sending is `UNCERTAIN`, so a limit
that is too short for a slow provider shows up as uncertain probes and
indexing; [Slow providers](../../tasks/administer/ai-models.md#slow-providers)
explains how to tune it.

## Setting up from the environment

On a stack that is rebuilt often, `scripts/seed-models.py` repeats the AI
Management setup from `.env.models`, a separate, Git-ignored file the services
never read. It calls the same administration API as the UI, so endpoint
validation, key encryption, probes, and the audit log apply unchanged. Slots
with the same endpoint, execution, and protocol share one provider, an existing
provider or revision with the same values is reused, and a slot is bound only
after its probe succeeds. The
[task page](../../tasks/administer/ai-models.md#set-up-models-from-the-environment)
lists the variables.

## Example

An administrator registers a local Ollama server as a `LOCAL` provider at a
private address, adds an embedding revision with dimension 768, probes it, and
binds it to `EMBEDDING`. Indexing starts on the pending documents.

Later the administrator wants a hosted embedding service. The local provider
cannot be repointed, so they register a new `HOSTED` provider with an HTTPS
endpoint and a new revision, probe it, and bind it. Documents indexed with the
old revision leave live search and are re-embedded from saved text. During
re-embedding the hosted service times out on one batch after the request was
sent: that batch is `UNCERTAIN`, the document's job fails with
`MODEL_CALL_UNCERTAIN`, and nothing is resent until an authorized user
confirms a retry.

## What guarantees you get

- Model data leaves `cap-ai` only through the gateway, to a destination a
  current platform operator registered and bound.
- Before each send, the gateway checks the binding, the caller's authority, and
  the processing policy again; a decision made earlier cannot authorize a later
  send.
- A hosted destination is reached only on a public address over HTTPS, a local
  one only on a private or loopback address; redirects are not followed.
- A `LOCAL`-restricted processing context is never dispatched to a `HOSTED`
  deployment, even when the same revision also has hosted deployments; only
  eligible deployments enter the load balancer.
- An operation that may have been sent is never sent again under the same key.
- Every registry change, slot binding, probe, and settings change is audited
  with the acting administrator.

## Limits

- The supported protocols are OpenAI-compatible for `LLM`, `EMBEDDING`, and
  `VLM`, and Cohere or Infinity for `RERANKER`.
- One active revision per slot. A revision may have several deployments; a
  transient rejection fails over to another deployment of the same revision,
  never to a different model or revision.
- Only a rejected response is retried, at most twice; a timeout or dropped
  connection is never resent, and raising a time limit does not add retries.
- An embedding dimension above 4,096 cannot be registered.
- Rotating the master key requires replacing every provider key; see
  [Credentials and model-operation logs](../../tasks/administer/ai-models.md#credentials-and-model-operation-logs).

## Related

- [AI models and providers](../../tasks/administer/ai-models.md): register,
  probe, bind, and tune.
- [Data processing](data-processing.md): which data classes each execution
  class may receive.
- [Knowledge API: Model Gateway](../../reference/rag/api.md#model-gateway) and
  [RAG authorization](../../reference/rag/authorization.md#model-processing-policy).
- ADRs [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md), and
  [0012](../../adr/0012-dynamic-provider-management.md).
