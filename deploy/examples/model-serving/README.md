# Example: local models with Ollama and Infinity

**This is a reference example, not part of OpenDX-OS.** OpenDX-OS neither
provides nor requires model serving: the organization chooses its models and
runs them itself (a hosted provider, its own inference platform, or a runtime
like these), then registers the endpoint in Workspace AI Management. These two
standalone Compose projects show one way to try the AI features on a single
host. They are not services in the repository's `compose.yaml` or
`compose.rag.yaml`, and the platform and the AI services run without them.

| Runtime | Directory | Compose project | Serves |
| --- | --- | --- | --- |
| Ollama | `ollama/` | `opendx-model-ollama` | LLM, EMBEDDING, VLM through the OpenAI-compatible API (`openai` protocol) |
| Infinity Python/v2 | `infinity/` | `opendx-model-infinity` | RERANKER through `/rerank` |

Both publish to `127.0.0.1` by default. That is suitable for host-side
diagnostics only; `cap-ai` and `cap-ai-worker` need a private host or VPN address.
Neither API authenticates by default, so do not publish it publicly. Set
`COMPOSE_PROJECT_NAME` in the environment or `.env` when several deployments
share a host.

In either directory, `./models.sh init-env` creates `.env` from `.env.example`
and preserves an existing `.env`. Edit that file before `run` to customize the
bind address or port.

## Ollama

```bash
cd ollama
./models.sh init-env
# Edit .env if OpenDX-OS needs to reach Ollama over a private network.
./models.sh run qwen3:1.7b
./models.sh run-all qwen3:1.7b qwen3-embedding:0.6b
./models.sh list
```

`./models.sh run <model>` starts Ollama and pulls one model.
`./models.sh run-all <model> [model...]` starts Ollama and pulls several, for
example an LLM plus an embedding model; add `granite3.2-vision:2b` to also serve
a VLM. Choose a chat model that supports tool calls and an embedding model with
a known vector dimension. Ollama loads each model into memory when requested.
`OLLAMA_NO_CLOUD=1` keeps the runtime on local weights.

```bash
./models.sh down  # Remove the container and keep the ollama-models volume.
./models.sh up    # Start Ollama with the saved models.
```

## Infinity v2 (RERANKER)

```bash
cd infinity
./models.sh init-env
# Edit .env if OpenDX-OS needs to reach Infinity over a private network.
./models.sh run mixedbread-ai/mxbai-rerank-xsmall-v1
docker compose logs -f infinity  # Follow startup. Press Ctrl+C to exit the log view.
./models.sh list                 # Run after Infinity finishes loading the model.
./models.sh down                 # Remove the container and keep the model cache.
./models.sh up                   # Restart with the saved selection.
```

`./models.sh run <model-id>` saves the selection as `INFINITY_MODEL_ID` in
`.env` and starts Infinity. It creates `.env` from `.env.example` when needed.
An empty selection fails before the container starts. The runtime fetches the
selected model on first start and caches it in the `infinity-models` volume.
Later restarts reuse the cache. The `0.0.80-cpu` image is amd64-only. On arm64,
set `INFINITY_IMAGE=michaelf34/infinity:0.0.80` (same
release, CPU-only PyTorch) or run amd64 under emulation. For a fully offline
start from a warmed cache, add `HF_HUB_OFFLINE=1` to the service environment in
a local override and verify that no fetch occurs. The project sets
`INFINITY_TRUST_REMOTE_CODE=false`.

## Optional NVIDIA GPU

The scripts use the base CPU configurations. To enable NVIDIA GPU access, use
the merged Compose files for startup and subsequent lifecycle commands. Set
`INFINITY_MODEL_ID` in `.env` before starting Infinity. For Ollama, pull each
selected model with `docker compose -f compose.yaml -f compose.gpu.yaml exec
ollama ollama pull` followed by the model name.

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d
docker compose -f compose.yaml -f compose.gpu.yaml stop
docker compose -f compose.yaml -f compose.gpu.yaml start
```

Ollama uses the same image with a device reservation. Infinity uses the
CUDA-enabled image of the same `0.0.80` release and selects `--device cuda`.

## Licensing and safety

The pinned runtime images are MIT-licensed upstream projects: `ollama/ollama`
and the Infinity Python/v2 server. Infinity v3 uses a different, restricted
license and is not used here. Model weights have their own licenses: check every
selected model before use. This repository does not distribute weights.

The default bind is loopback. Set `OLLAMA_BIND_ADDRESS` or
`INFINITY_BIND_ADDRESS` to a private address reachable from both AI services,
restrict ingress, and verify the actual listener. For authenticated remote
access, use a separately managed authenticated TLS proxy or VPN; none is
bundled here.

## Full guide

Private networking, provider registration, probes, slot binding, offline
behavior and qualification are in the repository's canonical guide:
[Model answers](../../../docs/tasks/administer/ai-models.md#example-run-models-locally).

The commands above work on `linux/amd64` when this directory is copied to another
server; on arm64 set the Infinity image as noted above. The static contracts are
in `tests/test_model_serving.py`; CI never pulls weights or starts these
containers.
