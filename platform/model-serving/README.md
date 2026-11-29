# Optional local model serving

Two standalone Compose projects for self-hosted Tier 1 inference. They are not
services in the repository's `compose.yaml` or `compose.rag.yaml`: the platform
and the AI services start and run without them.

| Runtime | Directory | Compose project | Serves |
| --- | --- | --- | --- |
| Ollama | `ollama/` | `opendx-model-ollama` | LLM, EMBEDDING, VLM through the OpenAI-compatible API |
| Infinity Python/v2 | `infinity/` | `opendx-model-infinity` | RERANKER through `/rerank` |

Both publish to `127.0.0.1` by default. That is suitable for host-side
diagnostics only; `cap-ai` and `cap-ai-worker` need a private host or VPN address.
Neither API authenticates by default, so do not publish it publicly. Override a
project name with `docker compose -p <name>` when several deployments share a
host.

## Ollama

```bash
cd ollama
cp .env.example .env
docker compose up -d
docker compose exec ollama ollama pull <chosen-llm>
docker compose exec ollama ollama pull <chosen-embedding-model>
docker compose exec ollama ollama pull <chosen-vlm>   # optional
docker compose exec ollama ollama list
```

Choose a tool-capable chat model for the Assistant, a model whose vector
dimension you know for EMBEDDING, and an image-capable chat model for VLM.
`OLLAMA_NO_CLOUD=1` keeps the runtime on local weights.

Lifecycle:

```bash
docker compose stop
docker compose start
docker compose down       # keeps the named volume
docker compose down -v    # deletes cached weights
```

## Infinity v2 (RERANKER)

```bash
cd infinity
cp .env.example .env
# edit .env: INFINITY_MODEL_ID=<model-id-or-local-path>
docker compose up -d
docker compose logs -f infinity
curl http://127.0.0.1:7997/health
curl http://127.0.0.1:7997/models
```

`INFINITY_MODEL_ID` is required; an empty selection fails before the container
starts. The runtime fetches only that model on first start and caches it in the
`infinity-models` volume. Later restarts reuse the cache. The `0.0.80-cpu` image
is amd64-only; on arm64 set `INFINITY_IMAGE=michaelf34/infinity:0.0.80` (same
release, CPU-only PyTorch) or run amd64 under emulation. For a fully offline
start from a warmed cache, add `HF_HUB_OFFLINE=1` to the service environment in
a local override and verify that no fetch occurs. The project sets
`INFINITY_TRUST_REMOTE_CODE=false`.

## Optional NVIDIA GPU

Merge the override for both start and lifecycle commands:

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

## Canonical guide

Private networking, provider registration, probes, slot binding, offline
behavior and qualification are in the repository's canonical guide:
[Model answers](../../docs/guides/knowledge/models.md#optional-local-model-serving).

The commands above work on `linux/amd64` when this directory is copied to another
server; on arm64 set the Infinity image as noted above. The static contracts are
in `tests/test_model_serving.py`; CI never pulls weights or starts these
containers.
