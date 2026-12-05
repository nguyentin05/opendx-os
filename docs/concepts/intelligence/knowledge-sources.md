---
title: Knowledge sources
description: "Where knowledge comes from, how a source is indexed and searched, and who may read it: application knowledge and the personal library."
diataxis: explanation
status: active
last_reviewed: 2026-12-04
---

# Knowledge sources

A knowledge source is one document the Assistant and application answers can
draw on. There are two kinds, and they share one indexing and search service
while keeping separate authority:

- **Application knowledge** is uploaded at runtime, in Workspace, by a person
  who holds one of the application's manage roles. It belongs to the
  application, not to the uploader. The manifest's `spec.knowledge.application`
  policy names who may manage documents and the ceiling of roles that may read
  them ([ADR 0015](../../adr/0015-runtime-application-knowledge-policy.md)).
- **Personal knowledge** is a private library owned by one person. An
  application can enable the library with its `personalLibrary` switch, but the
  application never reads the content: only the owner does.

Either way, a source becomes searchable only after it has been scanned, parsed,
chunked, and completely embedded, and every search rechecks the caller's current
access.

## How a source becomes searchable

```mermaid
flowchart LR
    A["App upload or<br/>personal upload"] --> B["Admission<br/>ClamAV, size,<br/>media type, SHA-256"]
    B --> C["Register<br/>document, version, job"]
    C --> D["Job queue<br/>waits for model and policy"]
    D --> E["Worker parses<br/>Docling, OCR"]
    E --> F["Chunk<br/>text + provenance"]
    F --> G["Stage all chunks"]
    G --> H["Embed in batches of 8<br/>resumable"]
    H --> I["READY for the active<br/>embedding revision"]
    I --> J["Search<br/>lexical + vector"]
    J --> K["Answer with citation"]
```

### Registration

Both kinds start as an upload of a PDF or Markdown file, up to 20 MiB, to the
Core File Service, which quarantines it and has ClamAV scan it:

- An application document is uploaded by a caller with a current manage role.
  The file is stored as `APP_KNOWLEDGE`, never usable as a record attachment.
  When it is clean, the manager registers it with its reading mode and roles.
  Uploads are off until the installation sets
  `RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true`.
- A personal document is an owner-only upload. It requires a current role in a
  Ready application whose library is enabled. Once the file is clean, Workspace
  registers it with `cap-ai`.

A file the scan rejected or has not finished scanning cannot be registered. The
[knowledge contract](../../reference/rag/knowledge-contract.md) defines the
manifest policy and file admission. [Files](../building-blocks/files.md) explains quarantine and
scanning.

Registration writes the document, its version, and an ingestion job in one
transaction. Each document has one desired version and at most one active
version. Deleting a document removes it from search at once. To replace a
document, a manager deletes it and then uploads the new file.

### Parsing and chunking

The worker reads the original through a delegation bound to its current job,
checks size and SHA-256 again, and parses it with Docling. Markdown and PDF are
the supported formats. PDFs go through layout analysis with pinned offline
assets, table structure recognition, and English and Vietnamese OCR with
Tesseract, so scanned pages become text. Docling
never fetches remote images or services.

Each text item or table becomes one or more chunks of at most 1,800
characters. A chunk keeps its provenance: the section headings above it, the
Docling element it came from, and its page numbers. That provenance is what a
citation later shows.

When a `VLM` model is bound, indexing also describes up to four figures of the
document and adds each description as a figure chunk. A failed description
does not stop indexing; the version stays searchable and records the warning.

### Mandatory, resumable embedding

Every chunk must have a vector from the active `EMBEDDING` revision before the
version is searchable ([ADR 0013](../../adr/0013-mandatory-embedding.md)). The
worker stages all chunks first, then embeds them in batches of eight and
commits each batch. After a 45-second slice it yields and resumes later from
the committed vectors, so a long document does not hold the worker.

Indexing waits instead of failing when the environment is not ready:

- With no `EMBEDDING` model bound, or with a hosted model and the source's class
  disabled, the job stays pending (`MODEL_UNAVAILABLE` or
  `MODEL_PROCESSING_DENIED`) and resumes on its own when that changes.
- When the embedding revision changes, versions indexed with the old revision
  leave live search immediately and are re-embedded from their saved text.
- A batch whose call may have reached the provider is never sent again. The job
  fails with `MODEL_CALL_UNCERTAIN` until an authorized user confirms a new
  attempt; vectors already committed are kept.

The [metadata and jobs reference](../../reference/rag/native-metadata.md)
describes leases, attempts, and finalization.

### Catalog metadata

When a version becomes READY, the service may also derive search metadata: a
short summary and a few topics for the Assistant's routing catalog. The call is
bounded to the title, headings, and leading text, follows the same
model-processing policy as indexing, and never delays readiness. A denied or
failed call leaves the version searchable and records `SKIPPED` or `FAILED`; a
later ingestion or rebuild may try again when policy allows it.

## How search works

Ranking runs inside PostgreSQL over the sources the caller may read now and
whose index is complete for the active embedding revision.

- **Lexical** ranking uses PostgreSQL full-text search over each chunk.
- **Vector** ranking embeds the question and orders compatible chunks by cosine
  distance with pgvector.
- Reciprocal rank fusion merges the two candidate lists.
- When a `RERANKER` model is bound, it reorders the merged candidates.
- Before search returns, it checks every result again against the caller's
  current role and source access.

A caller can ask for `LEXICAL` retrieval, which sends no model call, or the
default `HYBRID`. If the query embedding or the reranker is unavailable during
a plain search, results fall back to the ranking that is still available. A
scope narrows the search to the personal library, to one application, or to
all readable sources.

## Who may read what

Every source has an authorization mode:

| Mode | Who may read |
| --- | --- |
| Personal | Only the owner, while they still qualify for the library |
| `ROLE` | Callers whose current application role is among the source's allowed roles |
| `RESTRICTED` | Callers with an allowed role **and** a named-user grant for the document's current access |

Authority comes from Core at request time: the account must be active and hold the
role, and the application must be Ready. A token claim never grants access, and
the platform operator (`role_operator`) does not bypass personal ownership.
Permission to manage documents and grants does not include permission to read,
and uploading a document gives the uploader no extra access. Where the existence of a record is itself
sensitive, a denial looks like "not found". The
[RAG authorization reference](../../reference/rag/authorization.md) lists the
exact rules.

## Example

An employee in the maintenance team uploads `pump-overhaul.pdf` to their
library, a 40-page scanned manual.

1. The File Service stores the original as owner-only, and ClamAV scans it.
   Workspace registers it once it is clean; the library shows it as pending.
2. The worker OCRs the pages, stages 120 chunks, and tags each chunk with
   its section and page. It embeds them in batches of eight; the library shows
   progress until the version is ready.
3. The employee searches "impeller clearance". Lexical and vector ranking both
   find the chunk from page 17, and the result links to a citation preview.
4. A colleague in the same team searches the same words. The document is
   private to its owner, so it is not among the colleague's sources and does
   not appear in the results, not even as a hidden count. Opening the owner's
   citation link directly answers "not found".

If a maintenance manager had uploaded the manual to the maintenance
application's library as a `ROLE` document for its technician role instead,
both colleagues would see it while they hold that role, and neither would once
the role is removed.

## What guarantees you get

- The worker parses content only after scanning and checksum verification, and
  it parses only the immutable original.
- A version is searchable only when every chunk has a vector from the active
  embedding revision; there is no partly indexed state in search.
- Search and citations recheck current access and readiness before returning
  content, so a revoked role or a withdrawn application takes effect on the
  next request.
- Personal content is readable only by its owner; the application that enables
  the library never reads it.
- Indexing resumes from committed work, and an uncertain model call is never
  repeated without an explicit confirmation.

## Limits

- The supported formats are Markdown and PDF. OCR recognizes English and
  Vietnamese.
- Each input is limited to 20 MiB, each PDF to 100 pages, and each document to
  512 chunks; a larger document fails to index.
- The `VLM` describes at most four figures per document.
- Catalog topics and the derived summaries behind them are best-effort; a
  version stays searchable when they are skipped or failed.
- Full-text search uses the language-neutral `simple` configuration: it matches
  words as written, without stemming.
- Vector search compares the question with every compatible chunk of the
  eligible sources; there is no approximate nearest-neighbour index, so its
  cost grows with the indexed volume.
- Embedding dimensions range from 1 to 4,096.
- Without a bound `EMBEDDING` model, nothing is searchable, including lexical
  search.
- Deleting a library entry removes it from new search and citations; the File
  Service keeps the protected original.

## Related

- [Intelligence overview](index.md)
- [Library and Assistant](../../tasks/use/library-and-assistant.md): upload,
  search, retry, and delete.
- [Application knowledge](../../tasks/administer/application-knowledge.md):
  declare the policy, upload documents, and upgrade from package knowledge.
- [AI models and providers](../../tasks/administer/ai-models.md): bind the
  `EMBEDDING`, `VLM`, and `RERANKER` slots; retry failed application indexing.
- [Knowledge contract](../../reference/rag/knowledge-contract.md),
  [metadata and jobs](../../reference/rag/native-metadata.md),
  [Knowledge API](../../reference/rag/api.md), and
  [RAG authorization](../../reference/rag/authorization.md).
- [Data processing](data-processing.md): when a hosted embedding model may
  receive a source.
