# Deployment

| Target | Files | Status |
| --- | --- | --- |
| Docker Compose, one host (development) | `deploy/compose/compose.yaml`, with `.env` beside it | Supported; see `docs/tasks/operate/install-compose.md` |
| Docker Compose, one host (production) | `deploy/compose/compose.yaml` plus the overlay `deploy/compose/compose.prod.yaml`: released images from GHCR, Keycloak in production mode on PostgreSQL | Supported; see [Production install](../docs/tasks/operate/install-compose.md#production-install) |
| Local Kubernetes for controller development (kind) | `platform/k8s/dev`, `scripts/k8s/dev-cluster.sh` | PostgreSQL, Hasura and the controller only |
| Kubernetes, whole platform, any cluster | `deploy/k8s/base` plus an overlay for your cluster | Being tested (#166) |
| Example overlay: Amazon EKS | `deploy/k8s/overlays/eks` | Reference; the cluster used to test the Kubernetes deployment (#166, #169) |
| Example overlay: Google GKE | `deploy/k8s/overlays/gke` | Reference only, not run on a cluster |
| Example overlay: Azure AKS | `deploy/k8s/overlays/aks` | Reference only, not run on a cluster |
| Example overlay: your own cluster (on-premises) | `deploy/k8s/overlays/onprem` | Reference only |
| Example: local models with Ollama and Infinity | `deploy/examples/model-serving` | Reference only; not part of OpenDX-OS. The organization chooses and runs its own models |

`deploy/` is added beside the other deployment files; none of them is replaced.
In this file, paths such as `overlays/eks` and `apply.sh` are relative to
`deploy/k8s`.

**The platform does not depend on a cloud provider.** `deploy/k8s/base` is plain
Kubernetes: Deployments, one StatefulSet, Services, ConfigMaps, Secrets and
PersistentVolumeClaims on the cluster's default StorageClass. It uses no cloud
API, provider annotation or provider storage. Everything specific to one kind of
cluster (storage class, ingress controller, certificates, how the cluster itself
is created) belongs in an overlay. **The overlays under `overlays/` are reference
examples, not requirements:** `eks` is the one the project uses to test on a real
managed cluster; `gke` and `aks` show the same setup on Google Cloud and Azure and
have not been run; `onprem` is for a cluster you run yourself. Write your own overlay for your cluster (see below); none of
these cloud providers is needed.

## Layout

Kubernetes manifests live under `deploy/k8s`, grouped by the platform's tiers
(see `docs/concepts/architecture/index.md`):

```
deploy/k8s/
  apply.sh              creates the Secrets, then applies an overlay
  base/                 the whole platform; no public entry point
    kustomization.yaml  tiers + dxos-controller, public settings, images
    namespace.yaml
    platform/           Tier 1, namespace dxos, one folder per service:
      postgres/ keycloak/ identity/ hasura/ apisix/ kestra/ seaweedfs/ clamav/
    capabilities/       Tier 2, namespace dxos, one folder per service:
      cap-process/ cap-hr/ workspace-ui/
  overlays/             reference examples, not requirements:
    eks/                Amazon EKS: gp3 volumes, one ALB, ACM certificate (the test cluster)
    gke/                Google GKE: pd-balanced disks, GKE Ingress, managed certificate (untested)
    aks/                Azure AKS: Standard SSD disks, app routing Gateway API, Key Vault certificate (untested)
    onprem/             your own cluster: its default storage, any Gateway API implementation, cert-manager
  components/
    gateway-routes/     the public routes as Gateway API HTTPRoutes, shared by aks and onprem
    keda/               opt-in: Tier 2 services and ClamAV run only while they have work (needs KEDA)
    otel/               opt-in: OpenTelemetry variables, scrape annotations and an example Collector
```

## Observability

`components/otel` turns on traces, metrics and JSON logs for the Go services,
Keycloak, Kestra and APISIX, and points them at an OpenTelemetry Collector you
operate. It is off unless an overlay lists it under `components:`; the base
renders exactly as before. The Collector itself is not deployed by the platform:
copy and adapt `components/otel/collector-example.yaml`. See
[docs/tasks/operate/observability.md](../docs/tasks/operate/observability.md) for the
variables, what each component emits and the Hasura CE limits.

Each service folder holds one object per file: `service.yaml`,
`deployment.yaml` (`statefulset.yaml` for PostgreSQL), `pvc.yaml` when it keeps
data, and `configmap.yaml` when it reads configuration files.

| Tier | What runs | Where it comes from |
| --- | --- | --- |
| 1, platform | PostgreSQL, Keycloak, dxos-identity, Hasura, APISIX, Kestra, SeaweedFS, ClamAV; dxos-controller | `base/platform/`; the controller from `operator/config/default`, in namespace `dxos-operator-system` |
| 2, capabilities | cap-process, cap-hr, cap-ai and cap-ai-worker (Python AI, with the one-shot `ai-migrate` Job), Workspace UI | `base/capabilities/` |
| 3, applications | One `DXApplication` per package in `apps/` | Not a file here: exported from the package and applied when needed ([Install an application](#deploy)); dxos-controller installs it |

The base runs the same images and configuration as `deploy/compose/compose.yaml`. Service names
match the Compose service names, so `platform/apisix/apisix.yaml`,
`platform/kestra/config.yaml`, the Keycloak realm and the PostgreSQL init scripts
are used unchanged. Each `configmap.yaml` is a committed manifest generated from
those files, so what is applied can be read and reviewed. It carries the license
header once, at the top of the manifest, instead of inside each embedded file;
`postgres-seed` keeps its files byte for byte, because the migration ledger
checksums whole files. `platform/` stays the only copy: after changing a file there, run
`make k8s-config`; `tests/test_deploy.py` fails while a generated ConfigMap is
out of date. In `postgres-seed`, a key's `__` stands for `/`
(`migrations__core__0001_….sql`); its init container restores the directories.

### Pod security

Every workload runs with the `RuntimeDefault` seccomp profile, without
privilege escalation, with all Linux capabilities dropped and on a read-only
root filesystem, with `emptyDir` volumes only for the paths it must write.
Where the image allows it, it also runs as a fixed non-root user:

| Service | User | Read-only root | Writable |
| --- | --- | --- | --- |
| identity, cap-hr, cap-process, cap-ai, cap-ai-worker, ai-migrate | 10001 | yes | `/tmp`, `/home/dxos` (the Python runtime's home) |
| workspace-ui | 101 (nginx) | yes | `/tmp`, `/etc/nginx/conf.d` (rendered at start) |
| postgres (and its seed init container) | 70 | yes | `/var/run/postgresql`, `/tmp`, the data volume |
| hasura | 1001 | yes | `/tmp` |
| kestra | 1000 | yes | `/tmp`, the data volume |
| seaweedfs | 1000 | yes | `/tmp`, the data volume |
| dxos-controller | 10001 (image) | yes | none |
| keycloak | 1000 | yes | `/opt/keycloak/lib/quarkus` (rebuilt at start; an init container copies the image's build there), `/tmp`, the data volume |
| apisix | 636 | yes | `/usr/local/apisix/conf` and `logs` (an init container copies the image's files there), nginx's `*_temp` directories, `/tmp` |
| clamav | starts as root | yes | `/etc/clamav` (an init container copies it there for the `CLAMD_CONF_*` settings), `/var/log/clamav`, `/run`, `/tmp`, the signature volume |

ClamAV starts as root to prepare its directories, then runs as `clamav`; it
keeps only CHOWN, DAC_OVERRIDE, FOWNER, SETGID and SETUID.
`tests/test_deploy.py` fails if a workload loses any of these settings.

### Keeping Compose and Kubernetes in step

The platform is deployed two ways, so the workflow `Deploy drift`
(`.github/workflows/deploy-drift.yml`) fails a change that updates one side only.
It runs on changes to `deploy/compose/`, `platform/`, `deploy/` and the controller
configuration, and checks that:

- every generated `configmap.yaml` matches the files under `platform/`
  (`scripts/k8s/render-configmaps.py --check`);
- every service of `deploy/compose/compose.yaml`, the AI runtime included,
  exists in `base/`, with the same image (or the image built from the same
  source), the same container port and the same environment variable names
  (`scripts/k8s/check-compose-parity.py`). Values are not compared. An intended
  difference goes in `ALLOWED` in that script, with its reason; an entry that is
  no longer needed fails too;
- every third-party image, in both files and in init containers and components,
  is pinned as `name:tag@sha256:<digest>`, with the same pin everywhere. The
  PostgreSQL image Kubernetes runs is the one Compose builds `opendx-postgres`
  from (`platform/postgres/image/Dockerfile`): PostgreSQL 17 Alpine with
  pgvector and PGMQ.

Run both locally with `make k8s-config` and
`python3 scripts/k8s/check-compose-parity.py`.

## Kubernetes (any cluster)

### What the cluster needs

| Need | Why | Notes |
| --- | --- | --- |
| x86-64 (`amd64`) nodes | The controller image is built for `linux/amd64` only | |
| About 5 GiB of memory requested, up to about 12 GiB used | Sum of the pods' requests and limits | Two nodes of 2 vCPU / 8 GiB are comfortable |
| A default StorageClass with `ReadWriteOnce` volumes | PostgreSQL, Keycloak, SeaweedFS, ClamAV and Kestra keep data on volumes | Or name a class in your overlay. Prefer `reclaimPolicy: Retain` so a deleted claim keeps its data |
| An Ingress controller or a Gateway API implementation, and a TLS certificate | Only to serve the platform outside the cluster | Any one works; the routes are listed below |
| Two host names | The UI and gateway on one (`app.`), Keycloak on the other (`auth.`) | Any DNS provider |
| `kubectl` 1.27 or later | `apply.sh` uses the built-in `kubectl kustomize` | |

The project has tested the deployment on Amazon EKS 1.36 (see the example below);
other clusters are expected to work but have not been tested yet.

### Write an overlay for your cluster

An overlay sets the public hosts and adds the entry point for your cluster.
Copy the example closest to it and keep its `dxos-public` values:

- with **Gateway API** (`aks`, `onprem`): write only the `Gateway` named `dxos`
  with the listeners `http`, `https-app` and `https-auth`, and include
  `components/gateway-routes`, which holds the routes and fills in the hosts;
- with an **Ingress** (`eks`, `gke`): write the Ingress and keep the
  `replacements` that fill in its hosts.

Gateway API is the better default for a new overlay: it is the portable
successor to Ingress, and the community ingress-nginx controller, the most common
Ingress controller, was retired in March 2026. Add a `storageclass.yaml` only if
the cluster has no suitable default class.

The entry point must route exactly these paths, in namespace `dxos`, and
nothing else:

| Host | Path | Service and port |
| --- | --- | --- |
| `APP_HOST` | `/api/` (prefix) | `apisix:9080` |
| `APP_HOST` | `/v1/graphql` (exact) | `apisix:9080` |
| `APP_HOST` | `/` (prefix) | `workspace-ui:8080` |
| `AUTH_HOST` | `/` (prefix) | `keycloak:8085` |

On `AUTH_HOST`, `/admin`, `/realms/master` and the start page `/` (exact) must
not be reachable: they are the Keycloak administration console, the master
realm, and a redirect to the console. The EKS overlay answers
404 with an ALB fixed response. Neither a plain Ingress nor Gateway API's
standard routes have a fixed response, so the other overlays send these paths to
`not-found`, a Service that selects no pod; the load balancer answers 502 or 503
(Gateway API specifies 503) and Keycloak is never reached. Use that, or
your controller's equivalent rule. `tests/test_deploy.py` checks every overlay
for these routes. Terminate TLS at the Ingress for both hosts. Do not add routes to
Hasura, Kestra, PostgreSQL, SeaweedFS or ClamAV; reach them with
`kubectl -n dxos port-forward`.

The six `dxos-public` values are the public origins Keycloak and the services
use:

```yaml
configMapGenerator:
- name: dxos-public
  namespace: dxos
  behavior: merge
  literals:
  - APP_HOST=app.example.org
  - AUTH_HOST=auth.example.org
  - KEYCLOAK_HOSTNAME=https://auth.example.org
  - OIDC_ISSUER_URL=https://auth.example.org/realms/dxos
  - DXOS_OIDC_ORIGIN=https://auth.example.org
  - DXOS_APP_URL=https://app.example.org
```

Also set `APISIX_TRUSTED_PROXY` there to the address range your load balancer
connects from, so the gateway's rate limits count per client
([Gateway client address](../docs/tasks/operate/deploy-kubernetes.md#gateway-client-address)).

### Secrets

Write a secrets file outside the repository:

```bash
scripts/init-env.sh ~/dxos-k8s.env
```

`apply.sh` refuses any secret that is shorter or keeps a development default.
Keep the file: PostgreSQL takes its passwords only when it first initializes its
volume.

`KEYCLOAK_IDENTITY_SECRET` lets platform operators create, edit, disable and
reset accounts in the Workspace, and lets dxos-identity read the realm's people
and role assignments to keep the mirror equal to Keycloak
([Manage people](../docs/tasks/operate/manage-people.md)): the realm import
declares the Keycloak client `dxos-identity-admin`
(`view-users manage-users query-clients view-clients`) with this secret.
It is required on a fresh install. Add a missing key the same way:
`echo "KEYCLOAK_IDENTITY_SECRET=$(head -c 512 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | head -c 32)" >> ~/dxos-k8s.env`.

`KEYCLOAK_OPERATOR_SECRET` is what dxos-controller keeps the platform's role
definitions with: the realm import declares the Keycloak client
`dxos-operator-keycloak` (`manage-clients query-clients view-clients`) with it,
and without it the controller leaves Keycloak alone. It is required on a fresh
install. Add a missing key the same way:
`echo "KEYCLOAK_OPERATOR_SECRET=$(head -c 512 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | head -c 32)" >> ~/dxos-k8s.env`.

### Deploy

```bash
deploy/k8s/apply.sh deploy/k8s/overlays/<your-overlay> ~/dxos-k8s.env
kubectl -n dxos get pods -w
kubectl -n dxos get ingress dxos   # ADDRESS: where to point both host names
```

`apply.sh` only turns the secrets file into three Secrets, which are never
committed, and then runs `kubectl apply --server-side` on the overlay. Without
the script:

1. Create `dxos-secrets` in namespace `dxos` with the keys listed in `apply.sh`
   (`SECRETS=`), `seaweedfs-s3` from the template `platform/seaweedfs/s3.json`
   with your two S3 keys in place of `${S3_ACCESS_KEY_ID}` and
   `${S3_SECRET_ACCESS_KEY}`, and `dxos-operator-config` in
   `dxos-operator-system` (`DATABASE_URL`, `HASURA_URL`, `HASURA_ADMIN_SECRET`,
   `KESTRA_URL`, `KESTRA_USER`, `KESTRA_PASSWORD`).
2. `kubectl apply --server-side -k deploy/k8s/overlays/<your-overlay>`.
   Server-side apply is required: `postgres-seed` is larger than the 256 KiB a
   client-side apply can record.

Point both host names at the Ingress address with your DNS provider.

Pin the images by digest. The base runs the `:main` images, which move with
every merge, and a node that already holds a `:main` image keeps using it when a
pod restarts. In your overlay:

```yaml
images:
- name: ghcr.io/nguyentin05/opendx-workspace-ui
  digest: sha256:...   # docker buildx imagetools inspect ghcr.io/nguyentin05/opendx-workspace-ui:<tag>
```

Do the same for `opendx-dxos-controller`, `opendx-dxos-identity`, `opendx-cap-hr`,
`opendx-cap-process`, `opendx-cap-ai` and `opendx-postgres`, with the digests of
one release or one commit of `main`.

Install an application:

```bash
(cd operator && go run ./cmd/dxos-operator export-crd ../apps/procurement) | kubectl apply -f -
kubectl get dxapplications -w
```

After changing a file under `platform/`, run `make k8s-config`; then run
`apply.sh` again (also after changing a value in the overlay) and restart the
affected deployment
(`kubectl -n dxos rollout restart deployment/<name>`). The realm file is imported
only into an empty Keycloak store, so a new `DXOS_APP_URL` reaches an existing
realm only through the Keycloak admin console (port-forwarded) or a new store.

## Optional: run services only while they have work (KEDA)

`components/keda` applies one rule to the platform (#175): a Tier 2 service, or
ClamAV, runs only while it has work, and starts when work arrives. Tier 1 (PostgreSQL,
Keycloak, Hasura, APISIX, Kestra) and dxos-identity always run: every request or
schedule depends on it, and Keycloak and Kestra start too slowly to wake on
demand.

| Service | Replicas | Wakes on |
| --- | --- | --- |
| cap-hr | 0–1 | a request to `/api/cap/hr` |
| cap-process | 0–3 | a request to `/api/cap/process` (commands, uploads, workflow effects from Kestra), or background work in the database: outbox events not yet delivered, uploads waiting for a scan |
| ClamAV | 0–1 | uploads waiting for a scan |

A request that arrives while its service is at zero waits in the interceptor of
the [KEDA HTTP add-on](https://github.com/kedacore/http-add-on) until a pod is
ready, instead of failing. APISIX and Kestra keep calling `cap-hr:8083` and
`cap-process:8081` (`platform/apisix/apisix.yaml` is shared with Compose): the
component turns those two Services into names for the interceptor, and the pods
move behind `cap-hr-app` and `cap-process-app`.

1. Install KEDA and its HTTP add-on in namespace `keda`, for example:

   ```bash
   helm install keda kedacore/keda --namespace keda --create-namespace
   # A small cluster does not need three interceptors and three scalers.
   helm install http-add-on kedacore/keda-add-ons-http --namespace keda \
     --set interceptor.replicas.min=1 --set scaler.replicas=1 \
     --set interceptor.readinessTimeout=60s
   ```

2. Add the scaler's database password to the secrets file; `apply.sh` turns it
   into the Secret `dxos-keda`:

   ```bash
   echo "KEDA_DATABASE_PASSWORD=$(head -c 512 /dev/urandom | LC_ALL=C tr -dc 'A-Za-z0-9' | head -c 32)" >> ~/dxos-k8s.env
   ```

3. Add `components: [../../components/keda]` to your overlay and apply it.

The Job `keda-setup` creates the login `dxos_keda`, which may only call two
counting functions, `keda.files_waiting_for_scan()` and
`keda.process_work_waiting()`. It reads no table and cannot reach the Kestra
database. To change its password, or after an upgrade that changes `setup.sql`,
update the Secret, delete the Job and apply again.

Measured on the EKS test cluster (2026-11-26, KEDA 2.21.1, HTTP add-on 0.16.0):

- cap-hr answered its first request after a quiet period in 2.5 s, and
  cap-process in 5.5 s (later requests: about 1 s, mostly the network to the
  cluster);
- an upload made while ClamAV was stopped was `CLEAN` 69 s later;
- the whole procurement flow (`scripts/seed-demo.py flow`) passed with cap-process
  started on demand, including the review that Kestra opens through
  `cap-process:8081`.

A service stops five minutes after its last work (ClamAV after ten, since
loading its signatures takes a while). The first scan after a quiet period
therefore takes a minute or two; `seed-demo.py` waits up to three minutes for
it (`SCAN_WAIT_SECONDS`). A file that never scans (its object missing, for example) keeps ClamAV
and cap-process running, as it would without KEDA. Without the component the
manifests are unchanged and every service always runs.

## Example overlays (reference only)

These overlays are **examples to copy from, not requirements**. Creating and
running a cluster is the operator's job and is not covered here; each overlay
starts from an existing cluster and lists what it expects that cluster to have.
Nothing in `base/` refers to any of them.

| Overlay | Storage | Entry point and TLS | Status |
| --- | --- | --- | --- |
| `eks` | `dxos-gp3`: encrypted gp3 (EBS CSI) | AWS Load Balancer Controller (ALB), ACM certificate | Used to test the Kubernetes deployment |
| `gke` | `dxos-pd`: pd-balanced (PD CSI) | GKE Ingress, Google-managed certificate, HTTP→HTTPS redirect | Not run on a cluster |
| `aks` | `dxos-disk`: Standard SSD (Azure Disk CSI) | Application routing add-on, Gateway API (`approuting-istio`), Key Vault certificate | Not run on a cluster |
| `onprem` | The cluster's default class | Any Gateway API implementation, cert-manager | Reference |

The cloud overlays keep volumes after their claims are deleted (`Retain`): the
disks outlive the platform and stay billed until you delete them.

Checked against the providers' documentation on 2026-11-25: GKE Ingress
([Ingress for external Application Load Balancers](https://cloud.google.com/kubernetes-engine/docs/how-to/load-balance-ingress),
[Ingress configuration](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/ingress-configuration),
[Google-managed certificates](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/managed-certs)),
the AKS application routing Gateway API implementation
([overview](https://learn.microsoft.com/en-us/azure/aks/app-routing-gateway-api),
[DNS and TLS](https://learn.microsoft.com/en-us/azure/aks/app-routing-gateway-api-dns-tls),
[migration from NGINX](https://learn.microsoft.com/en-us/azure/aks/app-routing-nginx-to-gateway-api-migration)),
[cert-manager with Gateway API](https://cert-manager.io/docs/usage/gateway/) and
the [Gateway API specification](https://gateway-api.sigs.k8s.io/reference/api-spec/).

### Amazon EKS (test cluster)

The project tests the Kubernetes deployment on EKS because a managed cluster with
a public load balancer is the closest to a real installation. Nothing outside
`overlays/eks` refers to AWS.

What the overlay adds, and its counterpart on another cluster:

| File | On EKS | On another cluster |
| --- | --- | --- |
| `storageclass.yaml` | Default class `dxos-gp3`: encrypted gp3 volumes, `Retain` | The cluster's default class, or your own |
| `ingress.yaml` | One internet-facing ALB, TLS from ACM, fixed 404 for the Keycloak console | An Ingress for your controller with the routes above |
| `kustomization.yaml` | Hosts, ALB health-check annotations on `apisix` and `keycloak` | Hosts; drop the `alb.ingress.kubernetes.io` annotations |

The overlay expects the cluster to have:

- the `aws-ebs-csi-driver` add-on, for `dxos-gp3`;
- the [AWS Load Balancer Controller](https://kubernetes-sigs.github.io/aws-load-balancer-controller/),
  which creates the ALB from `ingress.yaml`;
- an ACM certificate in the cluster's region covering both hosts, validated
  through your DNS. The ALB finds it from the hosts.

Then set the six `dxos-public` values in `overlays/eks/kustomization.yaml`,
write the secrets file as above, run
`deploy/k8s/apply.sh deploy/k8s/overlays/eks ~/dxos-k8s.env`, and point both hosts at the
ALB host name from `kubectl -n dxos get ingress dxos`. With Cloudflare as the DNS:
keep the records DNS-only (grey) while testing; with the proxy on (orange, SSL
mode Full (strict)) the Free plan ends requests after 100 s and limits uploads to
100 MB.

To remove the platform, delete the Ingress first so the controller removes the
ALB (`kubectl -n dxos delete ingress dxos`). `dxos-gp3` keeps volumes after their
claims are deleted (`Retain`): the EBS volumes outlive the platform and stay
billed until you delete them (tag `kubernetes.io/created-for/pvc/namespace=dxos`).

### Google GKE (reference, untested)

The overlay expects a VPC-native GKE cluster (the default), which has the PD CSI
driver and the GKE Ingress controller built in. It adds:

- `storageclass.yaml`: default class `dxos-pd`, balanced persistent disks;
- `ingress.yaml`: one external Application Load Balancer for both hosts;
- `managedcertificate.yaml`: a Google-managed certificate for both hosts. It
  turns Active only after both host names point at the Ingress address, which can
  take a while;
- `frontendconfig.yaml`: HTTP redirected to HTTPS;
- `backendconfig.yaml`: health checks (`/realms/dxos`, since APISIX has no route
  at `/`) and a 120 s timeout, attached to the `apisix` and `keycloak` Services;
- `not-found.yaml`: the Service the Keycloak console paths go to.

GKE Ingress is selected with the `kubernetes.io/ingress.class: gce` annotation
(GKE does not accept `spec.ingressClassName`), and `Exact` paths need GKE
1.21.3-gke.1600 or later. Google points new setups to the GKE Gateway API with
Certificate Manager; the platform's routes are the same Gateway API routes as in
`components/gateway-routes`, should you prefer it. Set the six `dxos-public` values in `overlays/gke/kustomization.yaml`, run
`deploy/k8s/apply.sh deploy/k8s/overlays/gke ~/dxos-k8s.env`, and point both hosts
at the address from `kubectl -n dxos get ingress dxos`.

### Azure AKS (reference, untested)

The overlay uses the **Gateway API implementation** of the AKS application
routing add-on. Its older NGINX Ingress is supported by Microsoft only through
November 2026, after the upstream ingress-nginx project was retired in March
2026. The overlay expects a cluster with:

- the managed Gateway API CRDs and the add-on's Istio-based implementation
  (`az aks update --enable-gateway-api --enable-app-routing-istio`, Azure CLI
  2.86.0 or later); the GatewayClass is `approuting-istio`;
- for the certificate: the OIDC issuer and workload identity, the Key Vault
  secrets provider, and a user-assigned managed identity with the
  `Key Vault Secrets User` role on a vault holding one certificate for both
  hosts, federated with the ServiceAccount `dxos-gateway-tls`.

It adds:

- `storageclass.yaml`: default class `dxos-disk`, Standard SSD managed disks;
- `gateway.yaml`: the `Gateway` with an HTTP listener (redirected to HTTPS) and
  one HTTPS listener per host, each reading the certificate through the
  `kubernetes.azure.com/tls-cert-keyvault-uri` and
  `kubernetes.azure.com/tls-cert-service-account` listener options;
- `serviceaccount.yaml`: the workload identity that reads the certificate;
- the routes, from `components/gateway-routes`.

The add-on cannot set a request body limit through this implementation; the
120 s request timeout is set on the routes. Set the six `dxos-public` values in
`overlays/aks/kustomization.yaml`, the certificate's unversioned URI in
`gateway.yaml` and the identity's client ID in `serviceaccount.yaml`, run
`deploy/k8s/apply.sh deploy/k8s/overlays/aks ~/dxos-k8s.env`, and point both
hosts at the address of the Gateway (`kubectl -n dxos get gateway dxos`).

### Your own cluster (on-premises, reference)

This repository does not cover building or running a Kubernetes cluster. The
`onprem` overlay only connects the platform to what a self-managed cluster
already provides, through Gateway API, so it works with whichever
implementation the cluster runs. It expects:

| The cluster provides | Examples |
| --- | --- |
| A default StorageClass with `ReadWriteOnce` volumes; the overlay adds none | Longhorn, Rook-Ceph, OpenEBS, an NFS CSI driver; local-path for a lab |
| A Gateway API implementation and its GatewayClass | Envoy Gateway (`eg`), Traefik, Cilium, Istio, NGINX Gateway Fabric |
| An address for the Gateway's Service | MetalLB, kube-vip, or the implementation's NodePort or host-network mode |
| cert-manager with Gateway API support (`config.gatewayAPI.enabled: true`) and a ClusterIssuer | Let's Encrypt (ACME) for public hosts, or your internal CA |

It adds `gateway.yaml` (set `gatewayClassName` to your class, and the
`cert-manager.io/cluster-issuer` annotation to your issuer; cert-manager then
issues one certificate for both hosts into the Secret `dxos-tls`) and the routes
from `components/gateway-routes`. Set the six `dxos-public` values in
`overlays/onprem/kustomization.yaml`, run
`deploy/k8s/apply.sh deploy/k8s/overlays/onprem ~/dxos-k8s.env`, and point both
hosts at the Gateway's address (`kubectl -n dxos get gateway dxos`).

## Keycloak in production mode

On Kubernetes, Keycloak runs `start` (production mode) on its own PostgreSQL
database `dxos_keycloak`, owned by the login `dxos_keycloak` whose password is
`KEYCLOAK_DATABASE_PASSWORD`. The init container `database` of the Keycloak Pod
creates the login and the database when missing and sets the password at every
start, on a new or a running installation. Compose keeps `start-dev` with a file
store for development; the production overlay
(`deploy/compose/compose.prod.yaml`) runs `start` the same way as Kubernetes,
with a one-shot `keycloak-db` service in place of the init container
([Production install](../docs/tasks/operate/install-compose.md#production-install)).
On Kubernetes, the admin console answers only through
`kubectl -n dxos port-forward svc/keycloak 8085:8085`, at
`http://localhost:8085/admin`.

A deployment made before this change kept its accounts in the file store on the
volume `keycloak-data`. Move them once, keeping every account id, so that
records stay with their owners:

1. Add `KEYCLOAK_DATABASE_PASSWORD` to the secrets file and run `apply.sh`.
2. Scale Keycloak to zero. In a Pod of the Keycloak image that mounts
   `keycloak-data` at `/opt/keycloak/data`, run
   `kc.sh export --dir /tmp/export --realm dxos --users realm_file`, and copy
   `dxos-realm.json` out. It holds password hashes and client secrets, so keep
   it like a secret.
3. In a Pod of the Keycloak image with the `KC_DB*` variables of the Deployment,
   and the init container above, run `kc.sh import --file dxos-realm.json`,
   with the file mounted from a temporary Secret. Then run
   `kc.sh bootstrap-admin user --username admin --password:env KC_BOOTSTRAP_ADMIN_PASSWORD`
   with `KC_BOOTSTRAP_ADMIN_PASSWORD` from `KEYCLOAK_ADMIN_PASSWORD`, since the
   import creates realm `master` without an administrator.
4. Scale Keycloak to one. It logs `Realm 'dxos' already exists. Import skipped`.

The file store stays on the volume, so going back to the previous release is a
rollback of the Deployment. Back up `dxos_keycloak` with the other databases.

## Known gaps

- `scripts/seed-demo.py` and the `scripts/test-*.sh` probes target the Compose
  ports and have not been adapted.
- The development Compose stack runs Keycloak `start-dev` with its file store;
  only the Kubernetes deployment and the production Compose overlay run it on
  PostgreSQL (#170).
- Demo data comes from `scripts/k8s/seed-demo.sh`, and `scripts/test-identity.sh`
  runs against the public hosts. The other `scripts/test-*.sh` probes still
  assume Compose. Day-to-day operation: [Deploy on Kubernetes](../docs/tasks/operate/deploy-kubernetes.md).
- Only the EKS overlay has run on a cluster; GKE, AKS and on-premises are checked
  by `kubectl kustomize` and `tests/test_deploy.py`.
