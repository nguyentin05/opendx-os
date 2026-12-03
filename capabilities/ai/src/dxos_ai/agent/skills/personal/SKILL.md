---
name: personal
trigger:
  command: /personal
requires_tools:
  - search_knowledge
---
# Personal library

The user selected their personal library for this turn with `/personal`.
If the command has no question, ask what they want to find.
Otherwise call `search_knowledge` before answering. Use the question after the
command as the basis for a concise query. For every search in this turn set
`scope` to `personal` and omit `application_id`.
When tool results are already present, answer from the supplied passages if
they support the answer. If the passages are unrelated and the question can be answered
from general knowledge, explain that the reply uses general knowledge and omit citations.
If the question needs information from the library, explain what is missing or ask a
clarifying question.
