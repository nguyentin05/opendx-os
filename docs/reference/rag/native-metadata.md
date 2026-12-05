---
title: Native knowledge metadata and jobs
description: cap-ai metadata ownership, jobs, leases, delegations, and migration.
diataxis: reference
status: active
last_reviewed: 2026-12-04
---

# Knowledge metadata and jobs

Alembic owns the `cap_ai` schema. Core owns users, roles, applications,
file originals, and its own migration ledger. Each AI document references an
immutable Core file. Application documents store an ACL and access epoch.
Personal documents store an owner. Versions identify verified bytes. Grants
bind a named user to the access epoch and current app policy generation. A document has one desired version and at most one active
version.

Registration writes the document, version, and job in one transaction. The
dispatcher queues eligible current sources and polls every two seconds. A
missing or disabled model or a processing denial keeps a job pending
without consuming a broker or processing attempt. The dispatcher recovers
expired leases and undispatched jobs with bounded retries.

The worker stages every text chunk and its provenance in one transaction,
then persists embeddings in stable batches of eight. It yields after a
45-second embedding slice and resumes from committed vectors. Each write
checks the lease, desired version, live source, and target revision. A
known-unsent failure backs off and uses a new attempt. When the ledger
records a possible send or a success and the batch is missing, indexing
fails with `MODEL_CALL_UNCERTAIN` until an authorized user explicitly
accepts a new attempt.

Finalization sets the job and version to `READY` and activates the version
in the same transaction. Search and citations require a positive
`chunk_count`, exactly that many contiguous chunk ordinals, and a
published `indexed_embedding_revision` equal to the current enabled
embedding revision. Every vector must match that revision and dimension.
A revision switch immediately hides incompatible indexes from all live
retrieval. The dispatcher requeues current desired versions and reuses
their staged text. Disabling the slot pauses dispatch. Reenabling the same
revision can restore compatible published versions immediately.

## Knowledge catalog for routing

The Assistant derives a routing catalog from `cap_ai.documents` for each turn.
A document is included only when its active version exists,
`cap_ai.can_search_source` authorizes the current actor and acting role for
that document and version, and `cap_ai.embedding_ready` accepts the active
version. The catalog ID is `personal` for an owned document and
`app_<application_id>` for an application document. Documents are grouped by
scope with an exact authorized count and topics ranked by frequency; a rendered
catalog is capped by `ai_kb_catalog_max_chars` (default 1200 characters). A
scope that has extracted topics renders only its label, count, and top topics,
for example `- personal (12 docs): payroll, leave, policy`, so document titles
and filenames stay out of the prompt. A scope whose documents have no topics
yet, such as `PENDING` or policy-`SKIPPED` versions, falls back to up to three
quoted sanitized titles, for example
`- app_hr (4 docs): "Leave policy.pdf"; "Handbook.docx"; "Travel.pdf"`. The
catalog also carries one `SourceRef` per surfaced document.

The catalog is prompt metadata, not a new table. It is rebuilt on every turn
and never stored in `cap_ai.messages`. A later grant, role removal, version
activation, or embedding-revision switch changes the next catalog without
migrating data. Because the rendered catalog is derived from the surfaced
documents, whether as topics or as titles, the Assistant adds the catalog's
source references to each generation's processing context. Only passages
returned by a tool contribute persisted turn provenance; catalog metadata does
not.

### Ingest metadata

Revision `0020` adds `summary`, `topics`, `metadata_status`, and
`metadata_updated_at` to `cap_ai.document_versions`. The columns are derived from
an immutable version and are never required for search. After the worker
finalizes a READY version, it builds a bounded excerpt from the title, section
headings, and leading 2,500 characters of the staged chunks, and asks the bound
`LLM` for one JSON object with a summary and three or four concise keyword
topics in the document's own language. The call uses the document
uploader's identity with `can_read` on the version and the normal model
processing policy; no new model purpose is added. Invalid output records
`FAILED`; a processing denial records `SKIPPED`; neither raises. The uploader
identity must currently be able to read the version. An uploader who cannot read
it, for example a manager who uploaded for a role they do not hold, leaves the
metadata `SKIPPED` rather than deriving content the uploader may not read.

The write is one conditional `UPDATE` fenced on the version ID, `status='READY'`,
and the `indexed_embedding_revision` the excerpt was generated for. A version
that a rebuild reset, or that was re-indexed to another revision, makes the
write a no-op. The worker role receives `UPDATE` on the four metadata columns
and `EXECUTE` on `cap_ai.source_uploader`; the API role keeps `SELECT` and may
also write the same columns. There is no backfill and no standalone metadata
job: existing versions stay `PENDING` until an ingestion or rebuild finalizes
them again.

Alembic revision `0008` preserves the originals, document/version IDs,
grants, messages, chunks, and model ledger. It keeps complete compatible
legacy indexes published, and queues current desired legacy READY
versions with missing or incompatible vectors. Existing failed jobs
require an authorized retry. Revision `0015` cuts over to Core files for all
originals after [scoped cleanup](../../tasks/administer/application-knowledge.md#upgrade-from-package-knowledge).

Alembic revision `0009` replaces the per-app/per-purpose policy table with
the constrained `cap_ai.processing_settings` singleton and preserves every
other table. Upgrade starts both hosted knowledge switches disabled; a
missing singleton denies hosted knowledge. The dispatcher treats a disabled
class the same way it treats a missing model: the job waits with
`MODEL_PROCESSING_DENIED`, keeps its staged text and ledger, and resumes
when the class is enabled. Disabling hosted knowledge never deletes
documents, vectors, or history and does not bypass the current READ and
readiness checks. See [ADR 0014](../../adr/0014-global-model-processing-policy.md).

## Assistant conversation memory

`cap_ai.messages` keeps the original transcript. A turn is a user row and the
assistant row at the next sequence. The assistant row stores the answer in
`content`, the recorded outcome in `response`, its provenance in `sources`, and
completed tool exchanges in `tool_exchanges`. A rolling checkpoint in
`cap_ai.conversations` stores `summary`, the union of input provenance
in `summary_sources`, and `summarized_through_seq`. This cursor starts
at zero and ends on a completed assistant message when compaction
succeeds. It marks prefix coverage. Ineligible turns within that prefix
may have been omitted. The runtime scans a bounded number of turns
after the cursor and can omit older history from the working context.

The runtime reads turns strictly by ascending `seq`. Assistant `content` is the
source of truth: `status` and legacy `response.mode` do not decide whether a
turn has an answer. A failed turn with no answer text is represented by a safe
placeholder such as `[không có câu trả lời: MODEL_INPUT_TOO_LARGE]`, which keeps
continuity for later turns. The recorded `status` remains available to the
transcript, operations, leases, and concurrency control.

Memory and compaction accept complete turns with readable server-recorded
provenance. A turn can supply no source references when it used no
source-derived content. A grounded reply requires nonempty readable provenance.
Provenance is the union of the assistant row's `sources` and the `source_ids` of
every persisted tool exchange. A turn with any unreadable source is excluded as
a whole, while the owner's transcript remains visible.

Each completed tool exchange is persisted in one of two forms. A result at or
below `tool_inline_result_max_bytes` (default 1024, range 128 through 65536), or
one marked as an error, is stored verbatim as `inline`; loading reconstructs the
original `AIMessage(tool_calls)` and `ToolMessage` pair. A larger result is
stored as a compact stub with the tool call ID, tool name, normalized
arguments, a short item/title summary, representative result references, its
source IDs, and a nullable `ledger_id` reserved for a later tool-call ledger.
The active turn always receives the full observation so the model can synthesize
from it; only cross-turn history uses the compact stub. Loading always emits a
tool call together with its result, and context fitting removes whole turns, so
a tool call is never separated from its result. A recoverable tool error is
persisted as an inline exchange with `is_error` set, and exchanges recorded
before a later model failure stay attached to the `UNAVAILABLE` turn.

Revision `0019` adds `cap_ai.tool_calls`, a metadata-only ledger for read-only
tool reuse. A row stores the conversation, tool call ID, tool name and version,
normalized arguments, a SHA-256 argument hash, structured result references,
source IDs, status, and a TTL; it never stores raw chunk content. The composite
index on `(conversation_id, tool_name, args_hash, tool_version, expires_at)`
keeps reuse isolated by conversation. The API receives only `SELECT`, `INSERT`,
and `UPDATE (turn_seq)`. Exact-match reuse rechecks current access, the active
document version, embedding readiness, and every citation before rehydrating
items; any miss falls back to a live search.

The runtime saves a validated, space-saving summary and its provenance
and cursor in one transaction. The write checks current owner and
actor authority, source readiness and READ, the active turn's lease, and
the expected previous cursor. The model call runs outside that write
transaction. A failed checkpoint keeps the prior memory, and deleting
a conversation clears all three memory fields.

Revision `0011` clears legacy excerpt summaries and initializes the
cursor and the `cap_ai.assistant_settings` singleton. The migration
preserves original messages, their IDs and provenance, and the model
operation ledger. Revision `0012` adds an API-only helper to lock and
validate current reader roles when saving a checkpoint. Revision `0016` adds
`tool_exchanges` and the inline-result threshold; it preserves existing
transcript rows. Revision `0017` adds the validated agent limits (tool calls
per turn, graph recursion, tool retrieval, and compaction trigger and target
ratios) to the same singleton and grants only their columns to the API.
Revision `0018` enforces
`recursion_limit >= 2 * max_tool_calls_per_turn + 2`, the compatibility bound
for the sequential single-tool loop. Revision `0019` adds the metadata-only
`cap_ai.tool_calls` ledger described above. The `search_knowledge` tool uses
ledger version `2`; its normalized arguments are the query, the sorted unique
scope IDs, and the current retrieval limit, so argument order and duplicate
scopes resolve to one cache entry.

## Contextual index profile

Revision `0013` adds an internal index profile; revision `0014` publishes the
figure-aware representation. A version's derived rows record what
representation produced them: `document_versions.index_profile` is nullable,
`document_versions.figure_status` holds a bounded optional-caption warning,
and each `document_chunks` row stores `index_text` (the text an embedding
model sees), `chunk_type` (`TEXT`, `TABLE` or `FIGURE`), the exact lexical
fields (`lexical_title`, `lexical_headings`, `lexical_body`) and folded copies
of them (`folded_title`, `folded_headings`, `folded_body`).
Two generated weighted indexes cover the lexical and folded fields
(`search_weighted`, `folded_search`, weights A/B/C for title, headings and
body); the original `search_vector` column is unchanged.

`cap_ai.current_index_profile()` returns the internal profile name
(`contextual-v2-figures`). It is a database helper, not a registry table and
the existing index retains its public registration profile `standard-text-v1`. Staging writes
`index_text` and the lexical fields, and publishes `chunk_count` with the
current profile in one transaction. The worker embeds `index_text`, falling
back to `body` for rows staged before this revision.

An optional figure caption is a derived `FIGURE` chunk, never verbatim source
text. It carries the figure's element id, section path and pages, and its
captions are split under the same bounds as parser output. The parser collects
at most four figures, each a bounded PNG. A figure call that is denied,
uncertain or cut off before completion leaves the text and table chunks
searchable and records one bounded `figure_status` value on the version; the
job reports `FIGURE_PARTIAL` or `MODEL_CALL_UNCERTAIN`. A recorded figure
operation is not replayed, and the profile in `figure_operation_key` keeps an
older representation's keys distinct.

Search, citations and Assistant memory reuse require the current profile in
addition to every earlier readiness check (READY status, chunk count,
complete compatible vectors, enabled provider and slot). Rows derived by an
older profile keep their existing `index_profile` (or NULL) and are therefore
not searchable. A partially staged version from an older profile keeps its
staged chunks and is not re-staged automatically, so it stays unavailable too:
staging a profile is all-or-nothing.
The upgrade deletes nothing: it preserves originals, document, and version
IDs, grants, chunk bodies and provenance, the model registry, the operation
ledger, and conversations. An installation that is not explicitly rebuilt
keeps those legacy indexes unavailable; the development-only procedure is
[Rebuild the derived index](../../tasks/administer/ai-models.md#rebuild-the-derived-index-development-only).
