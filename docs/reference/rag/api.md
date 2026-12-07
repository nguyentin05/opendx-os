---
title: Knowledge API
description: HTTP contract for scoped knowledge ingestion and retrieval.
diataxis: reference
status: active
last_reviewed: 2026-12-07
---

# Knowledge and Assistant API

## Public Knowledge API

All public endpoints use `/api/cap/ai`. Knowledge and administration calls
require a verified bearer token and a current selected `X-Hasura-Role`.
Assistant calls use the verified subject and resolve each app role on the
server. `GET /api/cap/ai/health` checks deployed database readiness without content.

| Method and path | Behavior |
| --- | --- |
| `POST /documents` | Register a CLEAN `file_id` with `standard-text-v1`. Application requests include `access: {mode, allowedRoles}`. Identical repeats return the existing registration |
| `GET /documents` | Paginated owner document metadata and ingestion status |
| `DELETE /documents/{id}` | Personal owner or application MANAGE soft deletion with `If-Match` |
| `PATCH /documents/{id}/access` | Application MANAGE changes `access` with `If-Match` |
| `POST /documents/{id}/retry` | Reset the current failed ingestion job with `If-Match` |
| `GET /app-indexing-failures` | Platform operator page of current failed application jobs |
| `GET /documents/{id}/original` | Check live READ and redirect to the protected File Service |
| `POST /search` | Lexical or hybrid search with PERSONAL, APP, or ALL scope |
| `GET /documents/{id}/citations/{chunk}` | Live preview and provenance; requires the current `version_id` |
| `GET /app-knowledge` | Paginated application documents and separate MANAGE affordances, including `can_upload` and a role ceiling for managers |
| `GET /documents/{id}/grant-management` | Grant list, current ceiling, and revision |
| `POST /documents/{id}/grants` | Add a named user grant with `If-Match` |
| `DELETE /documents/{id}/grants/{user}` | Revoke a named user grant with `If-Match` |
| `POST /answers` | Evidence-grounded application answer, lexical results if generation is unavailable |
| `GET, POST /conversations` | List or create owner-only conversations |
| `GET, DELETE /conversations/{id}` | Paginated history or owner removal |
| `POST /conversations/{id}/messages` | Non-streaming turn with UUID `Idempotency-Key` |
| `GET /conversations/{id}/citations/{chunk}` | Owner and live source validation against a persisted message citation |
| `GET /admin/registry` | Providers, models, slots, probes, ordered fallbacks, protocols, processing settings, and `assistant_settings` |
| `GET /admin/protocols` | Supported protocol specifications and purpose matrix |
| `POST /admin/providers`, `PATCH /admin/providers/{id}` | Register a provider (201) or change one (204) |
| `POST /admin/models` | Register an immutable model revision (201) |
| `PUT /admin/slots/{purpose}` | Bind a model revision to a slot, or clear it (204); a binding requires a fresh successful probe |
| `PUT /admin/fallbacks/{purpose}` | Replace ordered fallback revisions for `LLM`, `VLM`, or `RERANKER`; an empty list clears them |
| `PATCH /admin/processing-settings` | Change the two hosted knowledge switches, `allow_hosted_personal` and `allow_hosted_application` |
| `PATCH /admin/assistant-settings` | Change `working_context_limit` ([below](#model-gateway)) |
| `POST /admin/models/{purpose}/{revision}/probe` | Run a synthetic probe of a registered model revision |
| `DELETE /admin/providers/{id}`, `DELETE /admin/models/{revision}` | Remove an entry (204); 409 while it is still referenced, 404 when unknown |

The `/admin` routes require the platform operator (`role_operator`) as the
acting role; another role gets 403.

Refusals the caller can correct use the body
`{"error":{"code","message","field"}}`. An invalid request body returns 422
with `INVALID_REQUEST` and the first refused `field` as a dotted path; text with
a NUL character returns `INVALID_CHARACTER`. `POST /documents` returns 422
`FILE_INFECTED` for a file the scan rejected, 422 `FILE_NOT_SCANNED` while it
is being scanned, and 415 `UNSUPPORTED_FORMAT` with `accepted`
(`application/pdf`, `text/markdown`) for another media type.

Unauthenticated, forbidden, concealed, conflict and unavailable operations
use HTTP 401, 403, 404, 409 and 503 as applicable. See
[Owner conversations](../api/capability-routes.md#owner-conversations) for
Assistant turn statuses. No API returns raw tool transcripts. Application upload uses
`POST /api/cap/process/files/knowledge/upload`. Its uploader polls
`GET /api/cap/process/files/knowledge/{file_id}/status` for `file_id` and
`scan_status` under live MANAGE. Personal scan status stays in Hasura.

Document and app source summaries expose `error_code`, `embedded_chunks`,
`total_chunks`, and `can_retry` according to the caller's access.
`embedded_chunks` counts vectors compatible with the enabled slot.
`total_chunks` is null before staging. A stale READY version reports
PENDING, and `active_version_available` reflects live retrieval readiness.
`error_code` may also report `FIGURE_PARTIAL` or `MODEL_CALL_UNCERTAIN` when
optional figure captioning was incomplete; the text and table index remains
READY and searchable in that case.

Retry requires the quoted current document revision in `If-Match`.
A private owner, a caller with current app READ and MANAGE, or Platform
Admin for an eligible application job can retry. Send
`{"accept_uncertain": true}` to confirm a retry after
`MODEL_CALL_UNCERTAIN`. The accepted request returns 204, advances the
document revision and attempt, and preserves compatible vectors and the
model ledger. A stale revision, a non-failed job, or missing uncertainty
confirmation returns 409. A concealed target returns 404.

The failed-application list accepts a document UUID cursor and returns
up to 50 rows with document ID, revision, application ID, and
safe error code. It excludes private jobs and withdrawn sources.

## Internal file authorization endpoints

The verified File Service subject alone may POST to
`/internal/v1/source-delegations/validate` and
`/internal/v1/knowledge-file-access/validate`. The worker proof binds
the exact file policy, application, uploader, hash, document, version, worker,
job, and lease. The original READ check binds the user and selected role to the
current document and version of that exact file. File Service validates each
proof against Core before reading and obtains a fresh proof before egress.
APISIX routes public paths only.

## Model Gateway

The four slots use one LiteLLM-based gateway. The platform operator's calls
under `/admin` manage providers, immutable model revisions, slot bindings, and the
two hosted knowledge switches. Registry reads return credential presence and
safe audit and operation state. Model rows include bounded `params` and
`capabilities`; protocol details are available from `/admin/protocols`.
Synthetic probes use fixed inputs and can be run before binding.

A reranker reorders candidates but does not drop them by default. Each
returned row must carry a unique in-range index and, if present, a finite
numeric score; a missing, partial or non-finite score set keeps rank-only
order. An owner may enable a per-revision relevance floor through
`AI_RERANK_CALIBRATION`; there is no built-in cross-model threshold. Candidate
input uses the stored `index_text`, while returned evidence stays the source
`body`.

`GET /admin/registry` also returns
`assistant_settings: {"working_context_limit": 16384}` on a fresh
installation. A current platform operator can send
`PATCH /admin/assistant-settings` with
`{"working_context_limit": 32768}`. This route requires exactly one
field, an integer from 4,096 through 1,048,576, and returns the confirmed
object. It records old and new values as `SET_ASSISTANT_SETTINGS`
and leaves both hosted switches unchanged. Invalid requests return 422,
and a missing settings singleton returns 503 for the registry and
settings endpoints. See [AI Management](../../tasks/administer/ai-models.md#assistant-working-context).

The gateway evaluates current role, source, and processing settings before
dispatch, then claims a durable operation and records that it may have sent a
request. A binding and each fallback require a recent successful probe; the
window is `AI_MODEL_PROBE_MAX_AGE_SECONDS` (30 days by default). Fallbacks are
ordered and limited to the same execution class. A provider rejection proven
unsent or a local capability mismatch can advance to the next candidate; an
uncertain send, policy or budget refusal cannot. Retries and candidates share
one deadline. The HTTP request hook validates the exact URL and pinned address;
a thread-scoped socket hook also guards egress outside that client. Its mode is
`AI_EGRESS_GUARD_MODE` (`enforce` by default, or `audit` during rollout). The
final transport check repeats authority and destination checks. It also verifies
the pinned model revision and current input budget for Assistant generation and
compaction. An uncertain operation is never sent again. Hosted knowledge is
default-deny per enabled class; see
[Processing policy](authorization.md#model-processing-policy).
