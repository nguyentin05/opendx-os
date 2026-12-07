# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""scripts/seed-models.py reads its slots from the environment and is re-runnable."""

import contextlib
import importlib.util
import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('seed_models', ROOT / 'scripts/seed-models.py')
seed = importlib.util.module_from_spec(spec)
# dataclasses look the module up by name while the class is created.
sys.modules['seed_models'] = seed
spec.loader.exec_module(seed)

HOSTED = {
    'AI_LLM_MODEL': 'chat-model', 'AI_LLM_ENDPOINT': 'https://models.example.org/v1',
    'AI_LLM_EXECUTION': 'hosted', 'AI_LLM_PROTOCOL': 'openai', 'AI_LLM_API_KEY': 'secret-key',
    'AI_EMBEDDING_MODEL': 'embed-model', 'AI_EMBEDDING_ENDPOINT': 'https://models.example.org/v1',
    'AI_EMBEDDING_EXECUTION': 'HOSTED', 'AI_EMBEDDING_PROTOCOL': 'openai',
    'AI_EMBEDDING_API_KEY': 'secret-key', 'AI_EMBEDDING_DIMENSION': '4096',
}


class FakeApi:
    """Records calls and answers like the AI Management API."""

    def __init__(self, probe='SUCCEEDED'):
        self.calls, self.probe = [], probe

    def must(self, method, path, body=None, timeout=30):
        self.calls.append((method, path, body))
        if path == '/providers':
            return {'id': 'p-1'}
        if path == '/models':
            return {'revision': f'r-{len(self.calls)}'}
        if path.endswith('/probe'):
            return {'state': self.probe}
        return None


def run(api, slots, switches, registry):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ok = seed.apply(api, slots, switches, registry)
    return ok, out.getvalue()


EMPTY = {'providers': [], 'models': [], 'slots': [], 'processing_settings': {
    'allow_hosted_personal': False, 'allow_hosted_application': False}}
PROTOCOLS = [
    {'name': 'openai', 'purposes': ['LLM', 'EMBEDDING', 'VLM']},
    {'name': 'cohere', 'purposes': ['EMBEDDING', 'RERANKER']},
]


class ReadSlots(unittest.TestCase):
    def test_declared_slots_only_with_defaults(self):
        slots = seed.read_slots(HOSTED)
        self.assertEqual([s.purpose for s in slots], ['LLM', 'EMBEDDING'])
        llm, embedding = slots
        self.assertEqual((llm.execution, llm.dimension, llm.input_chars, llm.output_tokens),
                         ('HOSTED', None, 24000, 1024))
        self.assertEqual(embedding.dimension, 4096)

    def test_missing_variables_are_named(self):
        with self.assertRaisesRegex(ValueError, 'AI_EMBEDDING_DIMENSION'):
            seed.read_slots({k: v for k, v in HOSTED.items() if k != 'AI_EMBEDDING_DIMENSION'})
        with self.assertRaisesRegex(ValueError, 'AI_LLM_ENDPOINT'):
            seed.read_slots({k: v for k, v in HOSTED.items() if k != 'AI_LLM_ENDPOINT'})
        with self.assertRaisesRegex(ValueError, 'AI_LLM_OUTPUT_TOKENS'):
            seed.read_slots(HOSTED | {'AI_LLM_OUTPUT_TOKENS': 'many'})
        with self.assertRaisesRegex(ValueError, 'HOSTED or LOCAL'):
            seed.read_slots(HOSTED | {'AI_LLM_EXECUTION': 'cloud'})

    def test_switches_only_when_set(self):
        self.assertEqual(seed.read_switches({}), {})
        self.assertEqual(seed.read_switches({'AI_ALLOW_HOSTED_PERSONAL': 'true'}),
                         {'allow_hosted_personal': True})
        with self.assertRaisesRegex(ValueError, 'true or false'):
            seed.read_switches({'AI_ALLOW_HOSTED_APPLICATION': 'maybe'})


class EnvFile(unittest.TestCase):
    def test_file_then_shell_ai_variables(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '.env.models'
            path.write_text('# comment\nAI_LLM_MODEL=from-file\nAI_LLM_PROTOCOL=openai\n')
            env = seed.read_env_file(path, {'AI_LLM_MODEL': 'from-shell', 'POSTGRES_PORT': '5432'})
        self.assertEqual(env, {'AI_LLM_MODEL': 'from-shell', 'AI_LLM_PROTOCOL': 'openai'})

    def test_missing_file_reads_the_shell_only(self):
        self.assertEqual(seed.read_env_file(Path('/nonexistent/.env.models'), {'AI_X': '1'}), {'AI_X': '1'})


class Apply(unittest.TestCase):
    def test_fresh_registry_shares_one_provider_and_binds_after_probes(self):
        api = FakeApi()
        ok, out = run(api, seed.read_slots(HOSTED), {'allow_hosted_personal': True}, EMPTY)
        self.assertTrue(ok)
        methods = [(m, p) for m, p, _ in api.calls]
        self.assertEqual(methods.count(('POST', '/providers')), 1)
        self.assertEqual(methods.count(('POST', '/models')), 2)
        self.assertIn(('PUT', '/slots/LLM'), methods)
        self.assertIn(('PUT', '/slots/EMBEDDING'), methods)
        self.assertEqual(api.calls[-1], ('PATCH', '/processing-settings', {'allow_hosted_personal': True}))
        for _, path, _ in api.calls:
            if path.startswith('/slots/'):
                purpose = path.rsplit('/', 1)[1]
                probe = next(i for i, c in enumerate(api.calls) if c[1].startswith(f'/models/{purpose}/'))
                self.assertLess(probe, api.calls.index(next(c for c in api.calls if c[1] == path)))
        self.assertNotIn('secret-key', out)

    def test_second_run_changes_nothing(self):
        registry = {
            'providers': [{'id': 'p-1', 'name': 'models.example.org', 'endpoint': 'https://models.example.org/v1',
                           'execution': 'HOSTED', 'protocol': 'openai', 'enabled': True, 'has_api_key': True}],
            'models': [
                {'revision': 'r-llm', 'provider_id': 'p-1', 'purpose': 'LLM', 'name': 'chat-model',
                 'dimension': None, 'input_chars': 24000, 'output_tokens': 1024},
                {'revision': 'r-emb', 'provider_id': 'p-1', 'purpose': 'EMBEDDING', 'name': 'embed-model',
                 'dimension': 4096, 'input_chars': 24000, 'output_tokens': 1024}],
            'slots': [{'purpose': 'LLM', 'revision': 'r-llm'}, {'purpose': 'EMBEDDING', 'revision': 'r-emb'}],
            'processing_settings': {'allow_hosted_personal': True, 'allow_hosted_application': False},
        }
        api = FakeApi()
        ok, out = run(api, seed.read_slots(HOSTED), {'allow_hosted_personal': True}, registry)
        self.assertTrue(ok)
        self.assertEqual(api.calls, [])
        self.assertIn('already bound', out)

    def test_changed_model_gets_a_new_revision(self):
        registry = EMPTY | {
            'providers': [{'id': 'p-1', 'name': 'models.example.org', 'endpoint': 'https://models.example.org/v1',
                           'execution': 'HOSTED', 'protocol': 'openai', 'enabled': True, 'has_api_key': True}],
            'models': [{'revision': 'r-old', 'provider_id': 'p-1', 'purpose': 'LLM', 'name': 'chat-model',
                        'dimension': None, 'input_chars': 24000, 'output_tokens': 512}],
        }
        api = FakeApi()
        run(api, seed.read_slots({k: v for k, v in HOSTED.items() if 'EMBEDDING' not in k}), {}, registry)
        self.assertEqual([(m, p) for m, p, _ in api.calls][0], ('POST', '/models'))

    def test_failed_probe_leaves_the_slot_unbound(self):
        api = FakeApi(probe='UNCERTAIN')
        ok, out = run(api, seed.read_slots(HOSTED), {}, EMPTY)
        self.assertFalse(ok)
        self.assertFalse(any(p.startswith('/slots/') for _, p, _ in api.calls))
        self.assertIn('UNCERTAIN', out)

    def test_dry_run_calls_nothing(self):
        ok, out = run(None, seed.read_slots(HOSTED), {'allow_hosted_application': True}, EMPTY)
        self.assertTrue(ok)
        self.assertIn('add provider models.example.org', out)
        self.assertIn('allow_hosted_application=true', out)

    def test_published_protocols_are_accepted(self):
        api = FakeApi()
        ok, _ = run(api, seed.read_slots(HOSTED), {}, EMPTY | {'protocols': PROTOCOLS})
        self.assertTrue(ok)
        self.assertIn(('POST', '/providers'), [(m, p) for m, p, _ in api.calls])

    def test_unknown_protocol_is_reported_before_writing(self):
        slots = seed.read_slots(HOSTED | {'AI_LLM_PROTOCOL': 'grpc'})
        api = FakeApi()
        ok, out = run(api, slots, {}, EMPTY | {'protocols': PROTOCOLS})
        self.assertFalse(ok)
        self.assertIn("protocol 'grpc' is not served by this gateway", out)
        self.assertEqual(api.calls, [])

    def test_protocol_without_the_purpose_is_reported(self):
        slots = seed.read_slots(HOSTED | {'AI_LLM_PROTOCOL': 'cohere'})
        api = FakeApi()
        ok, out = run(api, slots, {}, EMPTY | {'protocols': PROTOCOLS})
        self.assertFalse(ok)
        self.assertIn("protocol 'cohere' serves EMBEDDING, RERANKER, not LLM", out)
        self.assertEqual(api.calls, [])

    def test_dry_run_reports_an_unusable_protocol(self):
        slots = seed.read_slots(HOSTED | {'AI_LLM_PROTOCOL': 'grpc'})
        ok, out = run(None, slots, {}, EMPTY | {'protocols': PROTOCOLS})
        self.assertFalse(ok)
        self.assertIn("protocol 'grpc' is not served by this gateway", out)
        self.assertNotIn('add provider', out)


if __name__ == '__main__':
    unittest.main()
