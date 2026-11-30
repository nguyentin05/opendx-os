---
title: Model answers
description: Configure embedding for knowledge search and optional models for answers.
diataxis: how-to
audience: [operator, platform-developer]
status: active
owner: platform
last_reviewed: 2026-11-30
---

# AI installation and model administration

## Compose installation

Run `scripts/init-env.sh`, then `make ai-up` on a fresh named project.
The helper defaults to `opendx-os-ai` and creates restricted database,
broker and service-identity credentials in `.env`. Set
`COMPOSE_PROJECT_NAME` in `.env` or the shell to use another isolated project. Set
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

## Bring your own models

OpenDX-OS does not provide or require model serving. The organization chooses
its models and runs them itself: a hosted provider, its own inference platform,
or a self-hosted runtime. Any endpoint that speaks the protocols in
[Configure a model in Workspace](#configure-a-model-in-workspace) can be
registered. The same applies to its hardware, scaling, authentication and model
licenses.

## Example: run models locally

`deploy/examples/model-serving/` is a reference example for trying the AI
features on one host, not a component of OpenDX-OS. It holds two standalone
Compose projects that are not services in `compose.yaml` or `compose.rag.yaml`;
the platform and the AI services start without them. Each runs one unmodified
upstream runtime:

| Runtime | Project | Serves | Default image |
| --- | --- | --- | --- |
| Ollama | `opendx-model-ollama` | LLM, EMBEDDING, VLM over the OpenAI-compatible API | `ollama/ollama:0.40.19` |
| Infinity Python/v2 | `opendx-model-infinity` | RERANKER over `/rerank` | `michaelf34/infinity:0.0.80-cpu` |

The pinned images are MIT-licensed upstream projects. Infinity v3 uses a
different, restricted license and is not used here. Model weights keep their own
licenses: check the license of every selected model before use. This repository
does not distribute weights or claim that every supported model is open source.

### Run Ollama

```bash
cd deploy/examples/model-serving/ollama
cp .env.example .env
docker compose up -d
docker compose exec ollama ollama pull <chosen-llm>
docker compose exec ollama ollama pull <chosen-embedding-model>
docker compose exec ollama ollama pull <chosen-vlm>   # optional
docker compose exec ollama ollama list
```

The project publishes `127.0.0.1:11434` by default and sets `OLLAMA_NO_CLOUD=1`
so only local weights are used; do not replace a model with a cloud alias.
Models persist in the `ollama-models` volume. Publish another host interface
only as described in [Private networking](#private-networking-and-provider-registration).

```bash
docker compose stop
docker compose start
docker compose down       # keeps the named volume
docker compose down -v    # deletes cached weights
```

Use the same files for every GPU lifecycle command:

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d
docker compose -f compose.yaml -f compose.gpu.yaml stop
docker compose -f compose.yaml -f compose.gpu.yaml start
```

### Run Infinity v2 for reranking

The selected reranker is required. An empty `INFINITY_MODEL_ID` fails before
the container starts, so nothing is downloaded implicitly.

```bash
cd deploy/examples/model-serving/infinity
cp .env.example .env
# edit .env: INFINITY_MODEL_ID=<model-id-or-local-path>
docker compose up -d
docker compose logs -f infinity
curl http://127.0.0.1:7997/health
curl http://127.0.0.1:7997/models
```

The runtime fetches only the selected model on its first start and caches it in
`/app/.cache` in the `infinity-models` volume. Later restarts reuse the cache.
The `0.0.80-cpu` image is published for `linux/amd64` only. On arm64, set
`INFINITY_IMAGE=michaelf34/infinity:0.0.80` (the same release, CPU-only PyTorch
on arm64), or run the amd64 image under emulation.
For an offline start from a warmed cache, add `HF_HUB_OFFLINE=1` to the service
environment in a local Compose override and verify that no fetch occurs. To pin
a model revision, add the supported `--revision <commit>` argument to the
service command in a local override. To use local artifacts, mount their
directory and set `INFINITY_MODEL_ID` to the mounted path. The project sets
`INFINITY_TRUST_REMOTE_CODE=false`; do not enable remote model code. Lifecycle
and GPU commands are the same as for Ollama, with `-f compose.gpu.yaml`
selecting the CUDA image and `--device cuda`.

### Resource expectations

CPU is the default. Memory use and cold-start time depend on the selected
models, context and host. Weights load on the first start, and the first request
is slower than steady state. A GPU improves latency but does not make an
oversized model fit. Size the host for the models you actually select; there is
no universal hardware promise for either runtime.

## Private networking and provider registration

The default host publication is loopback only. That is suitable for host-side
diagnostics, not for the AI services: inside `cap-ai` and `cap-ai-worker`,
`localhost` and `127.0.0.1` name the container itself.

1. Choose a private address reachable from both containers. On one host, bind a
   real private host or bridge address; on separate servers, bind a private
   interface or VPN address and allow only authorized clients. Set
   `OLLAMA_BIND_ADDRESS` or `INFINITY_BIND_ADDRESS` and, if needed, the host
   port, then recreate the project (`docker compose up -d`).
2. Restrict ingress with the host firewall or private network. Docker-published
   ports can bypass a frontend firewall, so verify the actual listener instead
   of assuming a proxy protects it.
3. Neither runtime API is an authentication boundary by default. Do not publish
   it publicly. For authenticated remote access, use a separately managed
   authenticated TLS proxy or VPN; this repository ships neither.

Run bounded diagnostics from both AI services, replacing the address. They
prove connectivity; they are not dispatch paths.

```bash
# From the repository root. If the AI stack uses custom env files, pass the same --env-file options.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai-worker \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
```

Use `http://<private-host>:7997/health` for Infinity. A successful probe from
one service does not prove the other path. Ollama `/api/version` proves the
server is up, not that a model is loaded; Infinity `/health` is available after
startup loads the selected model.

Register providers and model revisions in **Quản trị AI**:

| Slot | Provider | Execution | Protocol | Base URL | Model |
| --- | --- | --- | --- | --- | --- |
| LLM | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | tool-capable chat model |
| EMBEDDING | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | embedding model |
| VLM | Ollama | `LOCAL` | `openai` | `http://<private-host>:11434/v1` | image-capable chat model |
| RERANKER | Infinity v2 | `LOCAL` | `infinity` | `http://<private-host>:7997` | selected reranker |

The Ollama base includes `/v1`. The Infinity base is the root, with no trailing
slash and no `/rerank`; the gateway appends `/rerank`. Register the exact model
name or tag the runtime serves, and give each purpose its own immutable
revision. For EMBEDDING, set the dimension to the actual vector length and
confirm it with the synthetic probe before binding. The probe is admin-only and
uses fixed inputs. Run it for every selected model, then bind each slot
independently. A successful probe checks the endpoint, protocol and response
shape with a fixed input. Use the model operations view to confirm success
during each consumer check.

- For **LLM**, ask the Assistant a question that requires `search_knowledge`.
  Verify a grounded answer with a citation you can open.
- For **EMBEDDING**, index a document and verify `embedded_chunks == total_chunks`.
  Run a hybrid search with a paraphrase and confirm a successful query EMBEDDING
  operation and retrieval of the expected document.
- For **VLM**, index a PDF with a recognizable picture. Verify a successful VLM
  operation and a stored `vlm-picture` caption that describes the picture.
- For **RERANKER**, run a hybrid search with multiple candidates. Verify a
  successful RERANKER operation and check that the result order follows its ranking.

If the gateway rejects the protocol or base URL, capture the minimal request
and review the contract for the locked gateway version.

The Assistant needs an LLM. A search-ready knowledge index needs EMBEDDING
([ADR 0013](../../adr/0013-mandatory-embedding.md)). VLM and RERANKER are
optional. You do not need Infinity to use Ollama, and you do not need to bind
every slot. A stopped runtime keeps its binding and operations fail as
unavailable; clearing the slot disables the purpose. Local execution still
requires current actor or job authority, and an applicable processing DENY still
wins. A provider registration chooses a destination; it does not authorize
sending personal or application data.

There is no automatic hosted fallback. An uncertain operation is never replayed.
Use only the documented authorized retry, with `accept_uncertain` where the
ingestion surface requires it; retries are bounded, not an indefinite loop. A
missing VLM omits the optional figure captions; a figure call that is denied,
uncertain or cut off by the caption/deadline bound still leaves the text and
table index searchable, with a bounded `FIGURE_PARTIAL` or
`MODEL_CALL_UNCERTAIN` job warning. A missing reranker falls
back to the existing fusion ranking. See [RAG
authorization](../../reference/rag/authorization.md#model-processing-policy) and
[Verification](../../contribute/verification.md).

### Qualify rerank scores (optional, owner-calibrated)

Reranking orders candidates; by default it never drops one, because a raw score
is only meaningful for the model that produced it. To also exclude evidence
that scores below a relevance floor, calibrate the exact reranker revision you
bound. Set `AI_RERANK_CALIBRATION` to a JSON object that maps the immutable
revision UUID to that floor, for example
`AI_RERANK_CALIBRATION='{"<reranker-revision-uuid>": 0.42}'`, then recreate
`cap-ai` (search and Assistant calls) and, when it reranks, `cap-ai-worker`.

The floor applies only when the provider scores every candidate it was sent. A
missing, partial or non-finite score set, or a revision without an entry,
keeps rank-only order and is reported as a fallback in the operation log.
There is no built-in threshold and no cross-model value: calibrate each model
on your own data, review the effect before relying on it, and remove the entry
to disable qualification.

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

## Rebuild the derived index (development only)

Revision `0013` publishes the internal search representation and revision
`0014` publishes the figure-aware one, so indexes derived by an older profile
stay unavailable instead of being misread
([metadata contract](../../reference/rag/native-metadata.md#contextual-index-profile)).
The reset also clears `figure_status` and installs a fresh job UUID, so figure
caption operations recorded for the old representation are never reused.
A normal upgrade never deletes derived data. Rebuilding is a separate,
explicitly confirmed maintenance action; run it only on a disposable
development or test installation, never as an ordinary deployment step and
never against a user installation.

Prerequisites:

1. Stop or fence every writer: `cap-ai`, `cap-ai-worker` and
   `knowledge-dispatcher`. No claim, embedding write or dispatch may run while
   the reset deletes rows.
2. Take a database backup. The reset deletes derived chunks and ingestion jobs;
   it preserves documents, versions, originals, grants, roles, the model
   registry, the operation ledger, conversations and replay protection.
3. Use the migration database identity (the one `ai-migrate` uses), never the
   API, worker, dispatcher or broker login. The command refuses a runtime role
   and refuses any database whose name does not end in `_test` unless
   `AI_ALLOW_DESTRUCTIVE_RESET=1` is set deliberately.

```bash
# From the repository root, with the writers stopped.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
  stop cap-ai cap-ai-worker knowledge-dispatcher
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
  run --rm --no-deps ai-migrate \
  python -m dxos_ai.knowledge.rebuild --confirm "${POSTGRES_DB:-dxos_db}" --dry-run
```

`ai-migrate` already carries the migration URL and identity. A disposable
database whose name does not end in `_test` also needs
`-e AI_ALLOW_DESTRUCTIVE_RESET=1` on that `run` command; do not set it anywhere
else.

The dry run reports the scope: how many current desired versions are eligible,
which ones would be reset and which stay blocked, and how many chunks would be
deleted. It changes nothing. Repeat the same command without `--dry-run` to
perform the reset, which requires `--confirm` to equal the current database
name.

For each eligible version, one transaction first takes the exclusive
model-metadata advisory lock (`pg_advisory_xact_lock(hashtext('dxos.ai.models'))`)
that every worker write path holds shared, so an in-flight claim or embedding
write finishes before anything is deleted and a later worker write waits for the
reset to commit. That transaction deletes only the derived chunks,
clears `chunk_count`, `indexed_embedding_revision` and `index_profile`, sets the
version to `PENDING`, clears the document's active version (an original download
still resolves through the desired version) and replaces the ingestion job with
a new job with a fresh UUID, no lease, no dispatch and no error. The fresh UUID
means keys recorded in the model operation ledger cannot collide with the new
attempt. Each version commits on its own connection, so the command never
commits a transaction its caller still owns. Running the command again is safe:
each version keeps exactly one job and nothing leaks between sources.

A version whose previous embedding attempt is unresolved is left blocked, with
its ledger untouched, and is listed in the report. Only add
`--accept-uncertain` when that uncertainty was reviewed and a new attempt is
authorized; the reset then proceeds with the fresh job UUID.

After the reset, restart the writers and enable the EMBEDDING slot. The
dispatcher stages and embeds each version again, and it returns to search when
it is `READY`.

## Set up models from the environment

On a stack that is rebuilt often, `scripts/seed-models.py` repeats the AI
Management setup above from environment variables instead of the UI. It is a
helper, not a configuration source: it calls the same AI Management API as
the UI, so endpoint validation, credential encryption, probes and the audit
log are unchanged, and later changes in the UI stay as they are.

For each slot `LLM`, `EMBEDDING`, `VLM` and `RERANKER`, set
`AI_<SLOT>_MODEL`, `AI_<SLOT>_ENDPOINT`, `AI_<SLOT>_EXECUTION` (`HOSTED` or
`LOCAL`), `AI_<SLOT>_PROTOCOL` and, when needed, `AI_<SLOT>_API_KEY`.
`EMBEDDING` also needs `AI_EMBEDDING_DIMENSION`. `AI_<SLOT>_INPUT_CHARS` and
`AI_<SLOT>_OUTPUT_TOKENS` are optional. `AI_ALLOW_HOSTED_PERSONAL` and
`AI_ALLOW_HOSTED_APPLICATION` set the hosted knowledge switches when given.
The variables live in their own file, `.env.models`, not in `.env`: copy
`.env.models.example` and fill it in. Git ignores `.env.models` because it
holds API keys, and the services never read it. A variable exported in the
shell overrides the file, and `--env-file` selects another file.

```bash
cp .env.models.example .env.models   # then fill in the slots you use
scripts/seed-demo.py seed            # the admin account must exist
scripts/seed-models.py --dry-run     # what would change
scripts/seed-models.py
```

The script signs in as `AI_SEED_ADMIN` (default `quan.tri`, a Platform Admin
with `role_operator`). Slots with the same endpoint, execution and protocol
share one provider; an existing provider or model revision with the same
values is reused. A slot is bound only after its probe succeeds; after a
failed probe the slot keeps its current binding (or stays empty) and the script
exits non-zero. The new model revision stays registered, unbound. Running it again
with the same variables changes nothing. API keys are never printed.
## Assistant working context

In **Quản trị AI**, set **Giới hạn ngữ cảnh làm việc (token)** to an
integer from 4,096 through 131,072. The installation-wide default is
16,384 input tokens. Choose a limit that leaves room for the configured
`output_tokens` and provider overhead, especially if your model has
a smaller context window.

The Assistant counts the serialized instructions, messages and tools
using bundled model metadata and a local tokenizer for verified models
when available. It reserves room for output and framing where it knows
the model window. Otherwise it estimates from serialized UTF-8 bytes
and framing overhead. The estimate can differ from the provider's
tokenizer. The model revision's exact JSON `input_chars` limit and its
`output_tokens` limit still apply. If the provider rejects a request
after a possible send, the gateway records the operation as uncertain
and never sends it again. See [Assistant behavior](../../reference/rag/answers.md).

## Slow providers

Each model call has a time limit. A hosted model can be much slower than
the defaults allow, and a free hosted tier is often the slowest: some
embedding models take 35 to 45 seconds per call. A call that exceeds its
limit is recorded as uncertain and is never sent again. The symptoms are:

- the synthetic probe ends `UNCERTAIN`;
- indexing stops with `MODEL_CALL_UNCERTAIN` and waits for an authorized
  retry with `accept_uncertain`;
- the Assistant returns `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN` if a
  query embedding may have been sent and its outcome is unknown.

Set the limits in the AI environment file and recreate `cap-ai` and
`cap-ai-worker`. Both services read both settings at start-up and refuse
to start with a value outside the range.

| Setting | Default | Range | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | over 0, up to 120 | Interactive calls: Assistant answers, query embedding and reranking during search, and the LLM and RERANKER probes |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | over 0, up to 180 | Worker calls: embedding and picture captions during indexing, and the EMBEDDING and VLM probes |

The query embedding of an Assistant turn or a search is interactive, so
`AI_MODEL_TIMEOUT_SECONDS` must also cover the embedding model's latency;
for a model that answers in 45 seconds, use 60. The upper bounds follow
the other time budgets: an Assistant turn must finish within 200 seconds
across all its calls, and a worker task stops after 240 seconds. Raising a
limit does not add retries.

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

Run `make test-ai` with Docker, uv, Tesseract Vietnamese
(`tesseract-ocr-vie`) and a Vietnamese-capable font (`fonts-noto-core` or
equivalent) installed. It provisions a disposable PostgreSQL instance and
exercises API, authorization, broker recovery, real PDF and Markdown
ingestion, Vietnamese OCR, table structure, retrieval and deterministic model
paths. Verify the deployed provider separately with a synthetic probe.

Docling uses pinned offline layout and TableFormer assets and Tesseract in the
worker; no model asset or parser service is fetched at runtime.
The worker processes one task at a time and limits each input to 20 MiB,
each PDF to 100 pages, and each document to 512 chunks. Optional visual
indexing is bounded to four figures per document, each a 1 MB, 512 px PNG;
the VLM route is the only egress for an image. ClamAV admission
and format, size and checksum checks apply before parsing. A parser
compromise can expose worker privileges. See [ADR 0011](../../adr/0011-python-intelligence-runtime.md).
