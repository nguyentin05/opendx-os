---
title: AI models and providers
description: Register hosted or local model providers, bind model slots, control what is sent, and tune timeouts.
diataxis: how-to
status: active
last_reviewed: 2026-12-08
---

# AI models and providers

Goal: connect the AI services to the models that your organization chooses, and
control what is sent to them.

OpenDX-OS doesn't provide or require model serving. The organization chooses
its models and runs them itself: a hosted provider, its own inference platform,
or a self-hosted runtime. You can register any endpoint that speaks the
protocols in [Configure a model in Workspace](#configure-a-model-in-workspace).
The organization also owns the hardware, scaling, authentication, and model
licenses. For the design, read
[Intelligence](../../concepts/intelligence/index.md).

## Before you begin

- You need the platform role `role_operator`. These pages call its holder the
  *platform operator*. Only that role sees **Quản trị AI** (AI Management) in the
  sidebar ([Users and roles](users-and-roles.md)). **Quản trị AI** is the one
  screen for everything on this page.
- The AI services (`cap-ai` and `cap-ai-worker`) must be running before any
  step on this page. To start them with `make ai-up`, see
  [Compose installation](#compose-installation) at the end of this page.
- You need the provider's base URL and, for a hosted provider, an API key. To run
  models on your own host, see
  [Example: run models locally](#example-run-models-locally).

## Configure a model in Workspace

The platform has four model *slots*. Each slot holds at most one active model:

| Slot | Purpose | Protocol (**Giao thức**) | Required? |
| --- | --- | --- | --- |
| LLM | Assistant and evidence-grounded application answers | `openai` (OpenAI-compatible chat completions) | For the Assistant |
| EMBEDDING | Compatible vectors for indexing and search | `openai` (OpenAI-compatible embeddings) | For a search-ready index ([ADR 0013](../../adr/0013-mandatory-embedding.md)) |
| VLM | Optional image descriptions for indexing | `openai` (OpenAI-compatible chat with image inputs) | No |
| RERANKER | Optional candidate reranking | `cohere` (Cohere v1 rerank) or `infinity` (Infinity rerank) | No |

The API accepts exactly `openai`, `cohere`, and `infinity`. An `openai` provider
can't serve RERANKER, and a `cohere` or `infinity` provider serves only
RERANKER.

### Add a hosted provider and bind a model

1. Sign in as a platform operator and choose **Quản trị AI** in the sidebar.
2. Under **Nhà cung cấp** (providers), fill in the form:

    | Field | Enter |
    | --- | --- |
    | **Tên** (name) | A name you'll recognize, for example the provider's name |
    | **Điểm kết nối** (endpoint) | The provider's exact API base URL, such as `https://api.openai.com/v1` |
    | **Nơi xử lý** (where processing runs) | **Bên ngoài** (hosted, `HOSTED`) |
    | **Giao thức** (protocol) | `openai`, or `cohere` or `infinity` for a reranker |
    | **Khóa API** (API key) | The provider's API key |

3. Choose **Thêm nhà cung cấp** (add provider). Expected result: **Đã lưu thay
   đổi.** (changes saved), and the provider appears below the form as
   *name* · *endpoint*. The key is encrypted and never shown again.
4. Under **Mô hình** (models), choose the provider in **Nhà cung cấp**, then
   fill in **Tên mô hình ở nhà cung cấp** (the provider's exact model name) and
   **Mục đích** (purpose: `LLM`, `EMBEDDING`, `VLM`, or `RERANKER`). For
   EMBEDDING, set **Số chiều** (dimension) to the model's actual vector length.
   **Ký tự đầu vào tối đa** (input characters, default 24,000, range 1–4,000,000)
   and **Token đầu ra tối đa** (output tokens, default 1,024, range 1–65,536)
   are optional limits.
5. Choose **Đăng ký mô hình** (register model). Expected result: the model
   appears as *purpose* · *name*. Registering a model also creates its first
   **deployment** to the selected provider. Open **Chi tiết** (details) on a
   model to manage its additional deployments
   ([Manage deployments](#manage-deployments)).
6. Next to the model, choose **Kiểm tra bằng dữ liệu mẫu** (test with sample
   data). The probe is admin-only and sends a fixed sample input. The
   model-row **Probe** tests the revision as a whole; each deployment row in
   **Chi tiết** has its own **Probe** that tests just that deployment. Expected
   result: **Kết quả kiểm tra:** `SUCCEEDED` (test result).
    - `UNCERTAIN`: the request was sent but no valid answer came back. Check the
      model name, the API key, and the time limit
      ([Slow providers](#slow-providers)). The `cap-ai` log records the
      provider's HTTP status.
    - `FAILED_UNSENT`: nothing was sent. Check that the provider is enabled and
      the endpoint is valid.
7. Before you bind a hosted model: binding sends what users type (`QUERY`) to
   the provider at once. Document content stays local until you turn on a
   switch in step 8 ([What is sent to a hosted model](#what-is-sent-to-a-hosted-model)).
   Under **Mô hình đang hoạt động** (active models), choose the model in its
   slot's list. A revision's slot is usable when at least one deployment is
   enabled and its provider is enabled; the registry's **Deployments** column
   shows the active count and `LOCAL` / `HOSTED` scope. Bind only a model whose
   probe ended `SUCCEEDED`; the screen
   doesn't enforce this. Expected result: **Đã lưu thay đổi.** For a hosted
   model, a notice says **Prompt và tài liệu được bật sẽ được gửi tới**
   *provider* (prompts and enabled documents are sent to *provider*).
8. Decide what knowledge may go to the hosted model: see
   [What is sent to a hosted model](#what-is-sent-to-a-hosted-model).

Then confirm that the purpose works from where users use it:

- For **LLM**, ask the Assistant a question that requires `search_knowledge`.
  Verify a grounded answer with a citation you can open.
- For **EMBEDDING**, index a document and verify `embedded_chunks == total_chunks`.
  Run a hybrid search with a paraphrase and confirm a successful query EMBEDDING
  operation and retrieval of the expected document.
- For **VLM**, index a PDF with a recognizable picture. Verify a successful VLM
  operation and a stored `vlm-picture` caption that describes the picture.
- For **RERANKER**, run a hybrid search with multiple candidates. Verify a
  successful RERANKER operation and check that the result order follows its
  ranking.

**Lượt gọi mô hình gần đây** (recent model calls) at the bottom of the screen
lists each call with its purpose, state, and confirmed token counts.

### Manage deployments {#manage-deployments}

A revision can reach a provider through several **deployments** — replicas,
endpoint variants, or distinct API keys — and can mix `LOCAL` and `HOSTED`
providers under the same revision. Open **Chi tiết** (details) on a model to
see each deployment with its provider, execution (`LOCAL` / `HOSTED`), status,
model name, weight, priority, and request/token limits.

A deployment row's status is one of:

- **Đang bật** (enabled): it can serve.
- **Đã tắt** (disabled): the deployment's own switch is off.
- **Provider đang tắt** (provider disabled): its provider is disabled.
- **Provider đã xóa** (provider deleted): its provider no longer exists. The
  row stays visible so you can see why a revision lost a deployment.

To add a deployment, open **Chi tiết** and choose **+ Thêm deployment**. Only
protocol-compatible providers that are not already attached to this revision are
offered: `RERANKER` accepts `cohere` and `infinity`; `LLM`, `EMBEDDING`, and
`VLM` accept `openai`. A disabled provider is marked `(đang tắt)`. Fill in the
provider, an optional **model name tại provider**, and the routing controls,
then choose **Lưu deployment**.

**model name tại provider** overrides the name sent upstream. Leave it empty to
send the revision name; the row then shows **Theo tên revision**. Use it when two
hosts name the same model differently, for example `llama3.3:70b` on Ollama and
`meta-llama/Llama-3.3-70B-Instruct-Turbo` on Together.

**Priority** and **weight** drive routing: a lower priority is tried first, and
weight balances load across the deployments that are available.

To change a deployment, choose **Sửa** (edit) on its row. To pause it without
deleting it, use its switch (**Bật deployment**). To remove it, choose **Xóa**
(delete) and confirm. Removing the last active deployment warns that the slot
will become unavailable.

!!! note "Empty limits keep the current value"
    In the edit form, an empty **RPM** or **TPM** keeps the deployment's current
    limit; the API cannot clear a limit back to unlimited. To set a different
    limit, enter a new value.

The **Triển khai hiện tại** (current deployment configuration) column on the
operation tables shows each call's revision with its current active deployment
configuration. The ledger does not record which deployment served a historical
call, so this column reflects the configuration now, not the deployment that
served the call.

### Register a local provider

Follow the same steps with these differences:

- Set **Nơi xử lý** to **Nội bộ** (local, `LOCAL`) and leave **Khóa API** empty
  unless your runtime requires one.
- The endpoint may use HTTP or HTTPS and must resolve to a private or loopback
  address that both AI containers can reach. See
  [Private networking](#private-networking-and-provider-registration) for the
  Ollama and Infinity values.

### Endpoint rules

No environment allowlist or redeployment is required to register a base URL.

- Hosted providers require HTTPS and must resolve to globally routable
  addresses. Local providers allow HTTP or HTTPS and must resolve to private or
  loopback addresses.
- A hostname may be registered before its DNS or service is available, but every
  dispatch validates the actual resolution.
- The gateway pins a validated address for each operation, verifies HTTPS host
  identity, and rejects redirects, metadata services, non-unicast addresses,
  and mixed DNS answers.
- An endpoint that breaks these rules is refused with **Cấu hình không hợp lệ
  hoặc điểm kết nối không an toàn.** (invalid configuration or unsafe endpoint).
- To replace a destination, register a new provider and model revision.

### Change, stop, or remove a model

- **Stop all dispatch through a provider at once:** expand the provider under
  **Nhà cung cấp**, clear **Đang bật** (enabled), and choose
  **Lưu nhà cung cấp** (save provider). In the same place, **Thay khóa API**
  (replace API key) replaces the key and **Xóa khóa đã lưu** (delete saved
  key) deletes it.
- **Disable one purpose:** choose **Tắt** (off) in its slot under
  **Mô hình đang hoạt động**. A stopped runtime keeps its binding, and its
  operations fail as unavailable.
- **Switch the embedding model:** register the new model with its actual output
  dimension and bind it. Incompatible documents temporarily disappear from
  search; the dispatcher re-embeds saved chunks, and each document returns to
  search as soon as its index is complete.

Uploads and app installations can complete before an embedding model is bound.
Their indexing jobs wait until an EMBEDDING model is active. If that model is
hosted, jobs for each kind of document also wait until its switch is on; a local
model needs no switch. **Lỗi đánh chỉ mục ứng dụng** (application indexing
errors) lists failed application documents; choose **Thử lại** *app* / *source*
to queue one again.

The Assistant requires an active LLM. There is no automatic hosted fallback: no
public-cloud route is selected automatically, and you don't need to bind every
slot. Without a VLM, documents are indexed without picture captions. Without a
reranker, search keeps its existing fusion ranking.

### Qualify rerank scores (optional)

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

## What is sent to a hosted model

!!! warning "Users' questions go to the provider as soon as you bind a hosted model"
    Binding a hosted model in a slot is the decision to send prompts to that
    provider. What users type, such as questions and search text (the `QUERY`
    data class), goes to it at once. No further switch or approval is needed. Only
    document content has switches.

The platform sorts the data in each model call into three classes:

| Class | What it is | Sent to a hosted model when |
| --- | --- | --- |
| `QUERY` | What users type: a question, a search, or the first message used for a conversation title | Always, once a hosted model is bound |
| `PERSONAL` | Content from, or derived from, users' Personal Library documents | **Tri thức cá nhân** is on |
| `APPLICATION` | Content from, or derived from, application knowledge sources | **Tri thức ứng dụng** is on |

The two switches are under **Chính sách xử lý dữ liệu** (data processing policy)
in **Quản trị AI**:

- **Tri thức cá nhân** (personal knowledge, `allow_hosted_personal`)
- **Tri thức ứng dụng** (application knowledge, `allow_hosted_application`)

Both start off. Select a checkbox to turn its class on. Each switch applies to
all four purposes and every app and model revision, so a new hosted revision or
provider needs no new approval. Local models need no switch.

One call can carry more than one class, for example a question with retrieved
passages from both a personal and an application document. Every class in the
call must be allowed; one disallowed class blocks the whole call. A deny rule in
the processing policy blocks a call even to a local model, and a local call
still needs a caller or indexing job that has access now. A provider registration chooses a
destination; it doesn't authorize sending personal or application data.

While an active hosted embedding model can't receive a class, **Quản trị AI**
shows a warning such as **Tài liệu cá nhân đang chờ: bật Tri thức cá nhân…**
(personal documents are waiting: turn on personal knowledge). Denied indexing
waits with `MODEL_PROCESSING_DENIED` and resumes when the class is turned on.
Turning a class off never deletes indexed documents, vectors, or history. See
[Data processing](../../concepts/intelligence/data-processing.md) and
[ADR 0014](../../adr/0014-global-model-processing-policy.md).

## Set up models from the environment

On a demo or test stack that is rebuilt often, `scripts/seed-models.py` repeats
the setup above from environment variables instead of the UI. It's a helper, not
a configuration source: it calls the same AI Management API as the UI, so
endpoint validation, credential encryption, probes, and the audit log are
unchanged, and later changes in the UI stay as they are. On a real installation,
use the UI: the script signs in through a demo mechanism.

**How it signs in.** The script signs in as `AI_SEED_ADMIN` (default
`quan.tri`), which must hold `role_operator`. It uses the password in
`DEMO_PASSWORD` and the Keycloak administrator login (`KEYCLOAK_ADMIN`,
`KEYCLOAK_ADMIN_PASSWORD`), all read from `.env` or the shell. With the
administrator login, it adds a temporary Keycloak client that allows scripted
sign-in, and removes it afterwards. The account's Keycloak password must
therefore equal `DEMO_PASSWORD`.

**Demo accounts.** `scripts/seed-demo.py seed` creates the demo organization:
six Keycloak accounts with the `DEMO_PASSWORD` password, including `quan.tri`
with `role_operator`, `role_auditor`, and `role_hr_admin`; three departments;
and their roles. Run it only on a demo installation, never on a stack that holds
real data.

**Variables.** For each slot `LLM`, `EMBEDDING`, `VLM`, and `RERANKER`, set:

| Variable | Value |
| --- | --- |
| `AI_<SLOT>_MODEL` | The model name the provider serves; a slot without it is skipped |
| `AI_<SLOT>_ENDPOINT` | The provider base URL; `HOSTED` needs HTTPS |
| `AI_<SLOT>_EXECUTION` | `HOSTED` or `LOCAL` |
| `AI_<SLOT>_PROTOCOL` | `openai`, `cohere`, or `infinity` |
| `AI_<SLOT>_API_KEY` | Optional; never printed |
| `AI_EMBEDDING_DIMENSION` | The vector length; required for `EMBEDDING` |
| `AI_<SLOT>_INPUT_CHARS`, `AI_<SLOT>_OUTPUT_TOKENS` | Optional (API defaults 24,000 and 1,024) |
| `AI_ALLOW_HOSTED_PERSONAL`, `AI_ALLOW_HOSTED_APPLICATION` | Optional, `true` or `false`; set the two switches |

The variables live in their own file, `.env.models`, not in `.env`: copy
`.env.models.example` and fill it in. Git ignores `.env.models` because it
holds API keys, and the services never read it. A variable exported in the
shell overrides the file, and `--env-file` selects another file.

Run these commands from the repository root:

```bash
cp .env.models.example .env.models   # then fill in the slots you use
scripts/seed-demo.py seed            # demo installations only: creates the admin account
scripts/seed-models.py --dry-run     # what would change
scripts/seed-models.py
```

Expected result: each slot you set is bound. Slots with the same endpoint,
execution, and protocol share one provider; an existing provider or model
revision with the same values is reused. A slot is bound only after its probe
succeeds. Running the script again with the same variables changes nothing. API
keys are never printed.

If a probe fails, the slot keeps its current binding (or stays empty), and the
script exits non-zero. The new model revision stays registered, unbound.

## Assistant working context

In **Quản trị AI**, under **Cấu hình trợ lý** (Assistant settings), set
**Giới hạn ngữ cảnh làm việc (token)** to an integer from 4,096 through
1,048,576, and choose **Lưu giới hạn ngữ cảnh** (save). The installation-wide
default is 16,384 input tokens. Choose a limit that matches the model's actual
window and leaves room for the configured `output_tokens` and provider
overhead.

The Assistant counts the serialized instructions, messages, and tool schemas offered for that call
using bundled model metadata and a local tokenizer for verified models
when available. It reserves room for output and framing where it knows
the model window. Otherwise it estimates from serialized UTF-8 bytes
and framing overhead. The estimate can differ from the provider's
tokenizer. The model revision's exact JSON `input_chars` limit and its
`output_tokens` limit still apply. If the provider rejects a request
after a possible send, the gateway records the operation as uncertain
and never sends it again. See [Assistant behavior](../../reference/rag/answers.md).

The same `PATCH /api/cap/ai/admin/assistant-settings` record holds the validated
agent limits:

| Setting | Default | Range | Effect |
| --- | --- | --- | --- |
| `tool_inline_result_max_bytes` | 1,024 | 128–65,536 | A completed tool result at or below this size is reused verbatim; a larger result is stored as a compact stub |
| `max_tool_calls_per_turn` | 2 | 1–16 | Tool calls offered and executed one per graph step before the model must answer without tool schemas |
| `recursion_limit` | 12 | 4–40 | LangGraph supersteps allowed for one turn; a lower limit stops the loop earlier |
| `tool_retrieval_limit` | 5 | 1–20 | Passages a knowledge search may return |
| `compaction_trigger_ratio` | 0.80 | 0.50–0.95 | Fraction of either input limit that starts compaction |
| `compaction_target_ratio` | 0.50 | 0.20–0.75 | Fraction of either input limit targeted after compaction; it must be below the trigger ratio |

The current turn always receives the full tool result, and tool calls execute
one at a time. Set `recursion_limit` high enough for the tool-call ceiling:
each tool call costs two graph supersteps, so the minimum is
`2 × max_tool_calls_per_turn + 2`. The default pair (2 calls, 12 steps) is
consistent, and the database and API enforce the invariant. The assistant
settings record is writable only through its narrow column grants.

Compaction runs in the background after a turn is persisted, under a
per-conversation lock and a compare-and-set on the summary cursor; the next
turn still fits its context synchronously. A read-only knowledge search can
reuse a metadata-only ledger entry for one hour after the runtime revalidates
current access, the active document version, embedding readiness, and every
citation.

## Slow providers

Each model call has a time limit. A hosted model can be much slower than
the defaults allow, and a free hosted tier is often the slowest: some
embedding models take 35 to 45 seconds per call. A call that exceeds its
limit is recorded as uncertain and is never sent again. The symptoms are as
follows:

- the synthetic probe ends `UNCERTAIN`;
- indexing stops with `MODEL_CALL_UNCERTAIN` and waits for an authorized
  retry with `accept_uncertain`;
- the Assistant returns `UNAVAILABLE` with `MODEL_CALL_UNCERTAIN` if a
  model call may have been sent and its outcome is unknown.

A provider that answers with a rejection instead (429 without
`insufficient_quota`, 503, or 500/502) is retried at most twice with a short
backoff, all within the call's time limit, before it fails as
`MODEL_UNAVAILABLE`; the rejected call is recorded unsent, so indexing can try
it again later. The synthetic probe sends once and is not retried. A context
window rejection fails at once as `MODEL_INPUT_TOO_LARGE`.

| Setting | Default | Range | Applies to |
| --- | --- | --- | --- |
| `AI_MODEL_TIMEOUT_SECONDS` | 18 | over 0, up to 120 | Interactive calls: Assistant answers, query embedding and reranking during search, and the LLM and RERANKER probes |
| `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` | 120 | over 0, up to 180 | Worker calls: embedding and picture captions during indexing, and the EMBEDDING and VLM probes |

!!! note "A passing EMBEDDING probe doesn't prove that search works"
    The EMBEDDING probe uses the background limit (120 seconds by default), but
    query embedding during interactive search, including search the Assistant calls,
    uses the interactive limit (18 seconds by default). Set `AI_MODEL_TIMEOUT_SECONDS` above the
    embedding model's latency too: for a model that answers in 45 seconds, use
    60.

To change the limits:

1. In the repository root, edit `AI_MODEL_TIMEOUT_SECONDS` and
   `AI_MODEL_BACKGROUND_TIMEOUT_SECONDS` in `.env`, or in the file that
   `AI_ENV_FILE` names if you keep the AI settings separate.
2. Run `make ai-up`. It runs `docker compose up -d`, which recreates `cap-ai`
   and `cap-ai-worker` with the new values. To recreate only those two
   services, run:

    ```bash
    docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
      up -d cap-ai cap-ai-worker
    ```

    If the AI settings live in another file, add `--env-file .env --env-file <file>`.

Expected result: both services start. They read both settings at start-up and
refuse to start with a value outside the range. The upper bounds follow the
other time budgets: an Assistant turn must finish within 200 seconds across all
its calls, and a worker task stops after 240 seconds. Raising a limit doesn't
add retries.

An uncertain operation is never replayed. Use only the documented authorized
retry, with `accept_uncertain` where the ingestion surface requires it; retries
are bounded, not an indefinite loop. See [RAG
authorization](../../reference/rag/authorization.md#model-processing-policy) and
[Verification](../../contribute/verification.md).

## Credentials and model-operation logs

Set one Fernet key in `AI_MODEL_MASTER_KEY` for the API and worker. The
deployment helper generates one. Store it outside the database and back
it up separately from database backups. The UI clears submitted secrets
and reports only whether a credential exists. To rotate the master key,
disable the providers, quiesce the AI services, securely retain the old
backup and key, update the deployment key, and replace each provider
credential through **Quản trị AI** before reenabling dispatch.

**Lượt gọi mô hình gần đây** shows safe outcomes and confirmed token
observations. A durable operation whose network result is uncertain stays
ineligible for replay. See [Model Gateway](../../reference/rag/api.md#model-gateway).

## Example: run models locally

`deploy/examples/model-serving/` is a reference example for trying the AI
features on one host, not a component of OpenDX-OS. It holds two standalone
Compose projects that aren't services in `compose.yaml` or `compose.rag.yaml`.
The platform and the AI services start without them. Each project runs one
unmodified upstream runtime:

| Runtime | Project | Serves | Default image |
| --- | --- | --- | --- |
| Ollama | `opendx-model-ollama` | LLM, EMBEDDING, VLM over the OpenAI-compatible API | `ollama/ollama:0.40.19` |
| Infinity Python/v2 | `opendx-model-infinity` | RERANKER over `/rerank` | `michaelf34/infinity:0.0.80-cpu` |

You don't need Infinity to use Ollama. Check the license of every model you
select ([Model licenses](#model-licenses)).

### Run Ollama

Start the project and pull the models that you chose:

```bash
cd deploy/examples/model-serving/ollama
cp .env.example .env
docker compose up -d
docker compose exec ollama ollama pull <chosen-llm>
docker compose exec ollama ollama pull <chosen-embedding-model>
docker compose exec ollama ollama pull <chosen-vlm>   # optional
docker compose exec ollama ollama list
```

Expected result: `ollama list` shows the pulled models.

The project publishes `127.0.0.1:11434` by default and sets `OLLAMA_NO_CLOUD=1`
so that only local weights are used. Don't replace a model with a cloud alias.
Models persist in the `ollama-models` volume. Publish another host interface
only as described in [Private networking](#private-networking-and-provider-registration).

To stop, start, or remove the project, run:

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
the container starts, so nothing is downloaded implicitly. Set it, start the
project, and check its health:

```bash
cd deploy/examples/model-serving/infinity
cp .env.example .env
# edit .env: INFINITY_MODEL_ID=<model-id-or-local-path>
docker compose up -d
docker compose logs -f infinity
curl http://127.0.0.1:7997/health
curl http://127.0.0.1:7997/models
```

Expected result: `/health` answers and `/models` lists the selected model. The
runtime fetches only that model on its first start and caches it in
`/app/.cache` in the `infinity-models` volume. Later restarts reuse the cache.

- The `0.0.80-cpu` image is published for `linux/amd64` only. On arm64, set
  `INFINITY_IMAGE=michaelf34/infinity:0.0.80` (the same release, CPU-only
  PyTorch on arm64), or run the amd64 image under emulation.
- For an offline start from a warmed cache, add `HF_HUB_OFFLINE=1` to the
  service environment in a local Compose override, and verify that no fetch
  occurs.
- To pin a model revision, add the supported `--revision <commit>` argument to
  the service command in a local override.
- To use local artifacts, mount their directory and set `INFINITY_MODEL_ID` to
  the mounted path.

The project sets `INFINITY_TRUST_REMOTE_CODE=false`; don't enable remote model
code. Lifecycle and GPU commands are the same as for Ollama, with
`-f compose.gpu.yaml` selecting the CUDA image and `--device cuda`.

### Private networking and provider registration

The default host publication is loopback only. That suits host-side
diagnostics, not the AI services: inside `cap-ai` and `cap-ai-worker`,
`localhost` and `127.0.0.1` name the container itself.

1. Choose a private address reachable from both containers. On one host, bind a
   real private host or bridge address; on separate servers, bind a private
   interface or VPN address and allow only authorized clients. Set
   `OLLAMA_BIND_ADDRESS` or `INFINITY_BIND_ADDRESS` and, if needed, the host
   port, then recreate the project (`docker compose up -d`).
2. Restrict ingress with the host firewall or private network. Docker-published
   ports can bypass a frontend firewall, so verify the actual listener instead
   of assuming a proxy protects it.
3. Neither runtime API is an authentication boundary by default. Don't publish
   it publicly. For authenticated remote access, use a separately managed
   authenticated TLS proxy or VPN; this repository ships neither.

Run bounded diagnostics from both AI services, replacing the address. They
prove connectivity; they aren't dispatch paths.

```bash
# From the repository root. If the AI stack uses custom env files, pass the same --env-file options.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml exec cap-ai-worker \
  python -c "from urllib.request import urlopen; print(urlopen('http://<private-host>:11434/api/version', timeout=5).read().decode())"
```

Use `http://<private-host>:7997/health` for Infinity. A successful probe from
one service doesn't prove the other path. Ollama `/api/version` proves the
server is up, not that a model is loaded; Infinity `/health` is available after
startup loads the selected model.

Then register the providers and models as in
[Configure a model in Workspace](#configure-a-model-in-workspace), with these
values:

| Slot | Provider | **Nơi xử lý** | **Giao thức** | **Điểm kết nối** | Model |
| --- | --- | --- | --- | --- | --- |
| LLM | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | tool-capable chat model |
| EMBEDDING | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | embedding model |
| VLM | Ollama | **Nội bộ** (`LOCAL`) | `openai` | `http://<private-host>:11434/v1` | image-capable chat model |
| RERANKER | Infinity v2 | **Nội bộ** (`LOCAL`) | `infinity` | `http://<private-host>:7997` | selected reranker |

The Ollama base includes `/v1`. The Infinity base is the root, with no trailing
slash and no `/rerank`; the gateway appends `/rerank`. Register the exact model
name or tag the runtime serves, and give each purpose its own immutable
revision. Run the probe for every model, then bind each slot independently.

If the gateway rejects the protocol or base URL, capture the minimal request
and review the contract for the locked gateway version.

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

1. Stop or fence `cap-ai` and `cap-ai-worker` before the reset deletes rows.
   Both job dispatch and worker writes must be quiescent.
2. Take a database backup. The reset deletes derived chunks and ingestion jobs;
   it preserves documents, versions, originals, grants, roles, the model
   registry, the operation ledger, conversations, and replay protection.
3. Use the migration database identity (the one `ai-migrate` uses), never the
   API, worker, or broker login. The command refuses a runtime role
   and refuses any database whose name does not end in `_test` unless
   `AI_ALLOW_DESTRUCTIVE_RESET=1` is set deliberately.

```bash
# From the repository root, with the writers stopped.
docker compose -p "${COMPOSE_PROJECT_NAME:-opendx-os-ai}" -f compose.yaml -f compose.rag.yaml \
  stop cap-ai cap-ai-worker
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
a new job with a fresh UUID, no lease, no dispatch, and no error. The fresh UUID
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

## More

### Compose installation

From the repository root, run `scripts/init-env.sh`, then `make ai-up`.
`make ai-up` starts a separate Compose project, `opendx-os-ai` by default, with
`compose.yaml` and `compose.rag.yaml`. It doesn't add the AI services to a
running base stack: the new project has its own empty volumes and publishes
the same host ports. It also creates restricted database, broker, and
service-identity credentials in `.env`.

1. If the base stack runs, stop it with `docker compose down`.
2. Set `COMPOSE_PROJECT_NAME=opendx-os-ai` and
   `COMPOSE_FILE=compose.yaml:compose.rag.yaml` in `.env`, so that later
   `docker compose` commands reach the new project. Otherwise, pass
   `-p opendx-os-ai -f compose.yaml -f compose.rag.yaml` to each command.
3. Run `make ai-up`. Expected result: it ends with
   `[ai-up] Personal Library is available.`
4. The new Keycloak is empty, so seed the demo organization again with
   `scripts/seed-demo.py seed`, or create the
   first platform operator, as described in [Installation](../../get-started/installation.md).

`make ai-up` refuses a database that was created without the `cap_ai` schema.
Other options:

- To use another isolated project, set `COMPOSE_PROJECT_NAME` to a name that
  has no volumes yet, in `.env` or the shell.
- To keep those credentials in a separate file, set `AI_ENV_FILE` to another
  path. The helper fills its empty placeholders. Switching files after the
  database volume exists needs the same credential values or a fresh volume,
  because PostgreSQL applies role passwords only on first initialization.

The overlay builds PostgreSQL
17 with pgvector 0.8.7 and PGMQ 1.13.2 and shares one AI image across the API,
the Celery worker, and the one-shot Alembic service.

For a deployment with your own identities, set the credentials in a
private environment file and combine `compose.yaml` and `compose.rag.yaml`.
The API and worker use separate application database logins, and the broker
has its own restricted login. Only `ai-migrate` receives the deployment
database identity. Configure distinct, verified Keycloak subjects for the
worker and the File Service. To use renewing client credentials, leave
static bearer tokens empty.

Existing Go AI installations require a deliberate cutover. See [Installation and
rebuild](../operate/install-compose.md#rebuilding-an-existing-model-installation).

### Resource expectations

CPU is the default. Memory use and cold-start time depend on the selected
models, context, and host. Weights load on the first start, and the first
request is slower than steady state. A GPU improves latency but doesn't make an
oversized model fit. Size the host for the models that you select; neither
runtime has a universal hardware promise.

### Model licenses

The pinned example images are MIT-licensed upstream projects. Infinity v3 uses a
different, restricted license, and the example doesn't use it. Model weights
keep their own licenses: check the license of every selected model before use.
This repository doesn't distribute weights or claim that every supported model
is open source.

### Verification and parser limits

For developers: run `make test-ai` with Docker, uv, Vietnamese Tesseract
(`tesseract-ocr-vie`), and a Vietnamese-capable font (`fonts-noto-core` or
equivalent) installed. It provisions a disposable PostgreSQL instance and
exercises API, authorization, broker recovery, real PDF and Markdown ingestion,
Vietnamese OCR, table structure, retrieval, and deterministic model paths.
Verify the deployed provider separately with a synthetic probe.

Docling uses pinned offline layout and TableFormer assets and Tesseract in the
worker; no model asset or parser service is fetched at runtime. The worker
processes one task at a time and limits each input to 20 MiB, each PDF to 100
pages, and each document to 512 chunks. Optional visual indexing is bounded to
four figures per document, each a 1 MB, 512 px PNG; the VLM route is the only
egress for an image. ClamAV admission
and format, size, and checksum checks apply before parsing. A parser
compromise can expose worker privileges. See [ADR 0011](../../adr/0011-python-intelligence-runtime.md).
