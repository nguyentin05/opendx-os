---
title: Models and gateway
description: How providers, the four model slots, immutable model revisions, probes, ordered fallback and the audited Model Gateway decide where model data goes.
diataxis: explanation
status: active
last_reviewed: 2026-12-07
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
        R["Model revision<br/>name, params, capabilities,<br/>dimension, input/output limits"]
        S["Slot<br/>LLM | EMBEDDING | VLM | RERANKER"]
        F["Fallbacks<br/>ordered revisions,<br/>proven-unsent advance"]
        P --> R --> S
        S --> G["Model Gateway"]
        F --> G
    end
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
renamed, disabled, or given a new API key. Keys are encrypted with one or more
deployment-held Fernet keys (`AI_MODEL_MASTER_KEY`; the first encrypts, every
listed key decrypts) and are write-only through the API; the registry shows only
whether a key exists.

**A model revision** is an immutable record of one model at one provider: its
name, its output dimension (embedding models only, 1 to 4,096), the largest
request it accepts in characters (`input_chars`, default 24,000), its output
limit (`output_tokens`, default 1,024), optional request `params`, and optional
`capabilities`. Changing any of these means a new revision, so everything
indexed or answered can name the exact revision that produced it.

**A slot** holds one active revision for each purpose, plus an optional ordered
list of fallback revisions:

| Slot | Used for | Protocols that can serve it |
| --- | --- | --- |
| `LLM` | Assistant turns and evidence-grounded application answers | `openai`, `groq`, `deepseek`, `ollama`, `vllm`, `huggingface`, `nvidia_nim`, `anthropic`, `gemini` |
| `EMBEDDING` | Vectors for indexing and the query side of search | `openai`, `vllm`, `nvidia_nim`, `gemini`, `jina_ai`, `infinity` |
| `VLM` | Optional picture descriptions during indexing | `openai`, `groq`, `ollama`, `vllm`, `nvidia_nim`, `anthropic`, `gemini` |
| `RERANKER` | Optional reordering of search candidates | `cohere`, `infinity`, `nvidia_nim` |

The gateway publishes this protocol registry at
`GET /api/cap/ai/admin/protocols`: each entry names the LiteLLM prefix, the
transport client, the purposes it can serve, its default base URL, and the
request parameters and capabilities it accepts. Provider registration and model
registration validate against it, so the protocol list is data, not a database
enumeration; adding one does not need a migration.
The Hugging Face Router uses its OpenAI-compatible `/v1` route and currently
serves `LLM` only. The `ollama` protocol also uses Ollama's OpenAI-compatible
`/v1` route for `LLM` and `VLM`, so every request goes through the pinned client;
it does not expose embeddings. Register Ollama's `/v1/embeddings` through the
`openai` protocol when using it for embeddings. Cohere currently supports
`RERANKER` only; its embedding path needs explicit endpoint configuration that
has not been verified through the gateway.

Binding a revision requires an enabled provider, a matching purpose, and a fresh
successful probe. Clearing a slot turns that purpose off; disabling a provider
stops all dispatch through it at once. The platform never selects a public-cloud
route on its own.

## Model parameters and capabilities

Two optional JSON objects on a revision refine how it is called:

- `params` sets provider request defaults such as `temperature`, `top_p`,
  `stop`, `seed`, `reasoning_effort`, embedding `dimensions`, or rerank
  `top_n`. The protocol and model purpose decide which keys are accepted; the object is at most
  4 KiB and holds scalars, flat lists, or one flat object. Gateway payload fields (`messages`,
  `input`, `query`, `documents`) always win, so a parameter cannot replace the
  data being sent.
- `capabilities` records what the model supports. Its keys are `tools`,
  `vision`, `json`, `rerank`, and `embedding`, each a boolean, at most 2 KiB.
  When `tools` or `vision` is omitted, the gateway derives it from LiteLLM's
  bundled catalog for the provider-prefixed model name. Only an explicit
  `false` blocks work: an LLM request with tools is skipped when `tools` is
  false, and a VLM call when `vision` is false (`MODEL_CAPABILITY_UNSUPPORTED`).
  Undeclared capabilities remain the provider's responsibility.

The registered name is the provider's own model id; the gateway adds the
protocol prefix exactly once. A name may contain slashes (`openai/gpt-oss-120b`
is a real model id), and it is never deduplicated against the prefix.

## Probes

A probe sends a fixed synthetic input (a greeting, a sample sentence, a one-pixel
image, or a two-document rerank) to a registered revision, whether or not it is
bound. It carries no tenant data, is recorded in the audit log, the operation
ledger, and `cap_ai.model_probes` like any other call, and reports `SUCCEEDED`,
`FAILED_UNSENT`, or `UNCERTAIN`. A successful probe shows that the destination
answers in the expected shape within the time limit.

Every outcome is recorded; only a `SUCCEEDED` one counts. Binding a slot or
placing a revision in a fallback list requires such a probe no older than
`AI_MODEL_PROBE_MAX_AGE_SECONDS` (default 30 days, between 60 seconds and one
year). The check runs when the binding changes, not on every call, so an
established binding keeps serving until an administrator changes it. Migration
`0022` backfills probes from operations that had already succeeded, so an
upgrade does not invalidate a working binding.

## The gateway's checks

```mermaid
sequenceDiagram
    participant C as Caller (search, worker, Assistant)
    participant G as Model Gateway
    participant DB as cap_ai (registry, ledger)
    participant P as Provider
    C->>G: purpose, payload, processing context
    G->>DB: read primary and ordered fallbacks under shared lock
    G->>G: authority and processing policy
    G->>DB: claim candidate key (MAY_HAVE_SENT)
    alt key already used
        G-->>C: MODEL_CALL_UNCERTAIN, no send
    end
    G->>G: payload size and context budget
    G->>G: final fence: same candidate, policy, exact URL, pinned address
    G->>P: POST, no redirects
    P-->>G: response or rejection
    alt transient rejection (429, 503, 500/502)
        G->>G: bounded backoff, re-check lease and policy
        G->>P: resend, at most two retries
    end
    alt definitive rejection and another candidate
        G->>DB: FAILED_UNSENT for this candidate
        G->>G: next candidate under the same deadline
    end
    G->>G: validate shape (dimension, indexes)
    G->>DB: SUCCEEDED, FAILED_UNSENT or UNCERTAIN
    G-->>C: result or explicit error
```

Before anything leaves the process, the gateway:

1. Reads the primary revision and the ordered fallbacks for the purpose. The
   result is `MODEL_UNAVAILABLE` when there is no primary; a caller that pinned
   a revision gets only that revision, because a different model would
   invalidate the budget the caller measured.
2. Applies the [processing policy](data-processing.md): the caller or indexing
   job must still hold its authority, every source in the payload must still be
   readable, and the payload's data classes must be allowed for this execution
   class. Otherwise the result is `MODEL_PROCESSING_DENIED`. The same policy is
   rechecked for every candidate before its send.
3. Skips a candidate that explicitly declares the needed capability absent.
   This is local proof, so no provider call and no ledger entry are made.
4. Claims that candidate's durable operation key in the ledger with the state
   `MAY_HAVE_SENT`.
5. Checks the payload against the revision's `input_chars` and, for Assistant
   calls, the working context budget (`MODEL_INPUT_TOO_LARGE`).
6. Resolves the endpoint, requires every resolved address to fit the execution
   class, and pins one address for the connection while still verifying the
   HTTPS host name.
7. Immediately before transport, repeats the candidate, policy, and destination
   checks, then allows only a `POST` to the registered scheme, host, port, and
   path.

The SDK runs with retries, fallbacks, caching, proxies from the environment,
and redirects all turned off. The gateway itself retries only a *rejected*
response: an explicit HTTP rejection that proves the provider answered without
processing the call (429 without `insufficient_quota`, 503, and 500/502). A 429
or 503 is a definitive refusal; a 500/502 is treated as transient, though a
provider could in principle generate before failing, which the bounded retry
accepts. Each retry waits a short exponential backoff, re-checks the call's time
limit and the policy fence, and stays on the same revision, with at most two
retries. Retries and fallback candidates share one time limit. A timeout or
dropped connection stays ambiguous, ends the whole call, and is never resent.
A definitive rejection ends that candidate as `FAILED_UNSENT`; if another
ordered candidate exists, the gateway may advance to it. Permanent rejections
(context window exceeded, authentication, permission, bad request, not found,
unprocessable input, and content policy) are definitive too: they end the
candidate and may advance. When every candidate ends without a result, the last
provider error is reported as `MODEL_INPUT_TOO_LARGE` or `MODEL_UNAVAILABLE`.
The gateway checks responses before use: an embedding must have the registered
dimension and finite values, and a reranker must return valid, distinct indexes
(`MODEL_INVALID_RESPONSE` otherwise).

## Ordered fallback

A slot may carry up to 16 fallback revisions for `LLM`, `VLM`, or `RERANKER`.
The platform operator replaces the ordered list atomically with
`PUT /api/cap/ai/admin/fallbacks/{purpose}` and the body
`{"revisions": ["<first>", "<second>"]}`; an empty list removes every fallback,
and the change is audited as `SET_FALLBACKS`. Every revision must be distinct,
match the purpose, be enabled, share the primary's execution class, and have a
fresh successful probe. The primary must already be bound and is always
position 0, so it is not repeated in the list.

At call time the gateway reads the primary and the ordered fallbacks under one
shared lock. Each candidate gets its own ledger key, derived from the purpose,
the caller's operation key, and the candidate's position. The gateway advances
to the next candidate only after a *proven-unsent* outcome:

- the provider definitively rejected the request, so the candidate is recorded
  `FAILED_UNSENT`; or
- the candidate locally declares the needed capability absent, so no provider
  call and no ledger entry are made.

It never advances after `UNCERTAIN`, a processing-policy or authority refusal, a
budget refusal, payload validation, an egress-guard denial, or a caller-pinned
revision. `EMBEDDING` never falls back: vectors from a different model cannot
satisfy the index's active revision. Fallbacks must stay in the same execution
class, so a hosted failure never silently sends data to a local service or the
reverse. Every retry and every candidate shares the call's one deadline, and
only the successful candidate's revision is attached to the result.

## Two-layer egress guard

The gateway checks method, origin, path, query, and pinned address in the request
hook of its injected HTTP client. The hook accepts a request at the exact API
base path or below it, and the client disables environment proxies and
redirects. A second `socket.connect` audit hook covers sockets opened outside
that client; it is active only in the current context and is not inherited by
new threads. The allow-list is the set of validated addresses for the current
call.
`AI_EGRESS_GUARD_MODE=enforce` (the default) blocks a socket outside that set;
`audit` logs only its address and port and allows it for a controlled rollout.
The database fence temporarily allows only the database host's resolved
addresses and port. The socket hook does not inspect DNS lookups or UDP
`sendto`, and it does not constrain connections from child threads. Container
or host `NetworkPolicy` is still required as a third boundary. See
[configuration](../../reference/configuration.md#ai-services).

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
key receives `MODEL_CALL_UNCERTAIN` without a send. A fallback is not a retry:
it is a different immutable revision with its own key, and it is attempted only
after a proven-unsent outcome; an uncertain candidate ends the call before any
later key is claimed. Indexing that meets an uncertain batch waits for an
authorized user to confirm a new attempt, and an Assistant turn ends as
`UNAVAILABLE` with `MODEL_CALL_UNCERTAIN`. The ledger records outcomes and
token observations, not prompt content
([ADR 0010](../../adr/0010-model-operations-without-monetary-admission.md)).

## Time limits

Each call has a time limit, read by `cap-ai` and `cap-ai-worker` at start-up:

| Setting | Default | Allowed | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | over 0, up to 120 | Interactive calls: Assistant turns, query embedding and reranking, `LLM` and `RERANKER` probes |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | over 0, up to 180 | Worker calls: embedding and picture descriptions while indexing, `EMBEDDING` and `VLM` probes |

The upper bounds follow the surrounding budgets: an Assistant turn holds its
lease for 200 seconds across all its calls, and a worker task stops after 240
seconds. Retries and fallback candidates share the one limit; neither gets a
fresh budget. A call that exceeds its limit after sending is `UNCERTAIN`, so a
limit that is too short for a slow provider shows up as uncertain probes and
indexing; [Slow providers](../../tasks/administer/ai-models.md#slow-providers)
explains how to tune it.

## Setting up from the environment

On a stack that is rebuilt often, `scripts/seed-models.py` repeats the AI
Management setup from `.env.models`, a separate, Git-ignored file the services
never read. It calls the same administration API as the UI, so endpoint
validation, key encryption, probes, and the audit log apply unchanged. Slots
with the same endpoint, execution, and protocol share one provider, an existing
provider or revision with the same values is reused, and a slot is bound only
after its probe succeeds. The script also checks every protocol and purpose
against the registry before its first write, and exits non-zero with the
unsupported slot instead of half-applying the file. The
[task page](../../tasks/administer/ai-models.md#set-up-models-from-the-environment)
lists the variables.

## Example

An administrator registers a local Ollama server as a `LOCAL` provider at a
private address, adds an `LLM` revision through its OpenAI-compatible `/v1`
route, probes it, and binds it to `LLM`. To use the same server for embeddings,
they register its `/v1/embeddings` route with the `openai` protocol and bind an
`EMBEDDING` revision with dimension 768.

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
- A slot changes only to a revision with a fresh successful probe, and every
  fallback candidate has one too.
- Before each send, the gateway checks the binding, the caller's authority, and
  the processing policy again; a decision made earlier cannot authorize a later
  send.
- A hosted destination is reached only on a public address over HTTPS, a local
  one only on a private or loopback address; redirects are not followed. A
  socket-level guard backs the pinned destination and can enforce or only audit
  it during a rollout.
- A fallback stays in the same execution class and runs only after a
  proven-unsent outcome.
- An operation that may have been sent is never sent again under the same key.
- Every registry change, slot binding, fallback list, probe, and settings change
  is audited with the acting administrator.

## Limits

- The protocol registry currently offers `openai`, `groq`, `deepseek`,
  `ollama`, `vllm`, `huggingface`, `nvidia_nim`, `anthropic`, `gemini`,
  `cohere`, `jina_ai`, and `infinity`; each serves only its listed purposes.
- The `ollama` protocol, Hugging Face, and Cohere do not currently serve
  `EMBEDDING`; use the `openai` protocol for Ollama's OpenAI-compatible endpoint.
- One active revision per slot, plus at most 16 ordered fallbacks for `LLM`,
  `VLM`, or `RERANKER`; `EMBEDDING` has no fallback and there is no cross-tier
  fallback.
- A fallback is chosen only after a proven-unsent outcome; an uncertain send,
  policy refusal, or pinned revision never moves to another model.
- Only a rejected response is retried, at most twice per candidate; a timeout or
  dropped connection is never resent, and raising a time limit does not add
  retries.
- A probe must be at most `AI_MODEL_PROBE_MAX_AGE_SECONDS` old (30 days by
  default) when a slot is bound or a fallback is added.
- An embedding dimension above 4,096 cannot be registered.
- The master key may be a comma-separated rotation list; rotate by prepending
  the new key and re-encrypting every provider credential before removing the
  old one. See
  [Credentials and model-operation logs](../../tasks/administer/ai-models.md#credentials-and-model-operation-logs).

## Related

- [AI models and providers](../../tasks/administer/ai-models.md): register,
  probe, bind, add fallbacks, and tune.
- [Data processing](data-processing.md): which data classes each execution
  class may receive.
- [Knowledge API: Model Gateway](../../reference/rag/api.md#model-gateway) and
  [RAG authorization](../../reference/rag/authorization.md#model-processing-policy).
- ADRs [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md),
  [0012](../../adr/0012-dynamic-provider-management.md),
  [0016](../../adr/0016-bounded-retry-of-rejected-model-responses.md), and
  [0017](../../adr/0017-provider-agnostic-model-gateway.md).
