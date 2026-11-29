---
title: Model answers
description: Configure embedding for knowledge search and optional models for answers.
diataxis: how-to
audience: [operator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-28
---

# AI installation and model administration

## Compose installation

Run `scripts/init-env.sh`, then `make ai-up` on a fresh named project.
The helper defaults to `opendx-os-ai` and creates restricted database,
broker and service-identity credentials in `.env`. Set
`COMPOSE_PROJECT_NAME` to use another isolated project. Set
`AI_ENV_FILE` to another path to keep those credentials in a separate file;
the helper fills its empty placeholders. Switching files after the database volume
exists needs the same credential values or a fresh volume, because PostgreSQL
applies role passwords only on first initialization. The project needs
free ports for the base stack. The overlay builds PostgreSQL 17 with
pgvector 0.8.7 and PGMQ 1.13.2 and shares one AI image across the API,
Celery worker and one-shot Alembic service.

For a deployment with your own identities, set the credentials in a
private environment file and combine `compose.yaml` and `compose.rag.yaml`.
The API and worker use separate application database logins and the broker
has its own restricted login. Only `ai-migrate` receives the deployment
database identity. Configure distinct, verified Keycloak subjects for the
worker, File Service and dispatcher. Leave static bearer tokens empty to
use renewing client credentials.

Existing Go AI installations require a deliberate cutover. [Installation and
rebuild](../../operations/installation.md#rebuilding-an-existing-model-installation).

## Configure a model in Workspace

Sign in as a current Platform Admin. Open **Quản trị AI**, add a hosted or
local provider, register a model and run its synthetic probe. Select the
revision in one of the four slots. Use the enabled control to stop dispatch
through a provider immediately or clear a single slot to disable its purpose.

| Slot | Purpose | Supported protocol |
| --- | --- | --- |
| LLM | Assistant and evidence-grounded application answers | OpenAI-compatible chat completions |
| EMBEDDING | Compatible vectors for indexing and search | OpenAI-compatible embeddings |
| VLM | Optional image descriptions for indexing | OpenAI-compatible chat with image inputs |
| RERANKER | Optional candidate reranking | Cohere v1 or Infinity rerank |

Register each embedding model with its actual output dimension. Uploads
and app installations can complete before an embedding model is bound. Their
jobs wait for the required model and an enabled hosted knowledge class.
After a switch, incompatible documents temporarily disappear from search.
The dispatcher re-embeds saved chunks and each document returns to search
as soon as its index is complete. Platform Admin can retry failed app
indexing from AI Management.
The Assistant requires an active LLM. No public-cloud route is selected
automatically.

Register the provider's exact base URL in **Quản trị AI**; no environment
allowlist or redeployment is required. Use an OpenAI-compatible API base
such as `https://api.openai.com/v1`. Hosted providers require HTTPS and
must resolve to globally routable addresses. Local providers allow HTTP or
HTTPS and must resolve to private or loopback addresses. A hostname may be
registered before its DNS or service is available, but every dispatch
validates the actual resolution. The gateway pins a validated address for
each operation, verifies HTTPS host identity and rejects redirects, metadata
services, non-unicast addresses and mixed DNS answers. Replacing a
destination means registering a new provider and model revision.

Hosted processing needs no per-query, per-app or per-revision approval.
Binding a hosted model in a slot is the decision to send prompts to that
destination. Two installation-wide switches control hosted knowledge:
`Tri thức cá nhân` (`allow_hosted_personal`) and `Tri thức ứng dụng`
(`allow_hosted_application`). Both start disabled. QUERY prompts need no
switch once a hosted model is bound. In mixed context every represented
class must be enabled, and a disabled class blocks the whole payload. Each
setting applies to all four purposes and every app and model revision, so a
new hosted revision or provider needs no recreated approval. Local models
need no processing setting. See
[ADR 0014](../../adr/0014-global-model-processing-policy.md).

An active hosted embedding model with a disabled class shows a warning in
AI Management; denied indexing waits with `MODEL_PROCESSING_DENIED` and
resumes when the class is enabled. Disabling a class never deletes indexed
documents, vectors or history.

## Credentials and model-operation logs

Set one Fernet key in `AI_MODEL_MASTER_KEY` for the API and worker. The
deployment helper generates one. Store it outside the database and back
it up separately from database backups. The UI clears submitted secrets
and reports only whether a credential exists. To rotate the master key,
disable the providers, quiesce the AI services, securely retain the old
backup and key, update the deployment key, and replace each provider
credential through AI Management before reenabling dispatch.

The operations view shows safe outcomes and confirmed token observations.
A durable operation whose network result is uncertain stays ineligible
for replay. See [Model Gateway](../../reference/rag/api.md#model-gateway).

## Verification and parser limits

Run `make test-ai` with Docker, uv and English Tesseract installed. It
provisions a disposable PostgreSQL instance and exercises API,
authorization, broker recovery, real PDF and Markdown ingestion, OCR,
retrieval and deterministic model paths. Verify the deployed provider
separately with a synthetic probe.

Docling uses pinned offline layout assets and Tesseract in the worker.
The worker processes one task at a time and limits each input to 20 MiB,
each PDF to 100 pages, and each document to 512 chunks. ClamAV admission
and format, size and checksum checks apply before parsing. A parser
compromise can expose worker privileges. See [ADR 0011](../../adr/0011-python-intelligence-runtime.md).
