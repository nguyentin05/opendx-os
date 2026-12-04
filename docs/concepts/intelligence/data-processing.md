---
title: Data processing
description: How the two installation-wide hosted knowledge switches and the processing policy decide which data a model may receive.
diataxis: explanation
status: active
last_reviewed: 2026-12-04
---

# Data processing

Reading a document and sending it to a model are separate decisions. Access
rules decide who may read a source; the processing policy decides whether the
content may then go to the bound model. A local model runs inside the
organization's own network, so it may receive anything the caller may read. A
hosted model runs outside it, so document content reaches a hosted model only
when an installation-wide switch allows that class of data
([ADR 0014](../../adr/0014-global-model-processing-policy.md)).

## Data classes

The gateway labels every payload it sends with the classes it contains:

| Class | What it is |
| --- | --- |
| `QUERY` | What the user typed: a search, a question, a first message used for a title |
| `PERSONAL` | Content from, or derived from, a personal library document |
| `APPLICATION` | Content from, or derived from, an application knowledge source |

Derived content keeps its origin. A search query the Assistant writes after
reading a document, a conversation summary, and a remembered answer all carry
the provenance of the sources behind them, so they count as `PERSONAL` or
`APPLICATION` as well as `QUERY`.

## The two switches

| Class | `LOCAL` model | `HOSTED` model |
| --- | --- | --- |
| `QUERY` | Allowed | Allowed once a platform operator binds the hosted model |
| `PERSONAL` | Allowed | Only with `allow_hosted_personal` (**Tri thức cá nhân**) |
| `APPLICATION` | Allowed | Only with `allow_hosted_application` (**Tri thức ứng dụng**) |

Both switches start **off** on a new installation and after an upgrade. They
apply to all four purposes, every application, and every current and future
hosted revision, so there is no per-application or per-model exception to
manage. Binding a hosted model is the decision to send `QUERY` text to it; the
switches decide whether knowledge content may follow.

A payload may mix classes. Every class it contains must be allowed; one denied
class blocks the whole payload, and `QUERY` never overrides a denied source. If
the settings row is missing, hosted knowledge is denied rather than assumed.

## How a decision is made

```mermaid
flowchart TD
    A["Payload for the bound model"] --> B{"Caller or indexing job<br/>still authorized?"}
    B -->|no| D["MODEL_PROCESSING_DENIED"]
    B -->|yes| C{"Every source still<br/>readable and ready?"}
    C -->|no| D
    C -->|yes| E{"Model execution"}
    E -->|LOCAL| OK["Send"]
    E -->|HOSTED| F{"Only QUERY?"}
    F -->|yes| OK
    F -->|no| G{"Switch on for every<br/>PERSONAL / APPLICATION<br/>class present?"}
    G -->|yes| OK
    G -->|no| D
```

The gateway makes the decision when it prepares the call and again under a
shared lock immediately before the request leaves, so a switch turned off or a role
removed in between stops the send. The processing policy grants nothing on its
own: current authority, live source access, readiness, a valid model binding,
destination checks, and replay protection all still apply.

## Which data goes where

| Call | Classes in the payload |
| --- | --- |
| Indexing: embedding a chunk, describing a picture | The source's class only (`PERSONAL` or `APPLICATION`) |
| Search: embedding the question | `QUERY`, plus the provenance of any memory or evidence that shaped it |
| Search: reranking candidates | `QUERY` and the classes of the candidate passages |
| Application answer | `QUERY` and the classes of the evidence |
| Assistant generation and summary | `QUERY`, the classes of the evidence and memory included, the classes of the live knowledge catalog when it is rendered, and the classes of any pre-retrieval hint sources |
| Assistant hint probe | `QUERY`, plus the classes of every live catalog source |
| Conversation title | `QUERY` only: the first question |
| Probe | Fixed synthetic input; no tenant data |

## Knowledge catalog and routing

The Assistant rebuilds a knowledge catalog for the current actor on every turn.
The catalog lists only active, embedding-ready documents that
`can_search_source` authorizes for the acting role, grouped into `personal` and
`app_<application_id>` scopes with a document count and a few sample titles. The
rendered catalog is part of the trusted instructions, so the gateway treats its
titles as derived content from every surfaced document.

Every Assistant generation includes the catalog's source references in its
processing context, even when the reply is a general question. A hosted `LLM`
therefore needs the switch for every `PERSONAL` and `APPLICATION` class named in
the catalog; otherwise the payload is denied and the turn can fall back only to
the question-only generation, without tools, history, or catalog. A local `LLM`
may receive the catalog for any source the caller may read.

When the model calls `search_knowledge`, each requested scope ID is validated
against the same live catalog. Unknown, empty, or unauthorized IDs fail closed
as a recoverable tool error listing the valid scopes. The resulting evidence
carries only sources the actor may read, and a later model payload includes
their classes together with the question. The catalog itself is never persisted
in conversation history.

### Pre-retrieval hints

When the catalog has a valid scope and `search_knowledge` is offered, the
Assistant embeds the cleaned question once before the first generation. That
probe carries the live catalog's source references, so its payload is classified
as `QUERY` plus every catalog source class. A hosted `EMBEDDING` therefore needs
the same switches as a catalog-bearing generation, even though the probe sends
no document text.

The probe then reads authorized, embedding-ready chunks in PostgreSQL and
returns metadata-only hints: scope, document and version IDs, sanitized title,
and cosine similarity. Chunk bodies stay in the database. The rendered hint
block joins the trusted instructions, and the hint sources join every
generation's processing context. A hint embedding failure degrades to no hints;
it does not bypass the generation policy.

The turn also caches the query embedding in memory. `search_knowledge` reuses it
only when every source in the current turn is a subset of the sources under
which the embedding was produced. A new source causes a fresh embedding with the
expanded context, so the gateway can evaluate the new class. Hints and the cache
are never persisted.

## What a denial does

A denial is an explicit outcome, never a silent change of model:

- **Indexing** with a hosted embedding or vision model and a disabled class
  waits as pending with `MODEL_PROCESSING_DENIED`. Staged text and the ledger
  are kept, and indexing resumes through the dispatcher when the class is
  enabled. A failed picture description does not block indexing.
- **Search** keeps the ranking that does not need the denied call; already
  indexed vectors stay searchable because ranking runs in PostgreSQL.
- **An application answer** returns `SEARCH_ONLY`: the authorized results
  without generated text.
- **The Assistant** with a hosted `LLM` and both switches off works in
  question-only mode: it sends a trusted instruction and the original question,
  with no tools, history, or evidence. When one switch is on and a later payload
  contains a denied class, the turn falls back once to that same question-only
  generation.

Disabling a switch never deletes documents, vectors, or conversation history,
and it does not make already-indexed content readable by anyone new. Sends
completed before the change cannot be recalled.

## Audit

A current platform operator (`role_operator`) changes the switches through AI Management.
Each change is recorded as `SET_PROCESSING_SETTINGS` with the old and new
values and the acting administrator, and the gateway's operation ledger shows
which revision each call used and how it ended.

## Example

An installation binds a hosted `LLM` and a local `EMBEDDING` model, with
`allow_hosted_personal` on and `allow_hosted_application` off.

- The local model embeds an engineer's personal notes, so indexing needs no
  switch. The maintenance manual, an application source, is indexed
  the same way.
- The engineer asks the Assistant about a note, and search finds only passages
  from the notes. The evidence is `PERSONAL`, the switch is on, and the hosted
  `LLM` answers with a citation.
- The engineer then asks about the maintenance manual. The evidence is
  `APPLICATION`, which is not allowed for the hosted model, so the gateway
  refuses that payload. The Assistant answers once from the question alone and
  makes no claim about the manual.
- A new conversation can still get a generated title from its first question,
  because a title request is `QUERY` only.

## What guarantees you get

- Without an explicit switch, no personal or application content reaches a
  hosted model.
- A mixed payload is allowed only when every class in it is allowed.
- A rendered knowledge catalog carries the classes of every source it names, so
  a denied class blocks that generation even when the question is general.
- Pre-retrieval hints contain only metadata; chunk body text is never part of a
  hint block, and a denied class blocks the hint probe before it runs.
- Content derived from a source carries that source's class into later calls.
- A policy change takes effect on the next send, including calls already in
  progress that have not yet left the process.
- Every switch change is audited with its old and new values.

## Limits

- The switches are installation-wide; they cannot differ per application, per
  person, or per model.
- `QUERY` text is sent to any bound hosted model without a switch. If typed
  questions must not leave the network, bind only local models.
- With a hosted `EMBEDDING` model and a disabled class, sources of that class
  are not indexed while the switch is off, so they are not searchable, even
  lexically.
- Completed external sends cannot be revoked.
- A hosted `LLM` can use the knowledge catalog only when every class named in
  it is allowed. With only one knowledge switch on, a catalog that also names
  the other class is denied for that generation; the turn can still fall back
  to question-only mode if the denial is recoverable.
- A hint probe with a hosted `EMBEDDING` model can be denied when a catalog
  source class is disabled, even though the probe sends only the question text.
  The turn continues without hints; the probe never overrides the switches.

## Related

- [AI models and providers](../../tasks/administer/ai-models.md#configure-a-model-in-workspace):
  set the switches.
- [Library and Assistant](../../tasks/use/library-and-assistant.md#privacy-and-limits):
  what users see.
- [RAG authorization: model-processing policy](../../reference/rag/authorization.md#model-processing-policy)
  and [model answers](../../reference/rag/answers.md).
- [Models and gateway](models-and-gateway.md) and
  [Assistant memory](assistant-memory.md).
- [ADR 0014](../../adr/0014-global-model-processing-policy.md).
