---
title: Assistant memory
description: "How the Assistant keeps a working context within a limit, compacts older turns into a rolling summary with provenance, and grounds answers in cited evidence."
diataxis: explanation
status: active
last_reviewed: 2026-11-30
---

# Assistant memory

The Assistant is a conversational helper that can answer general questions and
search the knowledge the caller may read. To follow up on earlier turns it
needs memory, and memory is where access rules are easiest to lose: a summary
written while you could read a document must not outlive your access to it. The
Assistant therefore keeps three things apart:

- the **transcript**, the original messages, visible only to the conversation's
  owner;
- the **working context**, what one model call actually receives, bounded by an
  installation-wide limit;
- the **rolling summary**, a compact replacement for older turns that carries
  the provenance of everything it was made from.

## One turn

```mermaid
flowchart TD
    Q["Question<br/>(Idempotency-Key)"] --> L["Load memory<br/>summary + newest turns"]
    L --> V{"Every source in a<br/>memory item still readable?"}
    V -->|"no: drop that item"| L2["Usable memory"]
    V -->|yes| L2
    L2 --> P{"Over 80% of the<br/>working context?"}
    P -->|yes, once per turn| S["Compact oldest turns<br/>into the summary"]
    P -->|no| M
    S --> M["Model call"]
    M -->|tool call, at most 2| K["search_knowledge<br/>current READ only"]
    K --> M
    M --> A{"Final answer valid?"}
    A -->|"GENERAL, or GROUNDED with<br/>citations from this turn"| R["ANSWERED"]
    A -->|no| N["NO_EVIDENCE"]
    M -->|"uncertain or unavailable"| U["UNAVAILABLE + reason"]
    R --> F["Recheck access,<br/>store the turn"]
    N --> F
    U --> F
```

## The working context limit

A platform operator (`role_operator`) sets one **working context limit** for the installation, from
4,096 to 131,072 input tokens; the default is 16,384. For a hosted model at
OpenAI's own endpoint whose window is known from bundled metadata, the
Assistant also keeps room for the model's output. Every call must also fit the
model revision's `input_chars` limit.

The Assistant counts the serialized instructions, messages, and tool definitions
before each call, with a local tokenizer when it can identify the model and a
conservative byte estimate otherwise. The current question and the trusted
instructions are never cut. The Assistant adds history and evidence in whole units, so
the model never sees half a turn or half a passage. If the question and
instructions alone do not fit, the turn returns `UNAVAILABLE` with
`MODEL_INPUT_TOO_LARGE`.

## Rolling summaries

When the newest turns and the summary would use 80% or more of the token or
character budget, the Assistant may compact. It takes the oldest completed
turns after the summary's cursor, asks the `LLM` to fold them into the existing
summary, and aims to bring the context down to half the budget. Compaction runs
at most once per turn and only when enough of the turn's time remains for the
answer afterwards.

The new summary is kept only if it is non-empty, within the output limit, and
smaller than the text it replaces. It is saved together with its cursor and the
union of its input provenance in one transaction, which checks again that the
caller owns the conversation, still holds a role, can still read every source,
and that no other turn moved the cursor. If anything fails, the previous memory
stays as it was. The original messages are never rewritten.

Only completed turns that answered (`GENERAL` or `GROUNDED`) become memory.
Abstentions and unavailable turns do not.

## Provenance and re-authorization

Every remembered turn and every summary records which document versions it
drew on. Before the Assistant reuses memory, it checks each item against the
caller's current access and the source's readiness:

- a remembered turn whose sources are no longer readable is skipped;
- a summary with any unreadable source is dropped **as a whole**, because its
  text cannot be split back into what came from where.

Memory also carries its provenance forward. A search the model asks for after
reading memory, the summary written from it, and the final generation all carry
the classes of those sources, so the [processing policy](data-processing.md)
applies to memory exactly as to fresh evidence.

## Grounded answers and citations

The Assistant has one tool, `search_knowledge`, and may call it at most twice
per turn. Each search returns up to five passages from sources the caller may
read now. The model must finish with one of three modes:

| Mode | Meaning |
| --- | --- |
| `GENERAL` | A general answer that makes no claim about the organization and has no citations |
| `GROUNDED` | An answer about internal matters, with one to eight distinct citations taken from this turn's search results |
| `INSUFFICIENT` | No sufficient evidence; no answer text |

Citations that do not come from this turn's evidence, malformed tool calls, and
malformed answers all lead to abstention rather than an unchecked answer. Each
stored citation links to a live preview that checks, every time it is opened,
that the reader owns the conversation, that the message cited it, and that the
reader can still read the source.

## Outcomes

| Status | When |
| --- | --- |
| `ANSWERED` | A valid `GENERAL` or `GROUNDED` answer |
| `NO_EVIDENCE` | The Assistant abstained, or access changed during the turn (`AUTHORIZATION_CHANGED`) |
| `UNAVAILABLE` | The turn could not complete; the reason names why, such as `MODEL_UNAVAILABLE`, `MODEL_CALL_UNCERTAIN`, `MODEL_INPUT_TOO_LARGE`, or `ASSISTANT_UNAVAILABLE` |

When the processing policy denies a payload, or a search returns nothing, the
Assistant makes one clean attempt with only a trusted instruction and the
original question, with no tools, history, or evidence. It can then give a
general answer or explain what it would need. Before the Assistant stores a
turn, it checks access once more; if a role or source was lost during the turn,
it replaces the answer with `NO_EVIDENCE` and `AUTHORIZATION_CHANGED`. A repeated request with
the same `Idempotency-Key` returns the stored response after the same check.

## Generated titles

A new conversation starts with a default title, **Private conversation** or
its Vietnamese form **Cuộc trò chuyện riêng**. After the first turn ends with an
answer or an abstention, the Assistant asks the same `LLM` revision, in the
background, for a title from the first question in that question's language.
The title is accepted only if it is one plain line of at most 60 characters with
no markup and no email addresses, long numbers, identifiers, or links, and only while the conversation still has
its default title. Otherwise the default stays.

## Example

A planner asks, "Which suppliers in the approved list deliver bearings?" The
Assistant searches, cites the approved-supplier list (an application source)
and answers `GROUNDED`. Ten turns later the conversation nears the limit, and
the first turns are folded into a summary that records the supplier list as a
source.

The planner then loses the application role that grants the supplier list. On
the next turn, the summary is dropped as a whole and the remembered turns that
cited the list are skipped. The Assistant can no longer recall what the list
said, and the old citation opens as "not found". The transcript still shows the
earlier messages to their owner.

## What guarantees you get

- Conversations and transcripts are owner-only; the platform operator does not gain
  access to them.
- Memory is reused only while every source behind it is still readable;
  derived text never outlives the access it came from.
- Internal claims require citations from evidence retrieved in the same turn.
- The question and the trusted instructions always reach the model intact, or
  the turn ends with an explicit `MODEL_INPUT_TOO_LARGE`.
- A model call that may have been sent is not repeated; the turn ends as
  `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN`.

## Limits

- The summary is lossy; the Assistant has no tool to recall turns outside its
  working context.
- With a hosted `LLM` and both hosted knowledge switches off, the Assistant has
  no memory and no search: each turn sees only the current question.
- One turn holds a 200-second lease across all its model calls and runs at most
  two searches; a question is limited to 3,000 characters.
- Each conversation runs one turn at a time; a second request while a turn is
  running is refused.
- Answers are capped at 8,000 characters.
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
