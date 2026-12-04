---
title: Assistant memory
description: How the Assistant uses tools and authorized conversation memory within a bounded working context.
diataxis: explanation
status: active
last_reviewed: 2026-12-03
---

# Assistant memory

The Assistant is a general-purpose Agent that can answer directly, ask for
clarification, or use tools. The runtime selects the LangChain tools available
for each turn and executes them through LangGraph `ToolNode`. Knowledge search
is the current built-in tool. Memory eligibility is evaluated separately from
tool availability.

Tools come from a registry. Each registration declares an availability
predicate over the current session, actor, and LLM binding, so the registry
decides only what the model is offered; execution still re-checks access and
the processing policy. Skills are prompt layers stored as `SKILL.md` with
validated YAML frontmatter (`name`, `trigger`, `requires_tools`). A skill is
appended only when its trigger matches the request and every required tool is
available. Skills cannot bypass harness authorization.

The Assistant keeps three kinds of conversation data:

- the **transcript**, the original messages, visible only to the conversation's
  owner
- the **working context**, what one model call actually receives, bounded by an
  installation-wide limit
- the **rolling summary**, a compact replacement for older turns that carries
  the provenance of everything it was made from.

## One turn

```mermaid
flowchart TD
    Q["Question"] --> C["Select tools and check memory eligibility"]
    C --> M["Generate with permitted context"]
    M -->|"Offered tool call, up to two"| T["ToolNode"]
    T -->|"Authorized observations"| M
    M -->|"Valid final answer"| A["ANSWERED"]
    M -->|"Execution failure"| U["UNAVAILABLE"]
    A --> F["Recheck access and store the turn"]
    U --> F
```

## The working context limit

The working context includes the current question, trusted instructions,
eligible memory, and the tool definitions and observations used by that model
call. Tool definitions consume space while the model can call those tools.
After the second tool call, the model can still synthesize an answer from
authorized observations. The Assistant packs complete messages and passages so
each retains its meaning and provenance. It also removes whole turns when the
limit is tight, so an `AIMessage` tool call is never separated from its
`ToolMessage` result. See the
[context settings](../../tasks/administer/ai-models.md#assistant-working-context)
and [packing rules](../../reference/rag/answers.md).

## Remembered tool results

A completed tool result can be reused in a later turn. Small results are stored
verbatim; large results are stored as a compact stub that records the tool call,
its normalized arguments, a short summary of the retrieved items, and source
references. The size limit is the installation setting
`tool_inline_result_max_bytes` (default 1,024 bytes). During the turn that calls
the tool, the model still receives the full observation; the stub only affects
later turns. A read-only knowledge search can also reuse an exact-match entry
from the metadata-only tool-call ledger; the runtime rechecks current access,
the active document version, embedding readiness, and every citation before
using it, and falls back to a live search on any miss.

## Rolling summaries

As the conversation approaches the context limit, the Assistant can fold older
eligible turns into a rolling summary. This leaves room for recent turns and
tool results. The checkpoint records which turns it covers and which sources
contributed to it. The owner still sees the original transcript. Compaction is
scheduled after the turn is persisted and runs in the background under a
per-conversation lock with a compare-and-set on the summary cursor; the next
turn still fits its context synchronously, so a summary that is not ready cannot
exceed the working limit. The
[conversation memory contract](../../reference/rag/native-metadata.md#assistant-conversation-memory)
defines the checkpoint and the eligibility checks for current and historical
replies.

## Provenance and re-authorization

Every remembered turn and every summary records which document versions it
drew on. A turn's provenance also includes the sources attached to its
persisted tool results. Before the Assistant reuses memory, it checks each item
against the caller's current access and the source's readiness:

- a remembered turn whose sources are no longer readable is skipped **as a
  whole**, including its tool results;
- a summary with any unreadable source is dropped **as a whole**, because its
  text cannot be split back into what came from where.

Memory also carries its provenance forward. A search the model asks for after
reading memory, the summary written from it, and the final generation all carry
the classes of those sources, so the [processing policy](data-processing.md)
applies to memory exactly as to fresh evidence.

## Grounded answers and citations

The model composes a nonempty answer and can cite evidence it received during
final generation. The backend records the execution outcome. A clarification
or a limitation is an `ANSWERED` turn, including when a tool finds no matching
passage. Internal claims still require current evidence. Each citation preview
checks current access. The [answer contract](../../reference/rag/answers.md)
defines the model format and citation filtering.

## Outcomes

An execution failure returns `UNAVAILABLE` with a reason. An applicable
processing denial can lead to an isolated attempt using only trusted
instructions and the caller's original question. Access changes can withhold
the response during persistence or replay. The
[conversation API](../../reference/api/capability-routes.md#owner-conversations)
defines replay behavior and historical response compatibility.

## Generated titles

A new conversation starts with a default title, **Private conversation** or
its Vietnamese form **Cuộc trò chuyện riêng**. After the first eligible answered turn, the Assistant asks the same `LLM` revision, in the
background, for a title from the first question in that question's language.
The title is accepted only if it is one plain line of at most 60 characters with
no markup and no email addresses, long numbers, identifiers, or links, and only while the conversation still has
its default title. Otherwise the default stays.

## Example

A planner asks, "Which suppliers in the approved list deliver bearings?" The
Assistant searches, cites the approved-supplier list (an application source)
and answers the question. Ten turns later the conversation nears the limit, and
the first turns are folded into a summary that records the supplier list as a
source.

The planner then loses the application role that grants the supplier list. On
the next turn, the summary is dropped as a whole and the remembered turns that
used the list are skipped. The Assistant can no longer recall what the list
said, and the old citation opens as "not found". The transcript still shows the
earlier messages to their owner.

## What guarantees you get

- Conversations and transcripts are owner-only; the platform operator does not gain
  access to them.
- Memory is reused only while every source behind it is still readable;
  derived text never outlives the access it came from.
- Internal claims require current evidence. Memory retains source provenance even when the reply omits citations.
- The question and the trusted instructions always reach the model intact, or
  the turn ends with an explicit `MODEL_INPUT_TOO_LARGE`.
- A model call that may have been sent is not repeated; the turn ends as
  `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN`.

## Limits

- The summary is lossy; the Assistant has no tool to recall turns outside its
  working context.
- A reused tool result is verbatim up to `tool_inline_result_max_bytes` and a
  compact stub above it; the original turn always saw the full observation.
- With a hosted `LLM` and both hosted knowledge switches off or the settings row
  missing, the Assistant sends only trusted instructions and the original question.
- One turn holds a 200-second lease across all its model calls. The tool-call
  and graph-recursion ceilings, the retrieval result limit, and the compaction
  trigger and target ratios are installation settings. A question is limited
  to 3,000 characters.
- Each conversation runs one turn at a time; a second request while a turn is
  running is refused.
- Deleting a conversation removes it from its owner's view and clears its
  summary; the stored messages stay in the database.

## Related

- [Library and Assistant](../../tasks/use/library-and-assistant.md#ask-the-assistant):
  using the Assistant.
- [AI models: Assistant working context](../../tasks/administer/ai-models.md#assistant-working-context):
  set the limit.
- [Model answers and Assistant](../../reference/rag/answers.md),
  [conversation memory](../../reference/rag/native-metadata.md#assistant-conversation-memory),
  and [Assistant source selection](../../reference/rag/authorization.md#assistant-source-selection-and-historical-transcripts).
- [Owner conversations API](../../reference/api/capability-routes.md#owner-conversations).
- [Knowledge sources](knowledge-sources.md) and
  [Data processing](data-processing.md).
