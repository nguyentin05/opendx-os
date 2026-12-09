# Changelog

All notable changes to **OpenDX-OS (DX-OS Open-Core)** are documented in this
file. Each GitHub release carries the detailed notes; this file is the
repository-level summary for a release.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Changes under `[Unreleased]` move into a dated version section when the release
is published; see [Releasing](docs/contribute/releasing.md).

## [Unreleased]

### Fixed

- AI: earlier answers replayed to the model as conversation history no longer
  carry their `[n](#cite-<chunk id>)` links, which taught the model to copy raw
  chunk UUIDs such as `[25155f46-…]` into new answers instead of writing `[S1]`
  refs.

## [1.1.1] - 2026-12-09

Fixes from the v1.1.0 production Compose test and the EKS install.

### Fixed

- AI indexing: the parse limit is `AI_PARSE_TIMEOUT_SECONDS` (default 140,
  at most 180) instead of a fixed 140 s; a document that runs out of time fails
  with `PARSER_TIMEOUT` and the Knowledge page says to split the file. Picture
  descriptions and embedding stop at the worker task's deadline, and Haystack's
  serialization warnings no longer hide the real error.
- Backup and restore: `scripts/backup.sh` and `scripts/restore.sh` take
  `KEYCLOAK_DATABASE_URL` and dump and replay the `dxos_keycloak` database that
  production Compose uses, so Keycloak accounts are no longer left out of a
  production backup.
- Release archive: `.env.models.example` ships again; the archive prune kept
  only `.env.example`.
- Production Compose: `keycloak-db` retries while PostgreSQL is still starting
  or stopping, so `docker compose restart` no longer leaves it failed.
- Role administration: granting a role that neither the platform nor Keycloak
  defines answers `404`, as documented, instead of `409` "try again shortly".
- `scripts/seed-demo.py admin` signs in again after a grant, since a new role
  reaches Hasura in the next access token (ADR 0017).
- AI: a short citation ref the model styled inside its brackets, such as
  `[**S1**]` in a bold table cell, is now normalized to a numbered citation
  instead of reaching the answer as raw text; the prompt also asks for plain
  refs.

## [1.1.0] - 2026-12-09

### Added

- AI: one model revision can be served by several deployments (providers), each
  with a routing `weight`, a `priority`, optional `rpm` and `tpm` limits and an
  optional `model_name` override, managed from the model admin page and stored
  in `cap_ai.model_deployments`. The Model Gateway spreads calls with
  `litellm.Router` by weight and retries a transient rejection (429 without
  `insufficient_quota`, 500, 502, 503) on another deployment, cooling the
  failing one. An `EMBEDDING` revision keeps exactly one deployment (#303).
- AI: Assistant answers are plain Markdown with inline citations (#287, #292).
  The model cites a short per-turn reference (`[S1]`), and the backend rewrites
  every citation form into numbered `[n](#cite-<id>)` links, drops unknown or
  heading citations and keeps code untouched. The Workspace shows numbered
  chips in the text and an always-visible **Nguồn** list grouped by document
  (#307).
- AI and Workspace: opening a citation shows the original file at the cited
  place: a PDF at the cited page with the cited lines highlighted, or Markdown
  scrolled to the cited section and paragraph. Citations carry `media_type`,
  and a conversation citation names a `read_role` the user holds for the
  document (`cap_ai.source_read_role`, migration `0025`). When the original
  can't be opened, the passage is shown as before (#306).
- AI: the Assistant builds a permission-filtered knowledge catalog each turn,
  and `search_knowledge` searches several authorized scopes in one call (#285).
- AI: a rejected model response is retried a bounded number of times, with
  backoff, only when the provider proves it didn't process the request (#289).
- Workspace: the brand teal theme and a split sign-in page (#305).

- Compose: a production file `deploy/compose/compose.prod.yaml` runs the
  released, versioned images from GHCR
  (`<DXOS_REGISTRY>/opendx-<name>:<DXOS_VERSION>`) instead of building on the
  host, and runs Keycloak in production mode (`start`, `--import-realm`) on its
  own PostgreSQL database `dxos_keycloak`, created by a one-shot `keycloak-db`
  service as the Kubernetes init container does. `DXOS_VERSION`,
  `DXOS_REGISTRY`, `KEYCLOAK_HOSTNAME` and the public origins are documented in
  `deploy/compose/.env.example`. The development stack is unchanged
  ([Production install](docs/tasks/operate/install-compose.md#production-install)).
- Workspace: platform operators create, edit, disable and reset accounts from
  **Người dùng & quyền**, through `dxos-identity` and the Keycloak client
  `dxos-identity-admin`, enabled by `KEYCLOAK_IDENTITY_SECRET`
  ([Manage people](docs/tasks/operate/manage-people.md)).
- Identity (ADR 0017): Keycloak holds role assignments as client roles of
  `dxos-runtime`. The operator copies `core.roles` there with its own client
  `dxos-operator-keycloak` (`KEYCLOAK_OPERATOR_SECRET`) and removes client
  roles that do not start with `role_`. Grants and revocations write Keycloak
  first, and `core.user_roles` is their mirror.

- Kubernetes: the base deploys the Python AI runtime, the same way Compose runs
  its AI runtime. PostgreSQL runs `opendx-postgres` (PostgreSQL 17 with
  pgvector and PGMQ, the base Compose builds), and the one-shot `ai-migrate` Job
  brings `cap_ai` to the image's Alembic head; the `cap-ai` API and
  `cap-ai-worker` hold their Pods on an init container until it does. cap-process
  gets the internal File Service listener on `:8181`, the `RAG_*` settings and
  APISIX routes `/api/cap/ai` as on Compose. `apply.sh` and `dxos-secrets` gain
  the six AI secrets.

### Changed

- Compose: the platform and the Python AI runtime now live in one file,
  `deploy/compose/compose.yaml`, with `deploy/compose/.env` beside it. The AI
  services are always on, so `compose.rag.yaml` and `scripts/ai-up.sh` are gone;
  their secrets come from `.env` like the others. `compose.integration.yaml`,
  `.env.example` and the scripts, tests, workflows and docs follow the new paths.
- Identity: the service and binary `dxos-authz` are renamed `dxos-identity`
  (image `opendx-dxos-identity`). The Compose service, the Kubernetes workload,
  the APISIX route and upstream, the image names, and the scripts follow. The
  PostgreSQL login keeps its name, `dxos_authz`, because applied migrations are
  checksum-verified.
- Hasura runs in JWT mode: it verifies Keycloak tokens itself, reads the
  caller's roles from `resource_access['dxos-runtime'].roles`, and **Làm mới
  quyền** fetches a fresh token.
- Every generated Hasura permission also requires the role in
  `core.user_roles` and an `ACTIVE` account, so revoking a role or disabling an
  account stops data access at once.
- The application registry lists only the access rules and commands of the
  roles the caller holds.
- The application registry moved to `GET /api/registry/apps`.
- The `dxos` realm declares its service clients and `dxos-runtime` in
  `platform/keycloak/realm-export.json`: `dxos-identity-admin` and
  `dxos-operator-keycloak` (with their service-account roles) and `dxos-runtime`
  with `role_member` as the realm's default role. The realm file is imported only
  into an empty store, so a fresh install gets them and an existing Keycloak is
  unchanged. The one-shot `keycloak-directory` service became `keycloak-master`,
  which only tunes the `master` realm.
- `dxos-identity` requires `KEYCLOAK_IDENTITY_SECRET` and refuses to start
  without it; the mode in which it ran without Keycloak administration is gone.
  One Keycloak client now serves account administration, role mappings and the
  account and role mirror, which reads the realm's accounts once per sync.

- Keycloak: the knowledge service clients `dxos-rag-worker` and
  `dxos-file-service` are declared enabled in `realm-export.json`, with their
  secrets resolved from `RAG_WORKER_CLIENT_SECRET` and `RAG_FILE_CLIENT_SECRET`
  in Keycloak's environment at import. Keycloak refuses to start when either is
  empty, and Compose no longer needs an Admin API step to enable the clients.
  The Keycloak conformance check asserts both clients, their environment secrets
  and a client-credentials token.

### Removed

- The Hasura auth webhook (`GET /hasura`) and the `AUTH_MODE` switch: Hasura
  verifies tokens itself in JWT mode, and the webhook-shadow mode is gone.
- `migrate-roles`: `scripts/seed-demo.py` maps role assignments in Keycloak
  directly, and the operator's reconcile keeps the definitions in step.
- The `dxos-directory` Keycloak client and `KEYCLOAK_DIRECTORY_SECRET`: the
  `dxos-identity-admin` client reads the realm's people and role assignments.

### Fixed

- AI: conversation memory skips an assistant turn that was not saved as
  complete and moves on to the next pair (#288).
- Workspace: internal IDs (document, file and record IDs, vector counts) are no
  longer shown, and pages keep their state when the window regains focus (#304).
- Workspace: nginx serves `.mjs` files as JavaScript, so the pdf.js worker
  loads under `X-Content-Type-Options: nosniff` (#306).
- `opendx-postgres` builds pgvector without `-march=native`. The published image
  carried the build machine's AVX-512 instructions, and PostgreSQL crashed with
  `SIGILL` on `CREATE EXTENSION vector` on CPUs without them.

## [1.0.0] - 2026-12-04

### Added

- AI: application knowledge is managed at runtime. An application declares
  `spec.knowledge.application` with `allowedRoles` (read) and `manageRoles`
  (upload, change access, delete); knowledge managers upload PDF or Markdown
  documents in the Workspace Knowledge Center (**Trung tâm tri thức**), choose
  role or per-person access, and follow indexing. Procurement ships a
  knowledge library and the `role_procurement_knowledge_manager` role (#262).
- AI: optional LangSmith tracing of Assistant runs, off by default. Traces
  contain prompts, conversation history and retrieved passages (#275).
- Documentation: a Vietnamese translation of every page. An untranslated page
  falls back to English with a notice, and a translation older than its English
  page says so (#263, #279).
- Benchmarks: the v1.0.0-rc.1 results for suites M, P, L, D and F, published in
  `benchmarks/` with a summary on the performance page (#279).
- Workspace: an AI Control Center for administrators, with model and provider
  management and a live operations view refreshed by polling (#277).

### Changed

- AI: administrators can configure output limits up to 65,536 tokens, input
  limits up to 4,000,000 characters, and an Assistant working context up to
  1,048,576 input tokens. Defaults and lower bounds are unchanged.
- AI: the Assistant is a general-purpose agent. It selects its tools for each
  turn, may answer without citations (for example to explain a limitation or
  ask a clarifying question), and records completed replies as `ANSWERED` and
  failures as `UNAVAILABLE`. New turn responses no longer carry `mode`;
  `NO_EVIDENCE` appears only in stored history (#275).
- Documentation: the site is reorganized into Get started, Concepts,
  Tutorials, Tasks and Reference, and moves to `/opendx-os/docs/` (Vietnamese)
  and `/opendx-os/docs/en/` (English). Old addresses redirect (#263).
- Documentation: the Vietnamese and English READMEs are rewritten around what
  the platform does, its core features, and its Kubernetes operator model,
  with corrected AI and deployment claims and links to the new docs site
  (#283).
- AI: the Assistant reads conversation history strictly in order, runs every
  valid tool call of a reply within a per-turn budget, records tool calls in a
  metadata-only ledger, and compacts memory in the background after the turn
  is saved. The limits are settings in `assistant_settings`. Upgrading applies
  AI migrations 0016–0019 (#280).
- Procurement: the request form no longer offers a pick from the vendor list,
  which nothing used; the list stays for finance (#281).

### Removed

- AI: package knowledge (`spec.knowledge.sources`), its publication outbox and
  the `dxos-knowledge-dispatcher` service. The Operator refuses a manifest that
  still declares `sources`; follow the upgrade steps in
  [Application knowledge](docs/tasks/administer/application-knowledge.md)
  before you upgrade (#262).

### Fixed

- AI: background memory compaction no longer fails on a database transaction
  error, and empty search results are no longer reused (#280).
- Images: the Go runtime images upgrade their Alpine packages, so the image
  scans pass (#272).
- Licensing: the AI image now carries the CDLA-Permissive-2.0 text for the
  TableFormer model weights it bundles, and no longer ships the `uv` build
  tool. `THIRD_PARTY_LICENSES.txt` lists the bundled model weights and matches
  the current Go modules, and `COPYRIGHT.txt` names every bundled npm package
  group, the current base images, the optional model-serving services, and
  the few items whose license is not on the OSI list, with the reason each one
  is acceptable.

## [0.4.0] - 2026-11-30

Upgrading an existing 0.3.0 installation has not been tested, because 0.x
releases are development releases. Back up before you upgrade, or install
0.4.0 on new volumes. The `cap_ai` schema is now created and migrated by the AI
runtime's own Alembic migrations.

### Added

- Kubernetes: the whole platform deploys to any conformant cluster from
  `deploy/k8s`, with example overlays for Amazon EKS, Google GKE, Azure AKS and
  a self-managed cluster. Public host names and the sign-in issuer are set at
  deploy time (#173, #186).
- Kubernetes: Keycloak runs in production mode on PostgreSQL, so accounts are
  included in database backups (#197). Scripts seed the demo organization and
  run the stack checks against a cluster (#196).
- Kubernetes: with the opt-in KEDA overlay, cap-hr, cap-process and ClamAV
  scale to zero while idle and start when a request or pending work arrives
  (#192).
- AI: `cap-ai` is a Python runtime with an API service and an indexing worker.
  Platform operators register providers and models, run a synthetic probe, and
  bind the `EMBEDDING`, `LLM`, `VLM` and `RERANKER` slots in Workspace AI
  Management (#199, #213). Two hosted knowledge switches decide whether
  personal and application documents may be sent to a hosted model; both are
  off by default (#216).
- AI: knowledge becomes searchable when every chunk has a vector from the
  active embedding model, and indexing resumes after a model change (#212).
  Model calls are recorded as durable operations, and an uncertain call is
  never sent again (#136).
- AI: the Assistant keeps conversation memory within an installation-wide
  context limit, gives each conversation a title, and renders Markdown answers
  (#239, #255).
- AI: a second retrieval engine with Vietnamese and English OCR, PDF table
  structure, figure captions, bilingual lexical search, and an optional rerank
  relevance floor (#259).
- AI: optional self-hosted model serving with Ollama and Infinity (#215, #238),
  and `scripts/seed-models.py`, which repeats the AI Management setup from an
  environment file (#258).
- Workspace UI: people and roles administration for platform operators, and
  the cap-hr organization screen (#191).
- Workspace UI: open lists and records update when someone else changes them,
  over GraphQL subscriptions (#200).
- Identity: `dxos-authz` follows Keycloak accounts. Accounts appear before
  their first sign-in, so roles can be granted in advance, and an account
  disabled or deleted in Keycloak is refused after the next sync, even with a
  token that has not expired (#194).
- Observability: services export traces, metrics and logs to an OpenTelemetry
  Collector when an endpoint is set (#204).
- Manifest: an access rule may list `columns: "*"` to cover every column of the
  table (#159).

### Changed

- Compose: `OIDC_ISSUER_URL`, `KEYCLOAK_HOSTNAME` and `DXOS_OIDC_ORIGIN`
  follow `KEYCLOAK_PORT`, and the Keycloak realm's `DXOS_APP_URL` follows
  `WORKSPACE_UI_PORT`, so changing a port in `.env` is enough. A `.env` written
  from an older `.env.example` still pins the first two to `8085`; see
  [other ports](docs/get-started/prerequisites.md#other-ports).
- Compose: the built PostgreSQL and AI images are tagged
  `<project>-postgres:dev` and `<project>-ai:dev` instead of `dxos-postgres:dev`
  and `dxos-ai:dev`, so building another Compose project no longer retags them.
  The next `docker compose up --build` builds the new tag; the old one can be
  removed.
- AI: providers are registered in Workspace AI Management. The
  `AI_HOSTED_MODEL_ENDPOINTS` and `AI_LOCAL_MODEL_ENDPOINTS` deployment
  allowlists are removed with no replacement, and values left in an older
  `.env` are ignored. Re-run each provider's synthetic probe after upgrading
  to confirm its endpoint still resolves inside the required address class.
- AI: `make rag-up` and `scripts/rag-up.sh` are now `make ai-up` and
  `scripts/ai-up.sh`, and the `RAG_ENV_FILE` override is now `AI_ENV_FILE`.
  The helper writes the generated secrets to `.env` with every other setting;
  set `AI_ENV_FILE` to another path to keep them in a separate file.
  An installation created with `.env.rag` must move those values into `.env`
  before the next `make ai-up`, because PostgreSQL applies role passwords only
  on first initialization and a fresh value would not match the existing volume.

- Gateway: rate limits now count per client address on every route (GraphQL
  1,200 per minute instead of 600 per bearer token; see the installation
  guide), a GraphQL request may hold at most 100 selection sets, a stopped
  service answers within about 2 seconds, and only the `dxos` realm is
  forwarded. Cross-origin calls are allowed for `DXOS_APP_URL` only, and
  Hasura no longer sends CORS headers. The Keycloak start-up job turns on the
  wrong-password lockout of the `master` realm.
- Gateway: the rate limits read the client address from `X-Forwarded-For`
  only when the request comes from a trusted proxy, `APISIX_TRUSTED_PROXY`
  in `dxos-public` (the `eks` overlay sets its VPC range). Compose trusts no
  proxy, so requests through the Workspace UI share one allowance.
- Deployment: Compose and Kubernetes pin every third-party image by digest,
  with the same pins on both sides, and the drift check fails when one is
  missing or they differ. Hasura moves to v2.45.12-ce and ClamAV to 1.4.7
  (patch releases); Keycloak is pinned to 26.0.8, the release `26.0` already
  pointed to. On Kubernetes, APISIX, Keycloak and ClamAV now run on a
  read-only root filesystem, with init containers copying the files each one
  rewrites at start into a volume.

### Removed

- The Go AI capability and its hosted-model adapter, replaced by the Python
  runtime (#199).
- Monetary admission for model calls, replaced by durable model operations
  (#136).
- Per-purpose model processing approvals, replaced by the two hosted knowledge
  switches (#216).

### Fixed

- Workflows: a committed command no longer loses its workflow effect when
  Kestra or cap-process fails during delivery. The operator deploys effect
  requests with a retry policy, and cap-process delivers an event again when a
  step its application declares has not run 5 minutes after delivery. After 10
  attempts the event keeps a visible `last_error` and an error is logged (#219).
- Operator: drift repair compares database grants and Hasura permissions with
  the plan in both directions, and removes privileges the plan does not
  declare (#237). The controller records Kubernetes events and closes a
  deployment that was interrupted mid-apply (#231).
- Backup and restore work end to end, including Keycloak, Kestra and object
  storage, and a restore fails when the result does not work (#230).
- The installation and stack test scripts work as documented (#236).
- cap-process: refusals carry a code and the field to correct, and NUL
  characters in user input are refused instead of stored cut short (#242).
- AI: the model call timeout is configurable for slow providers (#232), and
  internal retry options are no longer sent to providers (#214).
- cap-process: workflow effects on one record apply in event order (#154), and
  record history shows authors only to roles that may read `created_by`
  (#155).
- Operator: `NaN` is refused in numeric columns (#179), each refused manifest
  column names its reason (#151), and `dxos-operator version` reports the build
  version (#148).
- A child row refused by its parent's rules reaches the client with a stable
  message (#152).
- Workspace UI: the session survives a reload and attachments keep their names
  (#181), sign-out ends the Keycloak session (#156), names replace user, file
  and device IDs (#177), the record detail page and Assistant drawer are laid
  out properly (#178, #184), and an unreachable gateway fails within seconds
  (#176).

### Security

- Installation generates every credential, including the object-store key
  pair, and secrets stay out of logs (#233).
- Gateway: bounded timeouts, a closed route list, per-client rate limits that
  trust `X-Forwarded-For` only from a configured proxy, a GraphQL selection
  limit, and security response headers (#153, #234, #252).
- Every third-party image is pinned by digest, and APISIX, Keycloak and ClamAV
  run on a read-only root filesystem on Kubernetes (#241).
- The Workspace UI image is rebuilt with OS security fixes and serves security
  headers (#157, #201). The EKS load balancer accepts only modern TLS (#187).
- cap-data requires `DATABASE_URL`, and the test tar extraction filters its
  members (#207).

## [0.3.0] - 2026-11-23

### Added

- Record history: `GET /api/cap/process/records/{app_id}/{table}/{entity_id}/history`
  returns a fixed audit projection for a record the caller may read, and the
  Workspace UI shows it as a `Lịch sử` section on the detail page. Audit
  payloads and hash-chain columns never leave the server (#41).
- Compose: `make rag-up` starts the stack with cap-ai, the personal library and
  the FTS-only Assistant, creating local secrets and renewing the worker, File
  Service and dispatcher tokens with Keycloak client credentials. The realm
  ships those service clients disabled until `rag-up` enables them, and
  Keycloak's public hostname is fixed with `KEYCLOAK_HOSTNAME` so tokens carry
  one issuer.
- Manifest: tables gain an optional `ui.title`, shown in the portal instead of
  the table name, and an optional `ui.inboxActions`, so a record enters the
  "Chờ tôi xử lý" inbox only for the commands that move it forward rather than
  for optional ones such as cancel or reject. Optional `ui.stateLabels` and
  `ui.actionLabels` name states and actions, so the portal no longer keeps
  application-specific labels. The sample applications declare all four.
- Workspace UI: a "Chờ tôi xử lý" inbox derived from each held role's commands
  and the record states those commands start from, with records merged across
  roles and links to the record detail (#42).
- Manifest and runtime: a `complete_work_item` workflow effect that marks a
  record's open work items `DONE` once per event and step (#42).
- AI: a global Workspace Assistant in `cap-ai` and the Workspace UI that answers
  across the application and personal sources the signed-in user can read, with
  owner-only persistent conversations and protected citations; opt-in Compose
  overlays and APISIX routes run `cap-ai` (#103).
- Kubernetes: `DXApplication` gains `spec.interval`, `spec.suspend`, and an
  on-demand `dxos.io/reconcileAt` annotation; the controller ships as its own
  `opendx-dxos-controller` image with envtest and kind integration checks (#106).
- CI: required checks for pull requests, a per-image build matrix that
  publishes to GHCR on `main` and `v*` tags, a tag-driven release workflow that
  packages and attests the source archive, and Release Drafter for release
  notes (#84, #87, #101).
- Security: Trivy, gitleaks, govulncheck, CodeQL, and grouped Dependabot
  updates (#87).
- AI: optional global model registry foundation for knowledge ingestion (#83).

### Changed

- Releases start only from a pushed `vX.Y.Z` tag: the release workflow has no
  manual dispatch and still only drafts the release (#137).
- Compose and the kind manifests run `hasura/graphql-engine:v2.45.1-ce`, the image
  with only the open-source engine; the default image bundles proprietary
  components.
- `COPYRIGHT.txt` lists every third-party component in the builds, images and
  services with its license, `THIRD_PARTY_LICENSES.txt`
  reproduces the license texts of linked and bundled code
  (`scripts/third_party_notices.py`), and `NOTICE` carries the required
  Apache-2.0 attributions (#48). The files sit at the repository root, and every
  project image carries them in `/usr/share/licenses/opendx-os/`; image builds
  take the repository root as the named build context `legal`.
- Documentation matches the implementation (#46): the manifest schema lists every
  validator rule, the architecture and data contracts say what is not
  implemented yet (audit checkpoint anchoring, OT and BI, OCR, gateway rate
  limits, account sync, Kanban), and installation covers the Compose overlays
  and the Kubernetes controller. `runtime-v1.openapi.yaml` adds the record
  history route.
- Procurement: finance no longer receives the manager's review work item; its
  own budget step stays available through the record inbox (#27).
- Workspace UI: My Work and the acting-role switcher show the role's manifest
  description instead of its identifier.
- Workspace UI: record screens format dates, times and numbers by column type,
  and the record detail names a referenced record instead of showing its id
  (#129).
- Procurement: the request form picks a vendor from the application's vendor
  list, labelled "Nhà cung cấp" instead of "Vendor id".
- Demo seed: the five business accounts also hold `role_library_user` when
  `cap-ai` is enabled, so they can open the personal library.
- Docs: one person holding both procurement approval roles may approve both
  steps; role administration keeps the roles apart (#114). The operator is the
  documented control-plane exception to least-privilege database roles (#116).
- The Workspace UI copy and the sample application labels are Vietnamese; table
  headers come from manifest labels, and My Work hides `DONE` items (#45).
- The Kubernetes controller moves from `dxos-operator controller` to a separate
  `dxos-controller` binary (#106).
- PostgreSQL migration SQL is formatted consistently without changing the
  schema (#100).

### Fixed

- `scripts/restore.sh` checks restored objects against `core.files`; it queried
  a table that no longer exists and failed after replacing the data.
- `scripts/test-compose.sh` no longer fails when `ENABLED_CAPABILITIES` leaves
  off a capability that an application in `apps/` declares; it reports that
  application as not installed (#65).
- Go: every error that golangci-lint's `errcheck`, `staticcheck` and `unused`
  reported is handled, and lint now checks the whole history (#85). A failed
  close of a temporary PDF or of a parser request body is now returned instead
  of ignored.
- `dxos-operator` has a test that fails if the Kubernetes client or
  controller-runtime comes back into it; only `dxos-controller` links them (#65).
- Removed the unused `capabilities/internal/ai` package and its sample
  procurement data.
- Attachments: attaching another user's file now returns a readable refusal
  (SQLSTATE `23514`, `permission-error` in GraphQL) instead of a generic
  "database query error", and a failed `core.files` write deletes the object it
  just stored (#112, #33).
- Commands: when a required attachment is still missing, the portal names the
  field before sending the command instead of showing the not-yet-`CLEAN` 422
  message.
- Compose: the default stack enables the `cap-ai` schema, so the sample
  `personal_library` application installs `Ready` instead of `Failed` (#110).
  The `cap-ai` service itself still runs from the opt-in overlay.
- Workspace UI: the access token is refreshed in memory before the access or
  refresh-token window ends, so a long session keeps its open screens and typed
  forms instead of signing out at expiry (#38).
- CI runs `scripts/test-platform.sh`, which now also asserts the cap-hr and
  cap-work SQL contracts, on a fresh database (#15).

### Security

- `scripts/package_release.sh` ships only git-tracked files from a checkout, and
  the archive gate refuses `.env` files other than `.env.example`; a locally
  packaged archive could carry `.env.rag` secrets.
- Work items are no longer readable app-wide: a role reads one only when it may
  read the source record, and items without a source remain app-wide (#27).
- Procurement roles no longer read every account's email through the shared
  `core.users` table; they see `id` and `display_name` only (#115).
- Keycloak access tokens last five minutes again now that the Workspace UI
  refreshes them, so a leaked token is usable for a shorter time (#38).
  Existing installations set Access Token Lifespan in the admin console.
- The Workspace UI keeps access and refresh tokens in memory only; neither is
  written to `localStorage` or `sessionStorage` (#38).
- `dxos-authz` bootstraps the platform operator only from a token whose
  `email_verified` claim is true.
- The Keycloak realm lets only administrators edit a user's email and name,
  locks an account after repeated wrong passwords, and requires passwords of at
  least eight characters that differ from the username and email (#113).
  Existing installations apply these settings in the admin console.
- Go dependencies: `golang.org/x/net` v0.62.0 and `golang.org/x/text` v0.43.0
  (HTTP/2 and HTML denial-of-service fixes), `goldmark` v1.8.7, `lib/pq`
  v1.12.3, Kubernetes v0.37.2 and controller-runtime v0.25.3 (#86, #91, #92).
- Go 1.27.4 for both modules and every Go image, fixing GO-2026-6859 in
  `net/http`. govulncheck now fails CI on a reachable vulnerability (#86).
- The Workspace UI image runs nginx as the unprivileged `nginx` user on port
  8080 (#86).
- CI fails on HIGH or CRITICAL Trivy findings. The disposable kind manifests in
  `platform/k8s/dev/` are allowlisted in `.trivyignore.yaml` with the reason
  (#86).

## [0.2.0] - 2026-11-16

### Added

- One organization per installation with application- and department-scoped
  data, replacing the per-workspace tenant model; `dxos-authz` resolves the
  acting role from `core.user_roles` on every request, operators grant roles,
  and `GET /api/registry/apps` serves the App Shell ([ADR 0005](docs/adr/0005-department-and-application-data-model.md),
  [ADR 0007](docs/adr/0007-keycloak-authenticates-platform-authorizes.md)).
- Operator: multi-table manifests with process, plain, and child tables;
  command payloads; role-scoped Hasura row and column permissions; a directory
  reconcile loop that installs, upgrades, and uninstalls `apps/` packages; and
  deployment of application workflows to Kestra
  ([ADR 0006](docs/adr/0006-where-application-business-logic-lives.md), [ADR 0008](docs/adr/0008-an-application-declares-several-tables.md)).
- Kubernetes: cluster-scoped `DXApplication` CRD (`dxos.io/v1alpha1`), a
  controller-runtime manager with status conditions, Hasura drift repair, and
  `scripts/k8s/dev-cluster.sh` for a local kind cluster
  ([ADR 0004](docs/adr/0004-kubernetes-crd-operator.md)).
- Capabilities: `cap-hr` departments and staff; `cap-ai` native knowledge
  ingestion, scoped retrieval, and governed answers with isolated parser and
  worker processes (#70); `cap-process` on the application-scoped model.
- Applications: cross-department procurement approval, updated maintenance,
  timesheet, and personal-library packages, and the demo organization seed.
- Compose stack that starts PostgreSQL, Hasura, `dxos-authz`, Keycloak, APISIX,
  SeaweedFS, ClamAV, Kestra, the operator, `cap-process`, `cap-hr`, and the App
  Shell with one command.
- Documentation site: MkDocs Material with a Diataxis structure, bilingual
  pages, Algolia DocSearch, and documentation CI.

### Changed

- Keycloak now only authenticates; authorization lives in the platform.
- The data model change has no in-place upgrade: start from fresh volumes and
  reinstall the packages in `apps/`.

### Removed

- The unscoped legacy `/rag` and `/extract` content endpoints.

### Fixed

- The operator no longer reports `Ready` while the live table differs from the
  manifest; additive nullable columns converge with `ALTER TABLE`, and other
  column changes are refused before Hasura or the registry is touched.
- Reconciling an application no longer revokes Hasura permissions that another
  application still uses; global definitions are tracked in
  `core.app_definitions`.
- The operator image builds with Go 1.27.3 and runs as numeric UID 10001 so
  Kubernetes `runAsNonRoot` admits it.

### Security

- Knowledge uploads keep scanner admission, immutable document versions, and
  quarantine; personal content does not reach hosted models by default, and
  model access stays behind policy, budget, and deployment gates.

## [0.1.0] - 2026-11-09

### Added

- Tier 1 core PostgreSQL schemas for workspaces, employees, work items, file
  objects, audit logs, the application registry, and the capability registry.
- `dxos-operator` with `validate`, `plan`, `apply`, and `reconcile`; manifest
  schema validation, DDL generation, Hasura metadata generation, and
  publication to `core.app_registry`.
- APISIX routing, Keycloak OIDC with workspace claims, SeaweedFS object
  storage, and ClamAV scanning.
- `cap-process` with role-separated state transitions, optimistic locking,
  idempotent command replay, and the upload quarantine lifecycle.
- Out-of-tree installer, backup and restore scripts, and the first continuous
  integration workflow.
- Architecture rules, data contracts, the S01–S08 security acceptance matrix,
  and FOSS hygiene rules.

### Security

- Apache-2.0 SPDX headers, LF line endings, tier boundary checks, and file
  quarantine for non-`CLEAN` uploads.

[Unreleased]: https://github.com/nguyentin05/opendx-os/compare/v1.1.1...HEAD
[1.1.1]: https://github.com/nguyentin05/opendx-os/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/nguyentin05/opendx-os/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/nguyentin05/opendx-os/compare/v0.4.0...v1.0.0
[0.4.0]: https://github.com/nguyentin05/opendx-os/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/nguyentin05/opendx-os/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nguyentin05/opendx-os/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nguyentin05/opendx-os/releases/tag/v0.1.0
