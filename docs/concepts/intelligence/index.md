---
title: Intelligence
description: How models, processing policy, and knowledge sources support search, application answers, and the Assistant.
diataxis: explanation
status: active
last_reviewed: 2026-12-03
---

# Intelligence

Intelligence is optional. An installation can run applications, files, and
workflows without any model, embedding, or vector index. When it is enabled,
the `cap-ai` capability turns documents into searchable knowledge. The
Assistant can answer directly or use knowledge search when it needs evidence.
Intelligence never widens what a person may read:
every request checks the caller's current access, indexing rechecks that each
source is still current, and every model call passes one audited gateway
that decides whether the data may leave the installation.

| Part | Question it answers | Page |
| --- | --- | --- |
| Knowledge sources | Where does knowledge come from, how is it indexed, and who may read it? | [Knowledge sources](knowledge-sources.md) |
| Models and gateway | Which models exist, and how does a call reach one safely? | [Models and gateway](models-and-gateway.md) |
| Data processing | Which data may a hosted model receive? | [Data processing](data-processing.md) |
| Assistant memory | How does the Assistant remember a conversation and ground its answers? | [Assistant memory](assistant-memory.md) |

## Models, slots, and the gateway

The organization runs or buys its models; the platform ships none. A platform
operator (a person acting as `role_operator`) registers each model at a
provider and binds it to a **slot**, the purpose it serves: `EMBEDDING` for
indexing and search vectors, `LLM` for answers and the Assistant, and the
optional `VLM` for picture descriptions and `RERANKER` for reordering search
results. Each slot holds at most one active model revision; unbinding a slot turns that purpose
off.

Every provider has an execution class, fixed when it is registered:

- **`LOCAL`**: the endpoint resolves only to private or loopback addresses, so
  the model runs inside the organization's own network.
- **`HOSTED`**: the endpoint is HTTPS and resolves only to public addresses,
  such as a third-party model API. A model the organization runs itself on a
  public address is also `HOSTED`.

Every model call goes through the **Model Gateway** in `cap-ai`. Immediately
before each send, it checks that the model is still bound, that the caller
still has access, that the data may go to that execution class, and that the
destination is the registered address. It records each call in the **operation
ledger** (`cap_ai.model_operations`): the purpose, the model revision, the
outcome, and token counts. The ledger stores no prompt or answer text. A call that may have
reached the provider is never sent again
([Models and gateway](models-and-gateway.md)).

## What a hosted model receives

The gateway labels each payload with data classes: `QUERY` (text the user
typed), `PERSONAL` (content from, or derived from, a personal library
document), and `APPLICATION` (content from, or derived from, knowledge an
application ships). A `LOCAL` model may receive every class.

!!! warning "Binding a hosted model sends typed text to it"
    Once a platform operator binds a `HOSTED` model, the text users type
    always reaches it: search queries, Assistant questions, and the first
    question of a conversation, which becomes its title. Document content
    reaches a hosted model only when a hosted knowledge switch, which a
    platform operator sets in AI Management, allows its class:
    `allow_hosted_personal` for `PERSONAL` and `allow_hosted_application` for
    `APPLICATION`. Both are off by default.
    Evidence passages, reranker candidates, conversation history, summaries,
    and remembered answers carry the classes of the documents behind them, so
    they need the same switches. A payload with any denied class is not sent.
    To keep typed questions inside the network, bind only `LOCAL` models.

[Data processing](data-processing.md) lists the classes of every call and what
a refusal does.

## The whole path

The diagram follows one document from upload to a cited answer. Solid arrows
stay inside the installation. Dotted arrows are model calls, and every one of
them goes through the Model Gateway.

```mermaid
flowchart LR
    subgraph Sources
        P["Application Knowledge<br/>managed in Workspace"]
        U["Personal library<br/>owner-only upload"]
    end
    P --> A["Admission<br/>ClamAV, size, format, checksum"]
    U --> A
    A --> W["Worker<br/>Docling parse, OCR, chunk"]
    W --> S[("Staged chunks<br/>text and provenance")]
    S --> E["Embed in batches"]
    E --> I[("Index for the active<br/>embedding revision")]
    Q["Question"] --> R["Search<br/>lexical + vector, fused, reranked"]
    I --> R
    R --> C["Access recheck"]
    C --> G["Generate from authorized evidence"]
    G --> C2["Access recheck<br/>before returning"]
    E -.-> GW["Model Gateway<br/>processing policy, operation ledger,<br/>destination checks"]
    R -.-> GW
    G -.-> GW
    GW -.-> M["LOCAL or HOSTED<br/>model provider"]
```

1. **A source arrives.** A manager uploads an application document in
   Workspace, or a person uploads a Markdown or PDF file to their personal library. The file is scanned
   and verified before anything parses it.
2. **The worker indexes it.** The document parser Docling extracts text and its
   provenance (section, page, element); the worker splits the text into chunks,
   and the model in the `EMBEDDING` slot embeds every chunk. Only a complete
   index makes a version searchable.
3. **A question is asked.** Search ranks the caller's readable sources by words
   and by meaning, can reorder the candidates with a reranker, and rechecks
   access before returning anything.
4. **An answer is generated.** A fixed-scope application answer uses authorized
   retrieval evidence. In this example the Assistant uses knowledge search as
   a tool and synthesizes its reply from the permitted results. See how
   [Assistant memory](assistant-memory.md) also supports direct answers and
   follow-up turns.

At steps 2, 3, and 4, the gateway decides whether the payload may go to the
bound model, as described in [What a hosted model receives](#what-a-hosted-model-receives).

## A worked example

A maintenance technician asks the Assistant, "What torque does the pump housing
bolt need?"

- A knowledge manager uploads the pump service manual to the maintenance
  application's knowledge collection. The manual uses `ROLE` access for the
  technician role. The worker indexes it after upload.
- The Assistant searches the sources the technician may read now: the manual
  and the technician's own personal library. It finds the torque table and its
  page number.
- The installation uses a local `LLM`, so application content may reach it. The
  answer cites the manual; opening the citation shows the passage and its page.
- A colleague without the technician role asks the same question. The manual is
  not among the colleague's readable sources, so search returns no evidence and
  the Assistant says it lacks current evidence instead of guessing.

## The runtime

`cap-ai` is a FastAPI service with Haystack retrieval and one LangGraph
Assistant. `cap-ai-worker` runs Celery tasks with Docling and processes one
task at a time; its Celery broker is the PGMQ message queue inside PostgreSQL,
so the Intelligence runtime adds no separate broker. They share one Python
image. PostgreSQL also provides full-text search and the pgvector index, and
Alembic migrations own the `cap_ai` schema
([ADR 0011](../../adr/0011-python-intelligence-runtime.md)). The platform's
`core` schema stays the authority for users, roles, applications, and file
originals: `cap-ai` reads it at request time and never takes access from a
token claim or a client-supplied role list.

The document parser runs inside the worker process without a sandbox. It holds
the worker's database privileges, its queue login, and the model credentials,
so deploy the worker where the documents it parses are trusted at that level.

## What guarantees you get

- Reading a source and sending it to a hosted model are separate decisions. A
  document you may read reaches a hosted model only when its class's switch is
  on.
- Every request checks access against the current `core` state, including
  immediately before a model call and again before a result is returned. A
  platform operator does not bypass personal ownership.
- A model call whose outcome is unknown is recorded and never sent again; the
  caller sees an explicit outcome instead of a guessed result.
- Answers cite only evidence retrieved for the current question, and a citation
  opens only while the reader still has access.
- Unbinding a model or turning off a hosted knowledge switch never deletes documents,
  vectors, or conversation history.

## Limits

- Supported formats are Markdown and PDF; OCR covers English text.
- A source is searchable only after a complete index exists for the active
  embedding model. Without a bound `EMBEDDING` model, nothing is searchable.
- Each input is limited to 20 MiB, each PDF to 100 pages, and each document to
  512 chunks.
- The worker processes one indexing task at a time.
- The parser runs with the worker's privileges.
- The platform ships no model and binds none on installation; a platform
  operator binds each slot.
- [Not yet implemented](../architecture/index.md#not-yet-implemented) lists the
  platform parts that don't exist yet.

## Related

- [Library and Assistant](../../tasks/use/library-and-assistant.md): upload,
  search, and ask.
- [AI models and providers](../../tasks/administer/ai-models.md): register a
  provider, bind a slot, and set the switches and timeouts.
- [Application knowledge](../../tasks/administer/application-knowledge.md):
  enable an application library and manage its documents.
- [RAG reference](../../reference/rag/index.md): the exact contracts.
- ADRs [0009](../../adr/0009-native-rag-identity-and-source-boundaries.md),
  [0010](../../adr/0010-model-operations-without-monetary-admission.md),
  [0011](../../adr/0011-python-intelligence-runtime.md),
  [0012](../../adr/0012-dynamic-provider-management.md),
  [0013](../../adr/0013-mandatory-embedding.md), and
  [0014](../../adr/0014-global-model-processing-policy.md).
