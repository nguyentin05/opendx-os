#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""Compare compose.yaml and compose.rag.yaml with the Kubernetes base, so the two deployments do not drift.

    scripts/k8s/check-compose-parity.py

For every service: it exists on both sides, runs the same image (third-party
images) or the image built from the same source (ghcr.io/<owner>/opendx-<name>),
listens on the same container port, and gets the same environment variable
names. Every third-party image (also in init containers, the opt-in components
and the base of the PostgreSQL image Compose builds) is pinned as
name:tag@sha256:<digest>, and each one is pinned to the same digest everywhere. Values are not compared: they differ by design (localhost against a real
domain, secrets). Every intended difference is listed in ALLOWED with its reason;
anything else fails. Needs kubectl (for `kubectl kustomize`) and PyYAML.

compose.rag.yaml overrides services of compose.yaml (postgres, cap-process) and
adds the AI runtime (ai-migrate, cap-ai, cap-ai-worker). The AI services run the
image Compose builds from capabilities/ai, published as opendx-cap-ai.
"""
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]

# Merged before compose.yaml's services: Compose merges maps and replaces lists,
# and only environment maps (not the services) need merging here.
OVERLAYS = ('compose.rag.yaml',)

# Compose service -> Kubernetes workload, when the names differ.
RENAMED = {'operator': 'dxos-operator-controller-manager'}

# (service, variable): why it exists on one side only.
ALLOWED = {
    ('postgres', 'PGDATA'): 'k8s only: a fresh volume has lost+found at its root, so the data lives in a subdirectory',
    ('hasura', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('identity', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('cap-hr', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('cap-process', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('cap-ai', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('cap-ai', 'BROKER_PASSWORD'): 'k8s only: the broker URL is built from the Secret with $(BROKER_PASSWORD)',
    ('cap-ai-worker', 'DB_PASSWORD'): 'k8s only: the connection URL is built from the Secret with $(DB_PASSWORD)',
    ('cap-ai-worker', 'BROKER_PASSWORD'): 'k8s only: the broker URL is built from the Secret with $(BROKER_PASSWORD)',
    ('ai-migrate', 'ADMIN_PASSWORD'): 'k8s only: the migration URL is built from the Secret with $(ADMIN_PASSWORD)',
    ('cap-ai-worker', 'RAG_WORKER_BEARER_TOKEN'): 'compose only: an optional static token that replaces the client credentials; the worker renews tokens from RAG_WORKER_CLIENT_SECRET on Kubernetes',
    ('cap-ai', 'LANGSMITH_TRACING'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_API_KEY'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_PROJECT'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_ENDPOINT'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_WORKSPACE_ID'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_AGENT_ID'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('cap-ai', 'LANGSMITH_AGENT_ENVIRONMENT'): 'compose only: optional LangSmith tracing, off by default; Kubernetes does not pass it',
    ('apisix', 'APISIX_TRUSTED_PROXY'): 'k8s only: the load balancer appends the client address; on Compose no proxy is trusted and the connecting address counts',
    ('keycloak', 'KC_PROXY_HEADERS'): 'k8s only: Keycloak runs behind the Ingress, which sets X-Forwarded-*',
    ('keycloak', 'KC_DB'): 'k8s only: production mode on PostgreSQL (#170); Compose keeps start-dev with a file store',
    ('keycloak', 'KC_DB_URL'): 'k8s only: production mode on PostgreSQL (#170); Compose keeps start-dev with a file store',
    ('keycloak', 'KC_DB_USERNAME'): 'k8s only: production mode on PostgreSQL (#170); Compose keeps start-dev with a file store',
    ('keycloak', 'KC_DB_PASSWORD'): 'k8s only: production mode on PostgreSQL (#170); Compose keeps start-dev with a file store',
    ('keycloak', 'KC_HTTP_ENABLED'): 'k8s only: production mode on PostgreSQL (#170); Compose keeps start-dev with a file store',
    ('keycloak', 'KC_CACHE'): 'k8s only: production mode would form a cluster cache; one replica keeps it local',
    ('keycloak', 'KC_HOSTNAME_ADMIN'): 'k8s only: the admin console answers only through a port-forward; Compose serves it on localhost',
    # Telemetry is opt-in on Kubernetes: the components/otel overlay sets these
    # on the workloads, while Compose reads them from .env. The base stays
    # unchanged when the component is not used.
    ('identity', 'OTEL_EXPORTER_OTLP_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('identity', 'OTEL_SERVICE_NAME'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('identity', 'OTEL_RESOURCE_ATTRIBUTES'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-hr', 'OTEL_EXPORTER_OTLP_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-hr', 'OTEL_SERVICE_NAME'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-hr', 'OTEL_RESOURCE_ATTRIBUTES'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-process', 'OTEL_EXPORTER_OTLP_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-process', 'OTEL_SERVICE_NAME'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('cap-process', 'OTEL_RESOURCE_ATTRIBUTES'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_FEATURES'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_TRACING_ENABLED'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_TRACING_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_TRACING_PROTOCOL'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_METRICS_ENABLED'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('keycloak', 'KC_LOG_CONSOLE_OUTPUT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'KESTRA_OTEL_ENABLED'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'KESTRA_TRACES_ROOT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'KESTRA_OTLP_METRICS_ENABLED'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'OTEL_EXPORTER_OTLP_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'KESTRA_OTEL_ENDPOINT'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('kestra', 'OTEL_TRACES_EXPORTER'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('apisix', 'OTEL_APISIX_SAMPLER'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('apisix', 'OTEL_COLLECTOR_ADDRESS'): 'compose only: the opt-in deploy/k8s/components/otel component sets it on Kubernetes',
    ('seaweedfs', 'S3_ACCESS_KEY_ID'): 'compose only: deploy/k8s/apply.sh fills the identity file into the seaweedfs-s3 Secret on Kubernetes',
    ('seaweedfs', 'S3_SECRET_ACCESS_KEY'): 'compose only: deploy/k8s/apply.sh fills the identity file into the seaweedfs-s3 Secret on Kubernetes',
}
# The controller is configured from its own Secret (dxos-operator-config) and
# operator/config/default, not from per-variable environment entries.
SKIP_ENV = {'operator'}

# Compose builds an image; Kubernetes runs the published one of the same source.
# BUILT_AS maps a built Compose service to the opendx-<suffix> image it becomes,
# when the service name differs from the image (the AI runtime is one image).
BUILT_AS = {'ai-migrate': 'cap-ai', 'cap-ai': 'cap-ai', 'cap-ai-worker': 'cap-ai'}
BUILT_FROM = {'postgres': 'platform/postgres/image/Dockerfile'}

PINNED = re.compile(r'[^@\s]+:[^@\s]+@sha256:[0-9a-f]{64}')
# The project's own images; the overlays pin them by digest at release (docs/tasks/operate/deploy-kubernetes.md).
OWN_IMAGE = re.compile(r'ghcr\.io/[^/]+/opendx-')


def default(value):
    """'${VAR:-default}' -> 'default'; anything else unchanged."""
    match = re.fullmatch(r'\$\{[A-Z0-9_]+:-([^}]*)\}', value)
    return match.group(1) if match else value


def compose_services():
    services = {}
    for name, svc in yaml.safe_load((ROOT / 'compose.yaml').read_text())['services'].items():
        env = svc.get('environment') or {}
        names = set(env) if isinstance(env, dict) else {e.split('=', 1)[0] for e in env}
        build = svc.get('build')
        ports = set()
        for entry in svc.get('ports') or []:
            ports.add(int(str(entry).rsplit(':', 1)[-1].split('/')[0]))
        services[name] = {'image': default(svc['image']) if 'image' in svc else None,
                          'built': build is not None, 'env': names, 'ports': ports}
    # The knowledge overlay overrides these services and adds the AI runtime; merge
    # its environment names and ports into the base entries and add the new ones.
    # Its services share one image (x-ai-image); the one that builds it makes every
    # service with that image a built one too.
    shared = set()
    for overlay in OVERLAYS:
        for svc in yaml.safe_load((ROOT / overlay).read_text())['services'].values():
            if svc.get('build') is not None and 'image' in svc:
                shared.add(default(svc['image']))
    for overlay in OVERLAYS:
        for name, svc in yaml.safe_load((ROOT / overlay).read_text())['services'].items():
            env = svc.get('environment') or {}
            names = set(env) if isinstance(env, dict) else {e.split('=', 1)[0] for e in env}
            ports = {int(str(e).rsplit(':', 1)[-1].split('/')[0]) for e in svc.get('ports') or []}
            entry = services.setdefault(name, {'image': None, 'built': False, 'env': set(), 'ports': set()})
            entry['env'] |= names
            entry['ports'] |= ports
            if 'image' in svc and not entry['image']:
                entry['image'] = default(svc['image'])
            if svc.get('build') is not None or entry['image'] in shared:
                entry['built'] = True
    return services


def base_images():
    """Dockerfile -> the image its first stage starts FROM."""
    return {path: re.search(r'^FROM\s+(\S+)', (ROOT / path).read_text(), re.M).group(1)
            for path in BUILT_FROM.values()}


def component_images():
    """(file, image) for every image in the opt-in components, which the base does not render."""
    return [(str(path.relative_to(ROOT)), image)
            for path in sorted((ROOT / 'deploy/k8s/components').rglob('*.yaml'))
            for image in re.findall(r'^\s*image:\s*(\S+)', path.read_text(), re.M)]


def image_pins(compose, k8s):
    """Third-party images carry a digest, and one image has one pin everywhere."""
    found = [(f'compose.yaml {name}', c['image']) for name, c in compose.items() if not c['built']]
    found += list(base_images().items())
    found += [(f'deploy/k8s/base {name}', image) for name, w in k8s.items() for image in w['images']]
    found += component_images()
    problems, pins = [], {}
    for where, image in found:
        if OWN_IMAGE.match(image):
            continue
        if not PINNED.fullmatch(image):
            problems.append(f'{where}: {image} is not pinned by digest; use name:tag@sha256:<digest>')
        pins.setdefault(image.split('@')[0].rsplit(':', 1)[0], {}).setdefault(image, []).append(where)
    for repository, refs in sorted(pins.items()):
        if len(refs) > 1:
            problems.append(f'{repository} is pinned differently: ' +
                            '; '.join(f'{ref} in {", ".join(wheres)}' for ref, wheres in sorted(refs.items())))
    return problems


def kubernetes_workloads():
    out = subprocess.run(['kubectl', 'kustomize', str(ROOT / 'deploy/k8s/base')],
                         capture_output=True, text=True, check=True).stdout
    docs = [d for d in yaml.safe_load_all(out) if d]
    target_ports = {}
    for svc in (d for d in docs if d['kind'] == 'Service'):
        for port in svc['spec'].get('ports', []):
            target_ports.setdefault(svc['metadata']['name'], set()).add(
                port.get('targetPort', port['port']) if isinstance(port.get('targetPort', 0), int) else port['port'])
    workloads = {}
    for d in docs:
        if d['kind'] not in ('Deployment', 'StatefulSet', 'Job'):
            continue
        pod = d['spec']['template']['spec']
        container = pod['containers'][0]
        name = d['metadata']['name']
        workloads[name] = {'image': container['image'],
                           'images': [c['image'] for c in pod.get('initContainers', []) + pod['containers']],
                           'env': {e['name'] for e in container.get('env', [])},
                           'ports': target_ports.get(name, set())}
    return workloads


def main():
    compose, k8s = compose_services(), kubernetes_workloads()
    problems = image_pins(compose, k8s)
    unused = set(ALLOWED)
    for name, c in compose.items():
        kname = RENAMED.get(name, name)
        k = k8s.pop(kname, None)
        if k is None:
            problems.append(f'{name}: in compose.yaml but not in deploy/k8s/base')
            continue
        if c['built']:
            suffix = BUILT_AS.get(name, name if name != 'operator' else 'dxos-controller')
            if not re.fullmatch(rf'ghcr\.io/[^/]+/opendx-(dxos-)?{re.escape(suffix)}:.+', k['image']):
                problems.append(f'{name}: built from source in compose, but k8s runs {k["image"]}')
        elif c['image'] != k['image']:
            problems.append(f'{name}: image {c["image"]} in compose, {k["image"]} in k8s')
        missing = c['ports'] - k['ports']
        if missing:
            problems.append(f'{name}: container port {sorted(missing)} published in compose, no k8s Service port')
        if name in SKIP_ENV:
            continue
        for var in sorted(c['env'] ^ k['env']):
            side = 'compose' if var in c['env'] else 'k8s'
            if (name, var) in ALLOWED:
                unused.discard((name, var))
            else:
                problems.append(f'{name}: {var} only in {side}; add it to the other side or to ALLOWED with a reason')
    for kname in k8s:
        problems.append(f'{kname}: in deploy/k8s/base but not in compose.yaml')
    for entry in sorted(unused):
        problems.append(f'{entry[0]}: ALLOWED entry for {entry[1]} no longer needed; remove it')
    for p in problems:
        print('[parity] ' + p, file=sys.stderr)
    if not problems:
        print(f'[parity] compose.yaml and deploy/k8s/base agree on {len(compose)} services')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
