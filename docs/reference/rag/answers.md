---
title: Model answers
description: The optional answer gateway, citations, and hosted-processing rules.
diataxis: reference
status: active
last_reviewed: 2026-12-06
---

# Model answers and Assistant

Application answers use the requested fixed scope and current evidence.
When generation is unavailable, Workspace can still show authorized
retrieval results. The Assistant can answer general questions, ask for
clarification or use its available tools. Internal claims
require evidence supplied to the current generation, and only citations
from that evidence can appear in the answer.

Before running the Assistant, the service selects the turn's available
LangChain tools for the current actor and processing policy. The same
collection supplies the provider schemas, the allowed tool names and the
harness execution path. Each tool owns its argument validation and usage
description. The harness executes the valid calls emitted in one assistant
message sequentially in one graph step, up to the remaining
`max_tool_calls_per_turn`; calls beyond that budget are not executed.
Independent calls therefore cost one decision call and one synthesis call,
while a call whose arguments depend on an earlier result waits for the next
step. Each executed call is paired 1:1 with its result. The final generation
after the last allowed call can still use authorized results and memory with no
tool schemas attached. The knowledge tool returns model-visible JSON plus a
trusted server-side artifact containing source references and optional citation
evidence; only the JSON content is paired into the provider conversation, and
artifacts never enter model input. The harness collects a successful, matching
tool result into its bounded observations. Packed items contribute new sources
and citation IDs. Sources already used in the turn stay in its provenance when
the corresponding observations are no longer packed.

Before each generation, the runtime rebuilds a live knowledge catalog for the
current actor. A document enters only when it has an active version,
`cap_ai.can_search_source` authorizes the caller and acting role for that
document and version, and `cap_ai.embedding_ready` accepts the active version.
The catalog groups documents into scopes: `personal` for the caller's personal
library and `app_<application_id>` for an application. It reports each scope's
document count and its top sanitized topics within a bounded rendered catalog,
and carries one source reference per surfaced document. A scope with extracted
topics renders only its label, document count, and topics, for example
`- personal (12 docs): payroll, leave, policy`. A scope whose documents have no
topics yet, such as versions still `PENDING` or policy-`SKIPPED`, falls back to
up to three quoted sanitized titles instead of staying blind, for example
`- app_hr (4 docs): "Leave policy.pdf"; "Handbook.docx"; "Travel.pdf"`. The
rendered catalog is untrusted metadata inside the trusted instructions. Its
source references join the processing context of every Assistant generation,
but the catalog itself is never written to `cap_ai.messages`.

The catalog reports each scope's authorized document count and its
frequency-ranked topics. Those fields are derived when a document becomes
READY: a bounded LLM call reads only the title, section headings, and the
leading 2,500 characters of the version, then asks for three or four concise
keyword topics in the document's own language and stores a 300-character
summary and at most six topics on the document version. The summary is stored
but is not shown in the rendered catalog, so a document title and therefore its
filename stays out of the prompt once topics exist. The call is policy-checked
and fenced on the version and its embedding revision; a denial records
`SKIPPED` and a failure records `FAILED` without affecting readiness. The
catalog aggregates only rows the current actor may read, makes no model call of
its own, and caps topics and rendered characters with
`ai_kb_catalog_max_topics_per_source` and `ai_kb_catalog_max_chars`.

When the catalog is present, the trusted instructions tell the model to call
`search_knowledge` for a request that relates to a catalog topic, even when the
model already knows a general answer. The tool accepts one or more scope IDs
from the live catalog. Empty, unknown, or unauthorized IDs fail closed as a
recoverable `TOOL_EXECUTION_ERROR` that lists the exact scopes valid for the
turn; the runtime never trusts an actor or role supplied by the model. A result
labels every passage with its scope ID and document title. An empty result names
the scopes searched and the authorized scopes not yet tried, so the model can
retry before answering from general knowledge. The REST `/search` and
`/answers` endpoints keep their fixed `Scope` shape (`ALL`, `PERSONAL`, or
`APP`).

A read-only knowledge search can reuse an exact-match entry from the tool-call
ledger. The harness rechecks current `can_read`, the active document version,
embedding readiness, and every citation before rehydrating the items; any
failed check falls back to a live search. Reused items carry their sources into
the same processing policy as fresh evidence. The harness never reuses failed
or expired entries, and the ledger stores metadata and references, never raw
chunks. The knowledge tool uses ledger version `2`: its normalized arguments
are the query, the sorted unique scope IDs, and the current retrieval limit, so
scope order and duplicates resolve to one entry.

A recoverable tool argument or execution error is returned to the model as a
structured `TOOL_EXECUTION_ERROR` tool result and counts toward the call limit,
so the model can correct its arguments or answer safely. Fatal model, policy,
authorization, pairing, and recursion errors still end the turn as
`UNAVAILABLE`. When the turn completes, each observation is persisted for later
turns: verbatim up to `tool_inline_result_max_bytes`, or as a compact stub above
that limit. A persisted exchange carries its tool call ID, tool name, arguments,
source IDs, the error marker, and a result summary, and loading reconstructs the
tool call together with its result. Tool exchanges are attached to the turn even
when a later model step fails, unless an authorization change withholds the
response. Compaction runs in the background after the turn is persisted, under a
per-conversation lock and a compare-and-set on the summary cursor; synchronous
context fitting still bounds the next turn if the background summary is not
ready.

Tools are offered through a registry. Each registration declares its own
availability predicate over the current session, actor, and LLM binding;
appearing in the registry only decides what the model is offered. Execution
still re-checks actor access, source readiness, and the processing policy inside
the harness. Skills are guidance layers discovered from validated `SKILL.md`
frontmatter. A skill is appended to the trusted instructions only when its
trigger matches the current request and every tool it requires is offered for
this session. Skills never bypass harness authorization or processing policy.

Conversation memory eligibility is evaluated separately from tool selection.
Under the current policy, both memory and the knowledge tool are available to
a local LLM, or to a hosted LLM when either hosted knowledge switch is on.
Every payload still passes the
[processing policy](authorization.md#model-processing-policy).
With both switches off or the policy row missing for hosted execution, the
Assistant sends only a trusted instruction and the original question.

For a final reply, the model writes clean Markdown directly; there is no outer
JSON wrapper. To cite a passage inline, the model writes a standard Markdown
link `[short label](#cite-<citation_id>)`, using the section heading or
document title as the label and the exact `citation_id` from the tool result.
The trusted instructions forbid raw UUIDs as visible text, a prose
`Citations: ...` block, and a trailing `Nguồn tham khảo` or `References` list in
the reply. Workspace renders a matched inline link as a clickable chip that
opens the citation preview and, once at least one inline link matches a
citation stored with the turn, hides the bottom reference list; legacy turns
without inline links keep that list, deduplicated by document title. A link
whose ID is not in the turn's citations renders as plain text.

The runtime reads `#cite-<uuid>` links from non-code text in the answer, ignores
fenced code blocks and inline code, deduplicates the IDs, and keeps only IDs in
evidence supplied to the final generation. A legacy
`{"answer": ..., "citation_ids": [...]}` payload is still unwrapped for
backward compatibility, but a plain Markdown reply never needs one. Citation
handling is fail-open: a missing, unknown, or mismatched inline link never
fails the turn, and the stored `answer` is never rewritten or stripped. A valid
answer can have no citations and can explain a limitation or ask a clarifying
question, including after an empty tool result. The runtime records valid
completed replies as `ANSWERED`. It records execution failures as `UNAVAILABLE`
with a reason, including empty or malformed final outputs and invalid tool
calls. Trusted provenance covers the source material used during the turn
independently of which citations the model selects. Each stored citation
carries its `id`, `title`, `snippet`, `url`, and provenance `section_path`.

A known processing denial can lead to one isolated generation under a separate
operation key. It receives only a trusted instruction and the original question
and uses the same final reply format. It has no tools, conversation history,
rewritten query or retrieved evidence. If tool results contain items and none
can fit the working context, the turn returns `UNAVAILABLE` with
`MODEL_INPUT_TOO_LARGE`. A possibly sent model call with an uncertain outcome
ends the turn without further model sends.

Within the [working context limit](../../tasks/administer/ai-models.md#assistant-working-context),
the Assistant reuses an authorized rolling summary and recent complete
turns. It can compact an oldest prefix of eligible completed turns at
most once per turn. Compaction begins at 80% of either input limit and
targets 50% when feasible. History and evidence are packed in complete
units. Turns are read in sequence order; the saved `content` decides whether a
turn has an answer, and a failed turn appears as a safe placeholder. History
fitting removes whole turns, so a tool call and its result are never split.
The tool-call ceiling, graph recursion ceiling, retrieval result limit, and
compaction trigger and target ratios are installation settings.
Answer context fitting includes the tool schemas offered for that
generation. The compaction call itself has no tools. The current question and
trusted instructions stay intact. If
the required payload cannot fit, the turn returns `UNAVAILABLE` with
`MODEL_INPUT_TOO_LARGE`. The lossy summary supports follow-ups and
carries its input provenance. The Assistant has no tool to recall turns
outside its working context. See [conversation memory](native-metadata.md#assistant-conversation-memory).

The runtime sends model data only through the audited Model Gateway.
Generation, embedding, vision, and reranking each have an independent
slot and processing decision. Both lexical and hybrid retrieval require
a complete current embedding index. Fixed-scope application answers can
return `SEARCH_ONLY` with authorized ready evidence. See the
[Assistant turn response](../api/capability-routes.md#owner-conversations)
and [Model Gateway](api.md#model-gateway).
