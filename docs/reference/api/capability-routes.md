---
title: Capability routes
description: The intended HTTP surface of cap-hr, cap-process, cap-data, and cap-ai.
diataxis: reference
status: active
last_reviewed: 2026-12-06
---

# Capability routes

Every route is reached through the gateway with a Keycloak bearer token and, for
role-scoped calls, the acting role in `X-Hasura-Role`.
`contracts/runtime-v1.openapi.yaml` describes the cap-process routes except
`POST /api/cap/process/files/private/upload`, and the account-administration
routes under `/api/identity/`.

| Capability | Routes | Status |
| --- | --- | --- |
| `dxos-identity` | `GET /api/auth/me`, `GET /api/registry/apps`; for `role_operator`: `GET /api/auth/users`, `GET /api/auth/roles`, `PUT` and `DELETE /api/auth/users/{user_id}/roles/{role}` ([UI integration](../../tasks/develop/integrate-the-ui.md#2-who-am-i-and-what-can-i-open)) | Implemented |
| `dxos-identity` account administration | For `role_operator`: `POST /api/identity/users`, `GET` and `PATCH /api/identity/users/{user_id}`, `POST /api/identity/users/{user_id}/password-reset` ([Manage people](../../tasks/operate/manage-people.md)) | Implemented |
| `cap-hr` | `GET /api/cap/hr/me`, `GET /api/cap/hr/org-units`, `GET /api/cap/hr/staff`; for `role_hr_admin`: `POST /api/cap/hr/org-units`, `PATCH /api/cap/hr/org-units/{id}`, `PUT` and `DELETE /api/cap/hr/staff/{user_id}` ([UI integration](../../tasks/develop/integrate-the-ui.md#8-administration)) | Implemented |
| `cap-process` | `POST /api/cap/process/commands/{app_id}/{command}`, `POST /api/cap/process/files/upload`, `GET /api/cap/process/files/{file_id}`, `GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` (below); `POST /api/cap/process/files/private/upload` for personal library sources and `POST /api/cap/process/files/knowledge/upload` with `GET /api/cap/process/files/knowledge/{file_id}/status` for application knowledge ([knowledge contract](../rag/knowledge-contract.md)) | Implemented |
| `cap-process` effects | `POST /api/cap/process/effects/work-item`, for the workflow service only; the gateway does not route it ([events](events.md#workflow-deployment)) | Implemented |
| `cap-data` | `POST /api/cap/data/ot/events`, `POST /api/cap/data/lakehouse/export` | Not in service: the handlers target retired core tables, Compose does not deploy them, and the gateway does not route them; v1.1.0 (#111) |
| `cap-ai` | [Knowledge and source APIs](../rag/api.md), [optional model answers](../rag/answers.md) and the owner conversations below, under `/api/cap/ai/` | Implemented in the AI runtime of `deploy/compose/compose.yaml` and the Kubernetes base; the legacy `/rag` and extraction routes are not available |

## Errors and limits

Each service answers a refusal with its own error body:

| Service | Error body |
| --- | --- |
| cap-process | `{"error":{"code":"<HTTP status text>","message":"<HTTP status text>"}}`. A refused command payload instead returns `{"error":{"code","message","field"}}` with the code `FIELD_REQUIRED`, `INVALID_PAYLOAD`, or `INVALID_CHARACTER` ([writes and versions](../data-contracts/writes-and-versions.md)) |
| cap-ai | `{"error":{"code","message","field"}}` for a refusal the caller can correct ([Knowledge API](../rag/api.md)); other refusals use the FastAPI body `{"detail":"<text>"}` |
| `dxos-identity`, cap-hr | `{"error":"<text>"}` |

Command request rules are in
[UI integration](../../tasks/develop/integrate-the-ui.md#5-change-a-records-state-commands).

| Limit | Value |
| --- | --- |
| GraphQL requests (`/v1/graphql`) | 1,200 per minute per client address |
| `/api/cap/process/*`, `/api/cap/hr/*`, `/api/cap/ai/*` | 600 per minute per client address, each |
| `/api/auth/*`, `/api/identity/*`, `/api/registry/*` | 300 per minute per client address |
| GraphQL request body | 256 KiB |
| Command request body | 64 KiB |
| File upload | 20 MiB |
| `ROLE_CACHE_TTL` | At most `1m`; see [configuration](../configuration.md#identity-keycloak-and-oidc) |

Over a rate limit, the gateway returns `429`.
[Gateway limits and timeouts](../../tasks/operate/install-compose.md#gateway-limits-and-timeouts)
describes how the gateway counts client addresses and its other limits.

## Record history

`GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history` returns the
audit history of one record. `{table}` is the registry table name in the form
the portal receives it, `schema.table`. As with a command, send a bearer token
and the acting role in `X-Hasura-Role`.

Before it reads the audit rows, the route checks the record with the same viewer
and select rules as a command. An unknown table, a child table, a missing record,
and a record outside the caller's scope all return 404, so the route does not
reveal existence. A malformed application, table, or record id returns 400. The
response is
`{"entries":[{"at","action","actor":{"id","display_name"},"acting_role","acting_role_description","version","status"}]}`:
the newest 200 entries, oldest first. `acting_role_description` is the role's
registry description, omitted when empty. `status` is present only when the
table has a state machine and the role's select rule exposes `status`. When the
role's select rule does not expose `created_by`, the response omits `actor`,
`acting_role`, and `acting_role_description`; `at` and `action` remain, and
`version` remains when the audit row records one. The route never returns audit payloads, chain/sequence columns, or hash
columns.

## Owner conversations

The base path is `/api/cap/ai/conversations`. Send a bearer access token; the
server resolves the active Core user and the current source-app roles.

| Method and relative path | Request and response |
| --- | --- |
| `POST` (base path) | Send `{"title":"…"}` to create an owned conversation. Returns 201 with `id`, `title`, and `created_at`. |
| `GET` (base path) | List up to 50 owned conversations. Optional UUID `cursor`. Returns `conversations` with their creation timestamps and nullable `next_cursor`. |
| `GET /{id}` | Read up to 50 ordered owner messages. Optional `after_seq`. Returns the current `title`, `messages`, and nullable `next_after_seq`. |
| `DELETE /{id}` | End access to the conversation. Returns 204. |
| `POST /{id}/messages` | Send `{"query":"…"}` and one UUID `Idempotency-Key` per intent. Returns a non-streaming turn. Reuse that key and question on transport retry. |
| `GET /{id}/citations/{chunk}` | Fetch the returned citation URL with its exact `document_id`, `version_id`, and assistant `message_seq`. Current READ is checked on every fetch. |

After the first eligible turn, the service can generate a short title for
a conversation that still has its default title. Generation starts after the
turn response is sent: the service sends a title instruction and the first
question to the turn's pinned LLM, subject to the current context limit and
processing policy. Unavailable turns, replays, and later turns keep the existing
title. The owner reads the saved title from the conversation list or history.

New turn responses contain `status`, nullable `answer` and `reason`, and
`citations`. Each citation carries `id`, `document_id`, `title`, `snippet`,
`pages` (positive page numbers from the source provenance), `url`, and a
nullable `section_path` flattened from the source provenance. `answer` is
Markdown; a legacy JSON envelope is still accepted but not required. The answer
cites passages inline only as `[n](#cite-<citation_id>)`, where `n` is the
citation's 1-based position in `citations`. The server normalizes the model's
short per-turn refs (`[S1]`, `[S2]`, also when styled inside the brackets such
as `[**S1**]`) and older forms into this canonical shape,
and unknown markers are removed; older stored answers may still contain
`[label](#cite-<id>)` links. A link without a matching citation renders as
plain text, and the fallback reference list is deduplicated by document title.
`ANSWERED` carries a nonempty answer and may have an empty citation list. A
limitation or clarifying question can be an answer. `UNAVAILABLE` carries a
failure reason and a null answer. A stored terminal response carries the
durable assistant `message_seq`. The adjacent user sequence is one less.

A retry with the same key and question reuses the stored response without
another model send when its source provenance still qualifies.
If authorization has changed or the provenance cannot be verified, the retry
returns `UNAVAILABLE` with `AUTHORIZATION_CHANGED`, a null answer, an empty
citation list and no sequence. Authorized historical responses can still
contain `mode` or the historical `NO_EVIDENCE` status.

A pending retry, a competing intent, or different text with the same key
returns HTTP 409. Unauthenticated calls return 401. Foreign conversations and
inaccessible citations return 404. Source revocation preserves the owner's
delivered transcript and restricts future citation access and model context.
See [Assistant behavior](../rag/answers.md).
