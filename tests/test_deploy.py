# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""Check deploy/: the apply script's boundary and the rendered manifests, without a cluster."""
import contextlib
import importlib.util
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'deploy/k8s/apply.sh'
SECRETS = re.search(r'SECRETS=\(\n(.*?)\n\)', SCRIPT.read_text(), re.S).group(1).split()

# Records every call and keeps the files passed with --from-file / --from-env-file.
FAKE_KUBECTL = '''#!/usr/bin/env python3
import os, pathlib, shutil, sys
args = sys.argv[1:]
out = pathlib.Path(os.environ['CAPTURE'])
with open(out / 'calls', 'a') as log:
    log.write(' '.join(args) + '\\n')
for arg in args:
    for flag in ('--from-file=', '--from-env-file='):
        if arg.startswith(flag):
            path = arg[len(flag):].split('=', 1)[-1]
            shutil.copy(path, out / pathlib.Path(path).name)
if 'apply' in args:
    sys.stdin.read()
elif 'kustomize' in args:
    print('kind: List')
else:
    print('kind: Stub')
'''


def env_file(directory, **overrides):
    values = {key: 'A1b2C3d4E5f6G7h8' + key.replace('_', '') for key in SECRETS}
    values['AI_MODEL_MASTER_KEY'] = 'A' * 43 + '='  # Fernet-shaped, as init-env.sh writes
    values.update(overrides)
    values = {k: v for k, v in values.items() if v is not None}  # None leaves the key out
    path = Path(directory) / 'deploy.env'
    path.write_text('# comment\n' + ''.join(f'{k}={v}\n' for k, v in values.items()))
    return path


class ApplyScript(unittest.TestCase):
    def run_script(self, directory, env):
        capture = Path(directory) / 'capture'
        capture.mkdir()
        kubectl = Path(directory) / 'kubectl'
        kubectl.write_text(FAKE_KUBECTL)
        kubectl.chmod(0o755)
        result = subprocess.run(
            [str(SCRIPT), str(ROOT / 'deploy/k8s/overlays/eks'), str(env)],
            capture_output=True, text=True,
            env={**os.environ, 'KUBECTL': str(kubectl), 'CAPTURE': str(capture)},
        )
        return result, capture

    def test_refuses_development_defaults_before_touching_the_cluster(self):
        for key, bad in [('KEYCLOAK_ADMIN_PASSWORD', 'admin'),
                         ('S3_ACCESS_KEY_ID', 'change-me-local-s3-access-key'),
                         ('KESTRA_PASSWORD', 'change-me-local-kestra'),
                         ('KESTRA_PASSWORD', None),
                         ('HASURA_ADMIN_SECRET', ''),
                         ('AI_MODEL_MASTER_KEY', 'A' * 44)]:
            with self.subTest(key=key), tempfile.TemporaryDirectory() as directory:
                result, capture = self.run_script(directory, env_file(directory, **{key: bad}))
                self.assertEqual(result.returncode, 1)
                self.assertIn(key, result.stderr)
                self.assertFalse((capture / 'calls').exists())

    def test_creates_only_the_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            env = env_file(directory)
            result, capture = self.run_script(directory, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            calls = (capture / 'calls').read_text()
            for name in ('dxos-secrets', 'seaweedfs-s3', 'dxos-operator-config'):
                self.assertIn(f' {name} ', calls)
            # ConfigMaps are committed manifests now, not built by the script.
            self.assertNotIn('create configmap', calls)
            self.assertIn(f'kustomize {ROOT / "deploy/k8s/overlays/eks"}\n', calls)

            secrets = dict(l.split('=', 1) for l in (capture / 'secrets.env').read_text().split())
            self.assertEqual(set(secrets), set(SECRETS))
            s3 = (capture / 's3.json').read_text()
            self.assertNotIn('${', s3)
            self.assertIn(secrets['S3_ACCESS_KEY_ID'], s3)
            self.assertIn(secrets['S3_SECRET_ACCESS_KEY'], s3)
            self.assertIn('@postgres.dxos.svc:5432/dxos_db', (capture / 'operator.env').read_text())
            # Without the optional KEDA password, no dxos-keda; the setup Jobs run again.
            self.assertNotIn('dxos-keda', calls)
            self.assertIn('delete job keycloak-master keda-setup', calls)
            self.assertLess(calls.index('delete job'), calls.index('kustomize'))

    def test_creates_the_keda_secret_when_given(self):
        with tempfile.TemporaryDirectory() as directory:
            env = env_file(directory)
            env.write_text(env.read_text() + 'KEDA_DATABASE_PASSWORD=K3daK3daK3daK3daK3da\n')
            result, capture = self.run_script(directory, env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(' dxos-keda ', (capture / 'calls').read_text())
            self.assertEqual((capture / 'keda.env').read_text(), 'KEDA_DATABASE_PASSWORD=K3daK3daK3daK3daK3da\n')
        with tempfile.TemporaryDirectory() as directory:
            env = env_file(directory)
            env.write_text(env.read_text() + 'KEDA_DATABASE_PASSWORD=short\n')
            result, capture = self.run_script(directory, env)
            self.assertEqual(result.returncode, 1)
            self.assertIn('KEDA_DATABASE_PASSWORD', result.stderr)


class GeneratedConfigMaps(unittest.TestCase):
    """The ConfigMaps are generated from platform/, the only copy of the configuration."""

    def test_committed_manifests_are_up_to_date(self):
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/k8s/render-configmaps.py'), '--check'],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_configmaps_hold_no_credentials(self):
        # Secrets come only from dxos-secrets: no ConfigMap carries a development
        # default, and Kestra has no fallback login password.
        for path in (ROOT / 'deploy/k8s').rglob('configmap.yaml'):
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertNotRegex(path.read_text(), r'change-me|dxos_s3_')
        kestra = (ROOT / 'deploy/k8s/base/platform/kestra/configmap.yaml').read_text()
        self.assertIn('password: "${KESTRA_PASSWORD}"', kestra)

    def test_ai_runtime_uses_file_service_without_package_dispatch(self):
        overlay = yaml.safe_load((ROOT / 'deploy/compose/compose.yaml').read_text())
        services = overlay['services']
        self.assertNotIn('knowledge-dispatcher', services)
        self.assertNotIn('package-artifacts', overlay.get('volumes', {}))
        self.assertIn('RAG_INTERNAL_AI_URL', services['cap-process']['environment'])
        self.assertTrue(services['cap-process']['environment']['RAG_APP_KNOWLEDGE_UPLOAD_ENABLED']
                        .endswith(':-false}'))
        realm = yaml.safe_load((ROOT / 'platform/keycloak/realm-export.json').read_text())
        self.assertNotIn('dxos-rag-dispatcher', {client['clientId'] for client in realm['clients']})

    def test_postgres_seed_restores_the_compose_layout(self):
        doc = yaml.safe_load((ROOT / 'deploy/k8s/base/platform/postgres/configmap.yaml').read_text())
        restored = {key.replace('__', '/'): text for key, text in doc['data'].items()}
        base = ROOT / 'platform/postgres'
        expected = {f.name: f for f in (base / 'init').iterdir()}
        expected.update({str(f.relative_to(base)): f for top in ('capabilities', 'migrations')
                         for f in (base / top).rglob('*') if f.is_file()})
        self.assertEqual(set(restored), set(expected))
        for path, f in expected.items():
            # Byte for byte: the migration ledger checksums whole files.
            self.assertEqual(restored[path], f.read_text(), path)

    def test_configuration_keeps_everything_but_the_license_header(self):
        doc = yaml.safe_load((ROOT / 'deploy/k8s/base/platform/apisix/configmap.yaml').read_text())
        for key in ('apisix.yaml', 'config.yaml'):
            source = (ROOT / 'platform/apisix' / key).read_text()
            data = doc['data'][key]
            self.assertNotIn('SPDX-License-Identifier', data)
            self.assertTrue(source.endswith(data), key)
        # APISIX standalone mode loads apisix.yaml only once it sees the closing marker.
        self.assertEqual(doc['data']['apisix.yaml'].rstrip().splitlines()[-1], '#END')


class AiDeployment(unittest.TestCase):
    """The Python AI runtime deploys like Compose's deploy/compose/compose.yaml: PostgreSQL with
    pgvector and PGMQ, an Alembic Job before the API and worker serve, the AI secrets,
    and the two knowledge clients declared enabled in the realm."""

    @classmethod
    def setUpClass(cls):
        def load(name):
            return yaml.safe_load((ROOT / f'deploy/k8s/base/capabilities/cap-ai/{name}').read_text())
        cls.migration = load('migration-job.yaml')
        cls.api = load('deployment.yaml')
        cls.worker = load('worker-deployment.yaml')

    @staticmethod
    def container(spec, name):
        return next(c for c in spec['containers'] if c['name'] == name)

    @staticmethod
    def env(container):
        return {e['name']: e for e in container.get('env', [])}

    def test_migration_runs_before_the_api_and_worker_serve(self):
        # The API and worker hold their Pods on an init container that reads the
        # image's Alembic head and waits for cap_ai.alembic_version to match it.
        for workload in (self.api, self.worker):
            wait = workload['spec']['template']['spec']['initContainers'][0]
            script = wait['command'][-1]
            self.assertIn('ScriptDirectory.from_config', script)
            self.assertIn('cap_ai.alembic_version', script)
            self.assertIn('time.sleep', script)
        # The one Job reaches the head, as the administrator.
        migrate = self.env(self.container(self.migration['spec']['template']['spec'], 'ai-migrate'))
        self.assertEqual(self.migration['spec']['template']['spec']['containers'][0]['command'],
                         ['alembic', 'upgrade', 'head'])
        self.assertIn('AI_MIGRATION_DATABASE_URL', migrate)
        self.assertIn('AI_BROKER_DATABASE_PASSWORD', migrate)

    def test_api_and_worker_use_their_own_logins(self):
        api = self.env(self.container(self.api['spec']['template']['spec'], 'cap-ai'))
        worker = self.env(self.container(self.worker['spec']['template']['spec'], 'cap-ai-worker'))
        self.assertIn('dxos_ai_api', api['DATABASE_URL']['value'])
        self.assertIn('dxos_ai_worker', worker['DATABASE_URL']['value'])
        for env in (api, worker):
            self.assertIn('pgmq://dxos_ai_broker:', env['AI_BROKER_URL']['value'])
            self.assertIn('AI_MODEL_MASTER_KEY', env)
        self.assertIn('RAG_WORKER_CLIENT_SECRET', worker)
        self.assertIn('RAG_INTERNAL_FILE_URL', worker)

    def test_postgres_runs_the_pgvector_image_with_the_ai_logins(self):
        kustomization = yaml.safe_load((ROOT / 'deploy/k8s/base/kustomization.yaml').read_text())
        postgres = [i for i in kustomization['images'] if i['name'] == 'opendx-postgres']
        self.assertEqual(postgres, [{'name': 'opendx-postgres',
                                     'newName': 'ghcr.io/nguyentin05/opendx-postgres', 'newTag': 'main'}])
        statefulset = yaml.safe_load((ROOT / 'deploy/k8s/base/platform/postgres/statefulset.yaml').read_text())
        pod = statefulset['spec']['template']['spec']
        self.assertEqual(pod['containers'][0]['image'], 'opendx-postgres')
        self.assertEqual(pod['initContainers'][0]['image'], 'opendx-postgres')
        env = self.env(pod['containers'][0])
        for key in ('AI_DATABASE_PASSWORD', 'AI_WORKER_DATABASE_PASSWORD', 'AI_BROKER_DATABASE_PASSWORD'):
            self.assertEqual(env[key]['valueFrom']['secretKeyRef'], {'name': 'dxos-secrets', 'key': key})

    def test_knowledge_clients_ship_enabled_with_environment_secrets(self):
        realm = json.loads((ROOT / 'platform/keycloak/realm-export.json').read_text())
        clients = {c['clientId']: c for c in realm['clients']}
        for client_id, variable in (('dxos-rag-worker', 'RAG_WORKER_CLIENT_SECRET'),
                                    ('dxos-file-service', 'RAG_FILE_CLIENT_SECRET')):
            client = clients[client_id]
            self.assertIs(client['enabled'], True, client_id)
            self.assertIs(client['serviceAccountsEnabled'], True, client_id)
            self.assertIs(client['publicClient'], False, client_id)
            self.assertEqual(client['secret'], '${' + variable + '}', client_id)

    def test_keycloak_gets_both_secrets_and_refuses_to_start_without_them(self):
        deployment = yaml.safe_load((ROOT / 'deploy/k8s/base/platform/keycloak/deployment.yaml').read_text())
        env = self.env(self.container(deployment['spec']['template']['spec'], 'keycloak'))
        for key in ('RAG_WORKER_CLIENT_SECRET', 'RAG_FILE_CLIENT_SECRET'):
            self.assertEqual(env[key]['valueFrom']['secretKeyRef'], {'name': 'dxos-secrets', 'key': key})
        self.assertEqual(deployment['spec']['template']['spec']['containers'][0]['command'],
                         ['/bin/bash', '/opt/dxos/start.sh'])  # a ConfigMap file has no execute bit
        script = (ROOT / 'platform/keycloak/start.sh').read_text()
        for variable in ('RAG_WORKER_CLIENT_SECRET', 'RAG_FILE_CLIENT_SECRET'):
            self.assertIn(variable, script)
        self.assertIn('exit 1', script)
        self.assertIn('kc.sh', script)


def load_parity():
    spec = importlib.util.spec_from_file_location('parity', ROOT / 'scripts/k8s/check-compose-parity.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is not installed')
class ComposeParity(unittest.TestCase):
    """deploy/compose/compose.yaml and deploy/k8s/base must not drift apart."""

    def run_with(self, change):
        parity = load_parity()
        services = parity.compose_services()
        change(services, parity)
        parity.compose_services = lambda: services
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = parity.main()
        return code, err.getvalue()

    def test_current_tree_agrees(self):
        code, err = self.run_with(lambda services, parity: None)
        self.assertEqual(code, 0, err)

    def test_reports_each_kind_of_drift(self):
        cases = {
            'image': lambda s, p: s['keycloak'].update(image='quay.io/keycloak/keycloak:26.1'),
            'NEW_SETTING only in compose': lambda s, p: s['cap-hr']['env'].add('NEW_SETTING'),
            'not in deploy/k8s/base': lambda s, p: s.update(mailer={'image': 'mailhog', 'built': False,
                                                                    'env': set(), 'ports': set()}),
            'no longer needed': lambda s, p: s['keycloak']['env'].add('KC_PROXY_HEADERS'),
            'clamav/clamav:1.4 is not pinned by digest': lambda s, p: s['clamav'].update(image='clamav/clamav:1.4'),
            'postgres is pinned differently': lambda s, p: setattr(
                p, 'base_images', lambda: {'platform/postgres/image/Dockerfile': 'postgres:17-alpine@sha256:' + '0' * 64}),
            'kestra/kestra is pinned differently': lambda s, p: s['kestra'].update(
                image=s['kestra']['image'].split('@')[0] + '@sha256:' + '1' * 64),
        }
        for expected, change in cases.items():
            with self.subTest(expected):
                code, err = self.run_with(change)
                self.assertEqual(code, 1)
                self.assertIn(expected, err)


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is not installed')
class RenderedManifests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = subprocess.run(['kubectl', 'kustomize', str(ROOT / 'deploy/k8s/overlays/eks')],
                             capture_output=True, text=True, check=True).stdout
        cls.docs = [d for d in yaml.safe_load_all(out) if d]

    def kinds(self, kind):
        return [d for d in self.docs if d['kind'] == kind]

    def test_base_has_nothing_provider_specific(self):
        # Provider settings belong in an overlay, so the base runs on any cluster.
        base = subprocess.run(['kubectl', 'kustomize', str(ROOT / 'deploy/k8s/base')],
                              capture_output=True, text=True, check=True).stdout.lower()
        for marker in ('amazonaws', 'alb.ingress', 'ebs.csi', 'eks.', 'gke.', 'azure', 'storageclassname'):
            self.assertNotIn(marker, base)

    def test_no_secret_is_rendered(self):
        self.assertEqual(self.kinds('Secret'), [])

    def test_workloads_read_only_what_apply_sh_creates(self):
        created = {c['metadata']['name'] for c in self.kinds('ConfigMap')}
        for workload in self.kinds('Deployment') + self.kinds('StatefulSet') + self.kinds('Job'):
            spec = workload['spec']['template']['spec']
            for container in spec.get('containers', []) + spec.get('initContainers', []):
                for env in container.get('env', []):
                    ref = env.get('valueFrom', {})
                    if 'secretKeyRef' in ref:
                        self.assertEqual(ref['secretKeyRef']['name'], 'dxos-secrets')
                        self.assertIn(ref['secretKeyRef']['key'], SECRETS)
                    if 'configMapKeyRef' in ref:
                        self.assertTrue(ref['configMapKeyRef']['name'].startswith('dxos-public-'))
            for volume in spec.get('volumes', []):
                if 'configMap' in volume:
                    self.assertIn(volume['configMap']['name'], created)
                if 'secret' in volume:
                    self.assertEqual(volume['secret']['secretName'], 'seaweedfs-s3')

    def test_workloads_are_hardened(self):
        # The image's start script prepares its directories as root (clamav/deployment.yaml).
        starts_as_root = {'clamav'}
        for workload in self.kinds('Deployment') + self.kinds('StatefulSet') + self.kinds('Job'):
            name = workload['metadata']['name']
            with self.subTest(name):
                pod = workload['spec']['template']['spec']
                context = pod.get('securityContext', {})
                self.assertEqual(context.get('seccompProfile'), {'type': 'RuntimeDefault'})
                if name not in starts_as_root:
                    self.assertTrue(context.get('runAsNonRoot'))
                    # A named image user cannot be checked by the kubelet; the controller's
                    # image already declares the numeric USER 10001:10001 (operator/Dockerfile).
                    if name != 'dxos-operator-controller-manager':
                        self.assertIsInstance(context.get('runAsUser'), int)
                for container in pod.get('containers', []) + pod.get('initContainers', []):
                    c = container.get('securityContext', {})
                    self.assertIs(c.get('allowPrivilegeEscalation'), False)
                    self.assertEqual(c.get('capabilities', {}).get('drop'), ['ALL'])
                    self.assertIs(c.get('readOnlyRootFilesystem'), True)
                    if name not in starts_as_root:
                        self.assertNotIn('add', c.get('capabilities', {}))

    def test_gateway_upstreams_exist(self):
        services = {(s['metadata']['name'], p['port']) for s in self.kinds('Service')
                    if s['metadata'].get('namespace') == 'dxos' for p in s['spec']['ports']}
        apisix = (ROOT / 'platform/apisix/apisix.yaml').read_text()
        upstreams = {(h, int(p)) for h, p in re.findall(r'"([a-z0-9-]+):(\d+)": 1', apisix)}
        # The whole platform, cap-ai included, is deployed by the base.
        self.assertEqual(upstreams - services, set())

    def test_only_the_ui_gateway_and_keycloak_are_public(self):
        backends = set()
        for rule in self.kinds('Ingress')[0]['spec']['rules']:
            for path in rule['http']['paths']:
                backends.add((path['path'], path['backend']['service']['name']))
        self.assertEqual({name for _, name in backends}, {'apisix', 'workspace-ui', 'keycloak', 'not-found'})
        self.assertIn(('/admin', 'not-found'), backends)
        self.assertIn(('/realms/master', 'not-found'), backends)


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is not installed')
class KedaComponent(unittest.TestCase):
    """components/keda (#175): opt-in; Tier 2 services and ClamAV run only while they have work,
    and the scaler never uses an administrator login."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory(dir=ROOT / 'deploy') as overlay:
            rel = lambda p: os.path.relpath(ROOT / p, overlay)
            Path(overlay, 'kustomization.yaml').write_text(
                f"resources: [{rel('deploy/k8s/overlays/eks')}]\ncomponents: [{rel('deploy/k8s/components/keda')}]\n")
            out = subprocess.run(['kubectl', 'kustomize', overlay], capture_output=True, text=True, check=True).stdout
        cls.docs = [d for d in yaml.safe_load_all(out) if d]

    def one(self, kind, name):
        return next(d for d in self.docs if d['kind'] == kind and d['metadata']['name'] == name)

    def test_keda_owns_the_clamav_replicas(self):
        self.assertNotIn('replicas', self.one('Deployment', 'clamav')['spec'])
        scaled = self.one('ScaledObject', 'clamav')['spec']
        self.assertEqual((scaled['scaleTargetRef']['name'], scaled['minReplicaCount'], scaled['maxReplicaCount']),
                         ('clamav', 0, 1))

    def test_tier_2_services_run_on_demand(self):
        for name, port, most in (('cap-hr', 8083, 1), ('cap-process', 8081, 3)):
            with self.subTest(name):
                self.assertNotIn('replicas', self.one('Deployment', name)['spec'])
                # APISIX and Kestra keep calling <name>:<port>; it now leads to the interceptor.
                entry = self.one('Service', name)['spec']
                self.assertEqual((entry['type'], entry['externalName'], entry['ports'][0]['port']),
                                 ('ExternalName', f'dxos-{name}.keda.svc.cluster.local', port))
                gate = self.one('Service', f'dxos-{name}')
                self.assertEqual((gate['metadata']['namespace'], gate['spec']['ports'][0]),
                                 ('keda', {'name': 'http', 'port': port, 'targetPort': 'proxy'}))
                app = self.one('Service', f'{name}-app')['spec']
                self.assertEqual((app['selector'], app['ports'][0]['port']), ({'app': name}, port))
                http = self.one('HTTPScaledObject', name)['spec']
                self.assertEqual((http['scaleTargetRef']['service'], http['scaleTargetRef']['port'],
                                  http['replicas']), (f'{name}-app', port, {'min': 0, 'max': most}))
        # cap-process also wakes for background work, with the scaler's own login.
        scaled = self.one('ScaledObject', 'cap-process')['spec']
        kinds = {t['type']: t['metadata'] for t in scaled['triggers']}
        self.assertEqual(kinds['external-push']['httpScaledObject'], 'cap-process')
        self.assertEqual((kinds['postgresql']['userName'], kinds['postgresql']['query']),
                         ('dxos_keda', 'SELECT keda.process_work_waiting()'))
        self.assertEqual(self.one('HTTPScaledObject', 'cap-process')['metadata']['annotations'],
                         {'httpscaledobject.keda.sh/skip-scaledobject-creation': 'true'})

    def test_scaler_uses_its_own_login(self):
        trigger = self.one('ScaledObject', 'clamav')['spec']['triggers'][0]['metadata']
        self.assertEqual(trigger['userName'], 'dxos_keda')
        self.assertEqual(trigger['query'], 'SELECT keda.files_waiting_for_scan()')
        auth = self.one('TriggerAuthentication', 'dxos-keda-postgres')['spec']['secretTargetRef']
        self.assertEqual({(a['name'], a['key']) for a in auth}, {('dxos-keda', 'KEDA_DATABASE_PASSWORD')})

    def test_setup_job_is_hardened(self):
        pod = self.one('Job', 'keda-setup')['spec']['template']['spec']
        self.assertTrue(pod['securityContext']['runAsNonRoot'])
        c = pod['containers'][0]['securityContext']
        self.assertEqual((c['allowPrivilegeEscalation'], c['readOnlyRootFilesystem'], c['capabilities']),
                         (False, True, {'drop': ['ALL']}))


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is not installed')
class EveryOverlay(unittest.TestCase):
    """Each example overlay (eks, gke, aks, onprem, and any added later) keeps the same public surface."""

    @staticmethod
    def routes(docs):
        """(host, path, backend) for every Ingress path and HTTPRoute rule."""
        out = set()
        for ingress in (d for d in docs if d['kind'] == 'Ingress'):
            for rule in ingress['spec']['rules']:
                for path in rule['http']['paths']:
                    out.add((rule['host'], path['path'], path['backend']['service']['name']))
        for route in (d for d in docs if d['kind'] == 'HTTPRoute'):
            for host in route['spec'].get('hostnames', ['*']):
                for rule in route['spec']['rules']:
                    for backend in rule.get('backendRefs', []):
                        for match in rule.get('matches', [{'path': {'value': '/'}}]):
                            out.add((host, match['path']['value'], backend['name']))
        return out

    def test_public_surface_and_storage(self):
        overlays = sorted(p.parent for p in (ROOT / 'deploy/k8s/overlays').glob('*/kustomization.yaml'))
        self.assertGreaterEqual(len(overlays), 4)
        for overlay in overlays:
            with self.subTest(overlay.name):
                out = subprocess.run(['kubectl', 'kustomize', str(overlay)],
                                     capture_output=True, text=True, check=True).stdout
                docs = [d for d in yaml.safe_load_all(out) if d]
                for entry in (d for d in docs if d['kind'] in ('Ingress', 'Gateway', 'HTTPRoute')):
                    self.assertEqual(entry['metadata'].get('namespace'), 'dxos')
                routes = self.routes(docs)
                self.assertEqual({backend for _, _, backend in routes},
                                 {'apisix', 'workspace-ui', 'keycloak', 'not-found'})
                for path in ('/admin', '/realms/master', '/'):
                    self.assertIn(('auth.example.com', path, 'not-found'), routes)
                self.assertIn(('auth.example.com', '/', 'keycloak'), routes)
                self.assertIn(('app.example.com', '/v1/graphql', 'apisix'), routes)
                # Sign-in breaks when one public origin disagrees with the hosts.
                public = next(d['data'] for d in docs if d['kind'] == 'ConfigMap'
                              and d['metadata']['name'].startswith('dxos-public'))
                auth = 'https://' + public['AUTH_HOST']
                self.assertEqual((public['KEYCLOAK_HOSTNAME'], public['DXOS_OIDC_ORIGIN'],
                                  public['OIDC_ISSUER_URL'], public['DXOS_APP_URL']),
                                 (auth, auth, auth + '/realms/dxos', 'https://' + public['APP_HOST']))
                # The gateway trusts X-Forwarded-For from one range, never from everyone.
                self.assertGreater(ipaddress.ip_network(public['APISIX_TRUSTED_PROXY']).prefixlen, 0)
                # An overlay may define the default StorageClass or use the cluster's.
                defaults = [d for d in docs if d['kind'] == 'StorageClass' and d['metadata'].get(
                    'annotations', {}).get('storageclass.kubernetes.io/is-default-class') == 'true']
                self.assertLessEqual(len(defaults), 1)


class ProductionCompose(unittest.TestCase):
    """compose.prod.yaml is compose.yaml with released images and Keycloak in
    production mode on PostgreSQL, and nothing else."""

    COMPOSE = ROOT / 'deploy/compose/compose.yaml'
    PRODUCTION = ROOT / 'deploy/compose/compose.prod.yaml'
    IMAGES = ROOT / '.github/workflows/images.yml'
    # What production Keycloak changes; everything else must match compose.yaml.
    KEYCLOAK_CHANGES = {'command', 'volumes', 'depends_on'}
    KEYCLOAK_ENVIRONMENT = {'KC_HOSTNAME', 'KC_DB', 'KC_DB_URL', 'KC_DB_USERNAME', 'KC_DB_PASSWORD',
                            'KC_PROXY_HEADERS', 'KC_HTTP_ENABLED', 'KC_CACHE'}

    def load(self, path):
        return yaml.safe_load(path.read_text())

    def built_services(self, compose):
        shared = {svc['image'] for svc in compose.values() if svc.get('build') and 'image' in svc}
        # The AI services share one image (x-ai-image), so the service that
        # builds it makes the ones without `build:` built too.
        return {name for name, svc in compose.items() if svc.get('build') or svc.get('image') in shared}

    def test_every_built_service_runs_a_released_image(self):
        compose = self.load(self.COMPOSE)['services']
        production = self.load(self.PRODUCTION)['services']
        for name in self.built_services(compose):
            with self.subTest(name):
                self.assertIn('/opendx-', production[name]['image'])
                self.assertIn('${DXOS_VERSION:?', production[name]['image'])
        for name, svc in production.items():
            self.assertNotIn('build', svc, f'{name} builds in production')

    def test_production_images_are_published(self):
        matrix = yaml.safe_load(self.IMAGES.read_text())['jobs']['build']['strategy']['matrix']['include']
        published = {entry['image'] for entry in matrix}
        for name, svc in self.load(self.PRODUCTION)['services'].items():
            match = re.search(r'/opendx-[a-z0-9-]+(?=:)', svc['image'])
            if match:
                self.assertIn(match.group(0)[1:], published, f'{name}: {svc["image"]} is not published')

    def test_keycloak_runs_in_production_mode_on_postgres(self):
        production = self.load(self.PRODUCTION)
        keycloak = production['services']['keycloak']
        self.assertEqual(keycloak['command'], 'start --import-realm')
        self.assertEqual(keycloak['environment']['KC_DB'], 'postgres')
        self.assertEqual(keycloak['environment']['KC_DB_URL'], 'jdbc:postgresql://postgres:5432/dxos_keycloak')
        self.assertEqual(keycloak['environment']['KC_DB_USERNAME'], 'dxos_keycloak')
        self.assertEqual(keycloak['environment']['KC_PROXY_HEADERS'], 'xforwarded')
        self.assertEqual(keycloak['environment']['KC_HTTP_ENABLED'], 'true')
        self.assertIn('${KEYCLOAK_HOSTNAME:?', keycloak['environment']['KC_HOSTNAME'])
        self.assertEqual(keycloak['depends_on']['keycloak-db']['condition'], 'service_completed_successfully')
        # No keycloak-data volume: the realm file and start.sh only.
        targets = {mount.split(':')[1] for mount in keycloak['volumes']}
        self.assertEqual(targets, {'/opt/keycloak/data/import/realm-export.json', '/opt/dxos/start.sh'})
        self.assertNotIn('keycloak-data', production['volumes'])

    def test_production_does_not_drift_from_compose(self):
        compose = self.load(self.COMPOSE)
        production = self.load(self.PRODUCTION)
        self.assertEqual(production['name'], compose['name'])
        self.assertEqual(set(production['services']), set(compose['services']) | {'keycloak-db'})
        self.assertEqual(set(production['volumes']), set(compose['volumes']) - {'keycloak-data'})
        for name, svc in compose['services'].items():
            with self.subTest(name):
                ours = {k: v for k, v in svc.items() if k not in ('build', 'image')}
                theirs = {k: v for k, v in production['services'][name].items() if k not in ('build', 'image')}
                if name == 'keycloak':
                    for key in self.KEYCLOAK_CHANGES:
                        ours.pop(key, None)
                        theirs.pop(key, None)
                    for env in (ours['environment'], theirs['environment']):
                        for key in self.KEYCLOAK_ENVIRONMENT:
                            env.pop(key, None)
                self.assertEqual(theirs, ours, f'{name} differs between compose.yaml and compose.prod.yaml')
                if 'image' in svc and 'build' not in svc and name not in self.built_services(compose['services']):
                    self.assertEqual(production['services'][name]['image'], svc['image'])

if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(shutil.which('kubectl'), 'kubectl is not installed')
class OtelComponent(unittest.TestCase):
    """The telemetry component is opt-in and sets every signal once enabled."""

    @classmethod
    def setUpClass(cls):
        def render(path):
            out = subprocess.run(['kubectl', 'kustomize', str(path)],
                                 capture_output=True, text=True, check=True).stdout
            return [d for d in yaml.safe_load_all(out) if d]

        cls.base = render(ROOT / 'deploy/k8s/base')
        with tempfile.TemporaryDirectory(dir=ROOT / 'deploy/k8s') as directory:
            Path(directory, 'kustomization.yaml').write_text(
                'resources:\n- ../base\ncomponents:\n- ../components/otel\n')
            cls.otel = render(Path(directory))

    @staticmethod
    def env_by_workload(docs):
        workloads = {}
        for d in docs:
            if d['kind'] == 'Deployment':
                workloads[d['metadata']['name']] = {
                    env['name'] for env in d['spec']['template']['spec']['containers'][0].get('env', [])
                }
        return workloads

    def test_base_has_no_telemetry_when_the_component_is_absent(self):
        for name, env in self.env_by_workload(self.base).items():
            self.assertFalse({v for v in env if v.startswith(('OTEL_', 'KC_TRACING', 'KESTRA_OTEL'))}, name)
        self.assertFalse(any(d['kind'] == 'ConfigMap' and d['metadata']['name'].startswith('dxos-otel')
                             for d in self.base))
        for d in self.base:
            if d['kind'] == 'Deployment':
                self.assertNotIn('prometheus.io/scrape',
                                 d['spec']['template']['metadata'].get('annotations', {}))

    def test_component_enables_every_signal(self):
        env = self.env_by_workload(self.otel)
        for service in ('identity', 'cap-hr', 'cap-process'):
            self.assertLessEqual({'OTEL_EXPORTER_OTLP_ENDPOINT', 'OTEL_SERVICE_NAME',
                                  'OTEL_RESOURCE_ATTRIBUTES'}, env[service], service)
        self.assertLessEqual({'KC_FEATURES', 'KC_TRACING_ENABLED', 'KC_TRACING_ENDPOINT',
                              'KC_METRICS_ENABLED', 'KC_LOG_CONSOLE_OUTPUT'}, env['keycloak'])
        self.assertLessEqual({'KESTRA_OTEL_ENABLED', 'KESTRA_TRACES_ROOT',
                              'KESTRA_OTLP_METRICS_ENABLED', 'OTEL_EXPORTER_OTLP_ENDPOINT'},
                             env['kestra'])
        self.assertLessEqual({'OTEL_COLLECTOR_ADDRESS', 'OTEL_APISIX_SAMPLER'}, env['apisix'])
        configmaps = {d['metadata']['name'] for d in self.otel if d['kind'] == 'ConfigMap'}
        self.assertTrue(any(name.startswith('dxos-otel') for name in configmaps))
        annotations = {d['metadata']['name']: d['spec']['template']['metadata'].get('annotations', {})
                       for d in self.otel if d['kind'] == 'Deployment'}
        for name in ('apisix', 'keycloak', 'dxos-operator-controller-manager'):
            self.assertEqual(annotations[name].get('prometheus.io/scrape'), 'true', name)
