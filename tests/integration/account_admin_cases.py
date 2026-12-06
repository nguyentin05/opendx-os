# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
"""Live account administration through the gateway (manage-people.md)."""
import json
import subprocess
import unittest
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from tests.integration import identity_cases

ROOT = Path(__file__).resolve().parents[2]


class AccountAdministrationCases(unittest.TestCase):
    http = staticmethod(identity_cases.IdentityCases.http)

    @classmethod
    def setUpClass(cls):
        from scripts.integration.environment import compose
        cls.compose = staticmethod(compose)
        cls.config = dict(line.split('=',1) for line in (ROOT/'.env.integration').read_text().splitlines() if line and not line.startswith('#'))
        cls.keycloak = 'http://localhost:' + cls.config.get('KEYCLOAK_PORT','18085')
        cls.gateway = 'http://localhost:' + cls.config.get('APISIX_GATEWAY_PORT','19080')
        cls.operator = json.loads((ROOT/'tests/fixtures/actors.json').read_text())['actors']['operator']
        # Keycloak owns role assignments (ADR 0017): map role_operator there so
        # the fixture operator's token carries it, then record its mirror row.
        cls.map_operator_role()
        cls.db("INSERT INTO core.users(id,email,display_name) VALUES('{0}','operator@integration.invalid','Integration operator') ON CONFLICT(id) DO NOTHING;\n"
               "INSERT INTO core.user_roles(user_id,role_name,granted_by) VALUES('{0}','role_operator','{0}') ON CONFLICT DO NOTHING;".format(cls.operator['sub']))

    @classmethod
    def map_operator_role(cls):
        from scripts.integration.identity import map_client_roles
        map_client_roles(cls.keycloak, cls.config, cls.operator['sub'], ['role_operator'])

    @classmethod
    def db(cls, sql):
        result = subprocess.run(cls.compose('exec','-T','postgres','psql','-v','ON_ERROR_STOP=1','-U','integration_bootstrap','-d','opendx_integration','-At'),input=sql,capture_output=True,text=True, check=False)
        if result.returncode:
            raise RuntimeError('database fixture/check failed: '+result.stderr)
        return result.stdout

    @staticmethod
    def password_grant(keycloak, username, password):
        """Sign in directly, as the suite's other cases do: Keycloak refuses a temporary password and a disabled account."""
        data = urllib.parse.urlencode({'grant_type':'password','client_id':'dxos-portal','username':username,'password':password,'scope':'openid'}).encode()
        request = urllib.request.Request(keycloak+'/realms/dxos/protocol/openid-connect/token', data, {'Content-Type':'application/x-www-form-urlencoded'})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.load(error)

    def bearer(self, token_env):
        token = json.loads((ROOT/'build/integration/tokens.json').read_text())[token_env]
        return {'Authorization': 'Bearer ' + token}

    def test_operator_creates_disables_and_audits_an_account(self):
        operator, other = self.bearer(self.operator['token_env']), self.bearer('TEST_REQUESTER_TOKEN')
        unknown = self.gateway+'/api/identity/users/'+str(uuid.uuid4())
        status, body = self.http(unknown, headers=operator)
        if status == 503 and 'not configured' in body.get('error',''):
            self.skipTest('identity administration is not configured: /api/identity/users answers 503 (set KEYCLOAK_IDENTITY_SECRET)')
        self.assertEqual(status, 404, body)
        username = 'integration-account-' + uuid.uuid4().hex[:12]
        account = {'username':username,'email':username+'@integration.invalid','first_name':'Integration','last_name':'Account'}

        status, created = self.http(self.gateway+'/api/identity/users', account, operator)
        self.assertEqual(status, 201, created)
        self.assertEqual((created['username'], created['enabled']), (username, True))
        self.assertTrue(created['temporary_password'])
        self.assertEqual(str(uuid.UUID(created['id'])), created['id'])

        self.assertEqual(self.http(self.gateway+'/api/identity/users', account, operator)[0], 409)

        status, denied = self.http(self.gateway+'/api/identity/users', dict(account, username=username+'-x', email=username+'-x@integration.invalid'), other)
        self.assertEqual(status, 403, denied)

        status, refusal = self.password_grant(self.keycloak, username, created['temporary_password'])
        self.assertEqual(status, 400, refusal)
        self.assertIn('not fully set up', refusal.get('error_description','').lower())

        status, updated = self.http(self.gateway+'/api/identity/users/'+created['id'], {'enabled':False}, operator, 'PATCH')
        self.assertEqual(status, 200, updated)
        self.assertFalse(updated['enabled'])

        status, refusal = self.password_grant(self.keycloak, username, created['temporary_password'])
        self.assertEqual(status, 400, refusal)
        self.assertIn('account disabled', refusal.get('error_description','').lower())

        audit = self.db(f"SELECT actor_id, acting_role FROM core.audit_logs WHERE action='CREATE_ACCOUNT' AND entity_id='{created['id']}'")
        self.assertEqual(audit.splitlines(), [self.operator['sub'] + '|role_operator'])
