# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Static checks for the gateway limits on the GraphQL route."""
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_PLUGINS = {'client-control', 'limit-count', 'serverless-pre-function'}


class GatewayLimits(unittest.TestCase):
    def setUp(self):
        routes = yaml.safe_load((ROOT / 'platform/apisix/apisix.yaml').read_text())['routes']
        self.route = next(route for route in routes if route['id'] == 'hasura-graphql')
        self.config = yaml.safe_load((ROOT / 'platform/apisix/config.yaml').read_text())

    def test_graphql_route_bounds_request_size_and_rate(self):
        plugins = self.route['plugins']
        self.assertEqual(plugins['client-control']['max_body_size'], 262144)
        limit = plugins['limit-count']
        self.assertEqual(limit['count'], 1200)
        self.assertEqual(limit['time_window'], 60)
        self.assertEqual(limit['policy'], 'local')
        self.assertEqual(limit['rejected_code'], 429)

    def test_json_array_bodies_are_rejected(self):
        functions = self.route['plugins']['serverless-pre-function']['functions']
        self.assertTrue(any('^%s*%[' in function for function in functions))

    def test_selection_sets_are_capped(self):
        functions = self.route['plugins']['serverless-pre-function']['functions']
        self.assertTrue(any('%b()' in f and 'sets > 100' in f for f in functions))

    def test_nul_characters_are_refused_before_hasura(self):
        # Hasura would store the text cut at the NUL character.
        functions = self.route['plugins']['serverless-pre-function']['functions']
        self.assertTrue(any('nul(req.variables' in f and '\\u0000' in f and 'return 422' in f
                            for f in functions))

    def test_plugin_defaults_are_not_restricted(self):
        enabled = self.config.get('plugins')
        if enabled is not None:
            self.assertLessEqual(REQUIRED_PLUGINS, set(enabled))



class GatewayRoutes(unittest.TestCase):
    """Timeouts, rate limits, CORS origin and response headers of every route."""

    def setUp(self):
        self.doc = yaml.safe_load((ROOT / 'platform/apisix/apisix.yaml').read_text())
        self.routes = {route['id']: route for route in self.doc['routes']}
        self.config = yaml.safe_load((ROOT / 'platform/apisix/config.yaml').read_text())

    def test_a_stopped_service_fails_fast_and_nothing_is_retried(self):
        for route in self.routes.values():
            if route['id'] == 'cap-process-effects-closed':
                continue
            upstream = route['upstream']
            self.assertEqual(upstream['timeout']['connect'], 2, route['id'])
            self.assertEqual(upstream['retries'], 0, route['id'])
        # Shorter than the idle timeouts of Hasura (30 s) and uvicorn (5 s).
        self.assertLess(self.routes['hasura-graphql']['upstream']['keepalive_pool']['idle_timeout'], 30)
        self.assertLess(self.routes['cap-ai']['upstream']['keepalive_pool']['idle_timeout'], 5)

    def test_every_public_route_is_limited_per_client_address(self):
        for route in self.routes.values():
            if route['id'] == 'cap-process-effects-closed':
                continue
            limit = route['plugins']['limit-count']
            self.assertEqual((limit.get('key_type'), limit.get('key')), ('var', 'remote_addr'), route['id'])
        http = self.config['nginx_config']['http']
        # X-Forwarded-For counts only from the configured proxy, and only the
        # address that proxy appended; by default no proxy is trusted.
        self.assertEqual((http['real_ip_header'], http['real_ip_recursive']), ('X-Forwarded-For', 'off'))
        self.assertEqual(http['real_ip_from'], ['${{APISIX_TRUSTED_PROXY:=127.0.0.1/32}}'])

    def test_only_the_platform_realm_is_forwarded(self):
        self.assertEqual(self.routes['keycloak-oidc']['uris'], ['/realms/dxos', '/realms/dxos/*'])
        self.assertNotIn('uri', self.routes['keycloak-oidc'])

    def test_effect_route_answers_without_forwarding(self):
        plugins = self.routes['cap-process-effects-closed']['plugins']
        # response-rewrite would forward the request and only replace the answer.
        self.assertNotIn('response-rewrite', plugins)
        self.assertIn('return 404', plugins['serverless-pre-function']['functions'][0])

    def test_cors_allows_the_configured_ui_origin_only(self):
        for route in self.routes.values():
            if 'cors' in route['plugins']:
                self.assertEqual(route['plugins']['cors']['allow_origins'],
                                 '${{DXOS_APP_URL:=http://localhost:5173}}', route['id'])
                self.assertFalse(route['plugins']['cors'].get('allow_credential', False), route['id'])

    def test_api_answers_carry_nosniff_and_no_store(self):
        rewrite = self.doc['global_rules'][0]['plugins']['response-rewrite']
        self.assertEqual(rewrite['headers']['set'], {'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})
        self.assertEqual(rewrite['vars'], [['uri', '~~', '^/(api/|v1/graphql$)']])


class TelemetryPlugins(unittest.TestCase):
    """The gateway exports traces and scrapes metrics on the internal network."""

    def setUp(self):
        self.config = yaml.safe_load((ROOT / 'platform/apisix/config.yaml').read_text())
        self.routes = yaml.safe_load((ROOT / 'platform/apisix/apisix.yaml').read_text())['routes']

    def test_plugins_are_loaded_with_a_collector_address_and_scrape_port(self):
        self.assertIn('opentelemetry', self.config['plugins'])
        self.assertIn('prometheus', self.config['plugins'])
        collector = self.config['plugin_attr']['opentelemetry']['collector']['address']
        self.assertIn('OTEL_COLLECTOR_ADDRESS', collector)
        export = self.config['plugin_attr']['prometheus']['export_addr']
        self.assertEqual(export['port'], 9091)
        for route in self.routes:
            self.assertIn('opentelemetry', route['plugins'], route['id'])
            self.assertIn('prometheus', route['plugins'], route['id'])
            # Off unless OTEL_APISIX_SAMPLER turns it on: without a Collector every export would log an error.
            self.assertEqual(route['plugins']['opentelemetry']['sampler']['name'],
                             '${{OTEL_APISIX_SAMPLER:=always_off}}', route['id'])


if __name__ == '__main__':
    unittest.main()
