---
title: Verification
description: Available runners, evidence, and status vocabulary.
diataxis: how-to
status: active
last_reviewed: 2026-12-05
---

# Verification and evidence

Choose checks for the requested output and the affected behavior. Before you
edit, identify the contract and its producers and consumers. After you edit,
check scope, consistency, syntax, links, and [source hygiene](source-hygiene.md).
For code changes, use focused behavior checks rather than tests that repeat
implementation text.

| Work | Evidence needed |
| --- | --- |
| Design or documentation | Consistent contracts and examples, consumer impact, links, relevant parser/format checks, acceptance scenarios, and open implementation decisions |
| Implementation | Relevant build/static checks, behavior tests, affected [S01–S08](../reference/security/acceptance.md#eight-mandatory-acceptance-groups), and necessary integration checks |
| Release | Implementation checks, all S01–S08 groups, artifact checks, and installation from the archive on the release revision |

A documentation change doesn't require building future services. A required
implementation check that wasn't run is an evidence gap; a missing mandatory
release check prevents a readiness conclusion.

## Available runners

Run commands from the repository root unless a working directory is shown. Check
the current `Makefile`, module manifests, and prerequisites first.

| Check | Working directory | Command | Prerequisites and limits |
| --- | --- | --- | --- |
| Repository hygiene | Root | `make check-hygiene` | Python 3; required metadata files, SPDX headers, and text encoding |
| Tier boundaries | Root | `make check-architecture` | Python 3; static check that Tier 1 and Tier 2 runtime code does not name Tier 3 applications |
| Static contracts | Root | `python3 -m unittest discover -s tests -v` | Python 3 and PyYAML; source/fixture checks, not live database authorization |
| Operator unit tests | `operator/` | `go test ./...` | Go version/dependencies from `go.mod` |
| Capability unit tests | `capabilities/` | `go test ./...` | Go version/dependencies from `go.mod` |
| Operator integration | `operator/` | `make test-integration` | `TEST_DATABASE_URL` naming a disposable PostgreSQL 17 test database; Hasura is a local fake |
| Operator CRD schema | `operator/` | `make test-envtest` | Downloads envtest binaries (kube-apiserver, etcd) into `operator/bin/` |
| Operator controller lifecycle | `operator/` | `make test-controller` | envtest plus `TEST_DATABASE_URL`; Hasura is a fake modelling `export_metadata` |
| Operator on a real cluster | Root | `scripts/k8s/dev-cluster.sh up` then `demo` | Docker, kubectl, kind; real PostgreSQL and Hasura in a disposable kind cluster; no Keycloak, Kestra, or capabilities |
| Keycloak conformance | Root | `python3 scripts/integration/keycloak_conformance.py` | A disposable Keycloak serving `platform/keycloak/realm-export.json`; the workflow starts it with `docker run` |
| UI tests and build | `workspace-ui/` | `npm test` then `npm run build` | Node/npm and installed dependencies from `package.json`/lockfile |
| Combined available suites | Root | `make test` | Runs the groups supported by the checkout; skips UI when `workspace-ui/node_modules/` is missing, and fails instead when `CI=true` |

`.github/workflows/k8s-integration.yml` runs the envtest and kind checks above:
`make -C operator test-envtest`, `test-controller` against PostgreSQL, and
`scripts/k8s/dev-cluster.sh up`/`demo` on a disposable kind cluster.

Inspect the tests before you attribute S01–S08 coverage. Neither a `make test` result nor
static DDL assertions establish live PostgreSQL/Hasura behavior, concurrency,
event delivery, or complete acceptance coverage. Integration verification must
identify the test, environment, and observed behavior for each affected group.
The Python AI suite runs separately from the Go capability module.

## Stack test scripts

These scripts check a running Compose stack (the platform stack layer of the
release test plan). After `docker compose -f deploy/compose/compose.yaml up -d`,
run them from the repository root: the checkout or the installed directory. They
find the stack as Compose does (`COMPOSE_PROJECT_NAME` and the ports in
`deploy/compose/.env`), and a variable exported in the shell wins over that file,
so unset stale exports such as `POSTGRES_PORT` first. Each script can also check
another installation through the variables in the last column.

`scripts/test-rag.sh source` needs a stack made for it, because it writes
fixture rows and refuses a database whose name does not contain `test`. Start
it on a new Compose project and volumes:

```sh
scripts/init-env.sh
sed -i 's/^POSTGRES_DB=.*/POSTGRES_DB=dxos_test/' deploy/compose/.env  # before the first start
echo COMPOSE_PROJECT_NAME=dxos-rag-test >> deploy/compose/.env
sed -i 's/^RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=.*/RAG_APP_KNOWLEDGE_UPLOAD_ENABLED=true/' deploy/compose/.env
docker compose -f deploy/compose/compose.yaml up -d --build
scripts/seed-demo.py seed
# Apply the procurement policy from the application knowledge guide.
scripts/test-rag.sh source
```

For the app fixture, apply the
[procurement application knowledge policy](../tasks/administer/application-knowledge.md)
with its `cap-ai` dependency before the probe. Use fixture models or leave model
slots unset. The source gate does not require model calls.

Without `TEST_DATABASE_URL` the script signs in as `an.nguyen`, `binh.tran` and
`quan.tri` through the temporary client that `seed-demo.py` uses, grants them
the library role, and runs the probe in a container on the stack network that
installs Python and `websocket-client` from the Alpine package mirror.

| Script | What it checks | Inputs for the Compose stack | Inputs for another installation |
| --- | --- | --- | --- |
| `scripts/test-compose.sh` | Services healthy, runtime role logins, applications Ready, HTTP entry points | `deploy/compose/.env`; `WAIT_SECONDS` (default 300) | Compose only |
| `scripts/test-identity.sh` | OIDC discovery; the gateway refuses spoofed identity headers | `KEYCLOAK_PORT` (or `OIDC_ISSUER_URL`) and `APISIX_GATEWAY_PORT` from `deploy/compose/.env` | `OIDC_ISSUER_URL`, `APISIX_URL` |
| `scripts/test-platform.sh` | Platform schema and SQL contract assertions on an empty database | None: it creates a scratch database `contract_test_<pid>` in the stack's PostgreSQL and drops it at exit | `TEST_DATABASE_URL`, an empty disposable PostgreSQL 17 database whose login may create schemas; needs `psql` |
| `scripts/test-supporting-services.sh` | S3 answers `AccessDenied`, the Kestra API `401`, ClamAV `PONG` | None: it probes from a container on the stack network (S3 and ClamAV are not published), which installs Python from the Alpine package mirror | `S3_ENDPOINT`, `CLAMAV_ADDRESS` (`host:port`) and `KESTRA_URL` (a Kestra API URL); Python 3 |
| `scripts/test-rag.sh source` | Personal and app originals, attachment and metadata isolation, revoked grants and subscriptions, private storage, scanner | A stack prepared above. Leave `TEST_DATABASE_URL` unset | `TEST_DATABASE_URL` (a name containing `test`) and the `RAG_TEST_*` variables in [acceptance](../reference/security/acceptance.md#native-private-source-qualification); Python 3 with `websocket-client`, `psql` 17 |

## Continuous integration

`.github/workflows/ci.yml` runs on pull requests and pushes to `main`. Each job
name below is the check name to require in branch protection. The workflow has no
`paths` filters: a filtered required check stays pending and blocks a pull
request. The Go jobs read the Go version from each module's `go.mod`.

| Job | What it runs | Services | Reproduce locally |
| --- | --- | --- | --- |
| `hygiene` | `make check-hygiene` | none | `make check-hygiene` |
| `architecture` | `make check-architecture` | none | `make check-architecture` |
| `backend (operator)`, `backend (capabilities)` | `go vet ./...`, `go test -race -count=1 -covermode=atomic ./...` with coverage written to `$RUNNER_TEMP`, then `CGO_ENABLED=0 go build ./...` | none | `cd <module> && go vet ./... && go test -race -count=1 ./... && CGO_ENABLED=0 go build ./...` |
| `lint (operator)`, `lint (capabilities)` | golangci-lint v2.15.0 with the root `.golangci.yml` (errcheck, govet, ineffassign, staticcheck, unused) over the whole module | none | `cd <module> && golangci-lint run --config ../.golangci.yml` |
| `unit-test` | `python3 -m unittest discover -s tests -p 'test_*.py' -v` | none | `python3 -m pip install pyyaml && python3 -m unittest discover -s tests -p 'test_*.py' -v` |
| `ui` | `npm ci`, `npm test`, `npm run build` in `workspace-ui/` | none | `cd workspace-ui && npm ci && npm test && npm run build` |
| `integration` | `scripts/test-platform.sh`; `TestBackupRestoreDatabase` with the PostgreSQL 17 client from the PostgreSQL apt repository, failing if it is skipped; `go test -tags=integration -p 1 -count=1 ./...` in both modules, then the same pair again against one server | `pgvector/pgvector:pg17`, superuser login, database name containing `test`, passwordless host auth for test roles | see below |
| `ai` | Locked Python dependencies, Ruff, and the focused AI suite | Disposable PostgreSQL with PGMQ and pgvector, Docling, and Tesseract | `make test-ai` |

The Go jobs publish a coverage total in the job summary. Every job that runs a
suite also runs `.github/actions/assert-clean-tree`, which fails if the suite
modified tracked or untracked files.

Other workflows cover external services and security scans:

| Workflow | What it verifies |
| --- | --- |
| `keycloak-conformance.yml` | Imports the shipped realm into a disposable Keycloak and checks discovery, JWKS, the `dxos-runtime` audience mapper, token claims from `dxos-portal`, and wrong-password rejection |
| `ai-live.yml` | Drives the real Model Gateway (real LiteLLM client, destination guard, and PostgreSQL ledger) toward a real Ollama model, with a proxy injecting 500/503, timeouts, and resets, and asserts the retry counts on the wire and the ledger state |
| `release-gate.yml` | Negative tests for the archive gate, then packages a real archive, verifies it, and checks its checksum and install script |
| `security.yml` | Trivy `fs` and `config` scans that fail on HIGH or CRITICAL findings (accepted findings are listed with a reason in `.trivyignore.yaml`), gitleaks, and govulncheck for both Go modules, which fails on a reachable vulnerability |
| `images.yml` | Trivy scan of every built image before it is pushed ([images and release](#images-and-release)) |
| `codeql.yml` | CodeQL analysis of the Go, JavaScript/TypeScript and Python code |

The integration tests create and drop one database per test, so the login must be
a superuser, the URL must name a database containing `test` (the harness rejects
other names), and packages must run with `-p 1` because PostgreSQL roles are
cluster-global. Knowledge and model tests log in as the runtime roles they create,
which have no password, so the disposable server accepts passwordless host
connections. Reproduce the job with a disposable server:

```sh
docker run -d --name ci-pg -e POSTGRES_USER=postgres \
  -e POSTGRES_PASSWORD=ci-local -e POSTGRES_DB=postgres_test \
  -e POSTGRES_HOST_AUTH_METHOD=trust \
  -p 5432:5432 pgvector/pgvector:pg17
export TEST_DATABASE_URL='postgres://postgres:ci-local@localhost:5432/postgres_test?sslmode=disable'
# The job's provisioning step: platform schemas, then the cluster runtime roles.
scripts/ci/provision-test-db.sh
(cd operator && go test -tags=integration -p 1 -count=1 ./...)
(cd capabilities && go test -tags=integration -p 1 -count=1 ./...)
# Needs pg_dump, pg_restore and psql 17 first on PATH.
python3 -m unittest tests.operations.test_installation.TestBackupRestoreDatabase -v
```

Run `actionlint .github/workflows/*.yml` after editing a workflow; it checks
syntax, expressions, and the declared permissions. A local `make test` is not CI
evidence: the `backend` jobs add the race detector, and the `integration` and `ai`
jobs need their own environment.

## Images and release

`.github/workflows/images.yml` builds the nine image targets in
[releasing](releasing.md#4-review-the-generated-assets). Each image is
scanned with Trivy before anything is pushed, and the job fails on a HIGH or
CRITICAL finding that has a fixed version (`.trivyignore.yaml` applies). Pull
requests build and scan without pushing; pushes to `main` and `v*` tags publish
to `ghcr.io/nguyentin05/<image>` and attest the image digest.
`.github/workflows/release.yml` runs only when a `v*` tag is pushed. It
rejects a tag that is not an ancestor of `main`, warns when the tag is
lightweight, packs the source tree, runs the archive gate, generates a CycloneDX
SBOM and `SHA256SUMS`, attests both, and attaches the assets to a release. It
never publishes the release.

Reproduce the local parts:

```sh
actionlint .github/workflows/*.yml
scripts/package_release.sh 0.2.0-local
scripts/release/verify-archive.sh dist/dxos-open-core-0.2.0-local.tar.gz
scripts/release/test-verify-archive.sh
docker buildx build --platform linux/amd64 -f capabilities/ai/Dockerfile \
  --build-context legal=. -t opendx-cap-ai:local capabilities/ai
docker buildx build --platform linux/amd64 -f workspace-ui/Dockerfile \
  --build-context legal=. -t opendx-workspace-ui:local workspace-ui
```

Dispatch the image workflow, push a tag for the release workflow, and verify a
downloaded artifact:

```sh
gh workflow run images.yml
gh attestation verify dxos-open-core-X.Y.Z.tar.gz --repo nguyentin05/opendx-os
gh attestation verify oci://ghcr.io/nguyentin05/opendx-operator:X.Y.Z --repo nguyentin05/opendx-os
```

A local image build proves that the Dockerfile target resolves; it doesn't prove the
registry push, attestation, SBOM, or release upload. Review the assets of the
draft release before publishing it.

## Architecture review

An architecture review checks the tier boundaries in
[Architecture](../concepts/architecture/index.md) against the running system:

- Plug in an application beyond the three examples without editing Core.
- Keep the runtime serving while the Operator is stopped.
- Disable a capability and confirm that only its features stop.
- Reconcile applications that share resources.
- Look for circular dependencies and for domain logic in shared code.

Report each finding with its location, failure scenario, impact, and fix
direction, as described under [Recording results](#recording-results).

## Recording results

Record the scope, command or review action, working directory, revision/artifact,
and result. Use these statuses:

- **PASS:** executed with evidence of success.
- **FAIL:** executed with an observed failure; include the error.
- **NOT_RUN:** applicable but not executed; include the reason or prerequisite.
- **NOT_APPLICABLE:** outside the scope; explain why.

After a relevant change, rerun the affected checks. Preserve the distinction
between static evidence and runtime behavior. A hand-off or PR describes the
change and rationale, affected consumers, results, remaining gaps, and open
decisions. Review findings include a location, failure scenario, impact, and fix
direction; distinguish contract defects from unimplemented requirements.

The Python AI suite uses `make test-ai` with disposable PostgreSQL,
PGMQ, Docling, and a fake model provider. Run a synthetic provider probe
for each deployed protocol you need. The Core source gate remains
`scripts/test-rag.sh source`; see [stack test scripts](#stack-test-scripts).
