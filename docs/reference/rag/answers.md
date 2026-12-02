---
title: Model answers
description: The optional answer gateway, citations, and hosted-processing rules.
diataxis: reference
audience: [platform-developer, security-reviewer]
status: active
owner: platform
last_reviewed: 2026-12-02
---

# Model answers and Assistant

Application answers use the requested fixed scope and current evidence.
When generation is unavailable, Workspace can still show authorized
retrieval results. The Assistant can answer general questions, ask for
clarification or use its available tools. Internal claims
require evidence supplied to the current generation, and only citations
from that evidence can appear in the answer.

The Assistant runs one bounded LangGraph loop per turn. The loop executes
registered LangChain tools through LangGraph `ToolNode`. Provider tool
schemas are generated from each tool's strict input model, and the
`ToolNode` is built from the same tool collection. Each tool owns its
argument validation and usage description. The knowledge tool returns
model-visible JSON plus a trusted server-side artifact containing source
references and optional citation evidence; only the JSON content is
paired into the provider conversation, and artifacts never enter model
input. The graph collects a successful, matching tool result into its
bounded observations, and only items packed into the next generation
contribute new sources or citations.

A local LLM can use knowledge. A hosted LLM can use it when either hosted knowledge
switch is enabled, subject to the [processing policy](authorization.md#model-processing-policy)
for every payload. With both switches off or the policy row missing, the
Assistant sends only a trusted instruction and the original question.

A known processing denial or a valid empty search with a valid final
model response can lead to one isolated generation under a separate
operation key. It receives a trusted instruction and the original
question. It has no tools, conversation history, rewritten query or
retrieved evidence. Malformed tool calls and invalid model outputs return UNAVAILABLE.
GROUNDED answers require current evidence but citations are optional.
Citation IDs are deduplicated and filtered against evidence supplied
to the final generation. Missing or invalid citations do not prevent
an otherwise valid grounded answer. When the model reports insufficient support after receiving evidence, the Assistant
returns the model's nonempty clarification or limitation as a general reply and retains
the sources for authorization checks. An empty answer in this case is invalid model output.
An insufficient response before any search uses isolated recovery.
If retrieval returns evidence but none fits the working context,
the turn returns UNAVAILABLE with MODEL_INPUT_TOO_LARGE. A possibly sent model call with an uncertain outcome ends
the turn without further model sends.

Within the [working context limit](../../guides/knowledge/models.md#assistant-working-context),
the Assistant reuses an authorized rolling summary and recent complete
turns. It can compact an oldest prefix of eligible completed turns at
most once per turn. Compaction begins at 80% of either input limit and
targets 50% when feasible. History and evidence are packed in complete
units. The current question and trusted instructions stay intact. If
the required payload cannot fit, the turn returns `UNAVAILABLE` with
`MODEL_INPUT_TOO_LARGE`. The lossy summary supports follow-ups and
carries its input provenance. The Assistant has no tool to recall turns
outside its working context. See [conversation memory](native-metadata.md#assistant-conversation-memory).

The runtime sends model data only through the audited Model Gateway.
Generation, embedding, vision and reranking each have an independent
slot and processing decision. Both lexical and hybrid retrieval require
a complete current embedding index. Fixed-scope application answers can
return `SEARCH_ONLY` with authorized ready evidence. See the
[Assistant turn response](../api/capability-routes.md#owner-conversations)
and [Model Gateway](api.md#model-gateway).
