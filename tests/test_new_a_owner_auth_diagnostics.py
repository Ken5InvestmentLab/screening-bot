import copy
import datetime
import unittest
from weak_early_beta.new_a import owner_auth_diagnostics as auth


class OwnerAuthDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.datetime(2026, 12, 23, 8, tzinfo=datetime.timezone.utc)
        self.value = dict(schema='NEW_A_HOST_OWNER_AUTH_OBSERVATION_V1', observed_at=self.now.isoformat(),
            source_commit='a' * 40, version_id='test-version',
            deployed_at=(self.now - datetime.timedelta(seconds=1)).isoformat(),
            owner_identity=dict(configured_discord_id='123456789012345678', profile_id='123456789012345678',
                owner_only_enabled=True, binding_source='EXACT_CURRENT_WORKER_VERSION_PLAIN_TEXT',
                profile_source='DISCORD_OFFICIAL_USER_GET', version_id='test-version'),
            access=dict(status=403, authorized=False, reason='owner_only'))
        self.url = ('https://discord.com/oauth2/authorize?client_id=123456789012345678&response_type=code'
                    '&redirect_uri=https%3A%2F%2Ftentei-kyokuchi-cloud.ipo-ken5-5489.workers.dev%2Fauth%2Fcallback'
                    '&scope=identify+guilds.members.read&state=retained-server-state')

    def check(self, action):
        result = auth.diagnose(self.value, now=self.now)
        self.assertEqual(result['action'], action)
        self.assertFalse(result['workflow_complete'])
        self.assertFalse(result['daily_start_authorized'])
        self.assertFalse(result['notification_authorized'])
        self.assertEqual(result['external_writes'], 0)
        return result

    def test_owner_denial_routes_only_to_existing_normal_oauth(self):
        self.assertEqual(self.check('open_existing_oauth_login')['login_url'], auth.ORIGIN + '/auth/login')

    def test_only_unique_observed_id_can_select_a_saved_account(self):
        self.value.update(oauth_url=self.url, oauth_url_source='NORMAL_SERVER_AUTH_LOGIN_REDIRECT',
            saved_accounts=[dict(discord_id='999999999999999999', identity_source='OBSERVED_NORMAL_ACCOUNT_UI'),
                            dict(discord_id='123456789012345678', identity_source='OBSERVED_NORMAL_ACCOUNT_UI')])
        self.check('select_existing_owner_account')
        for accounts in ([], [dict(username='Ken5')], [dict(discord_id='999999999999999999')],
                         [dict(discord_id='123456789012345678', identity_source='UNVERIFIED_CACHE')]):
            with self.subTest(accounts=accounts):
                self.value['saved_accounts'] = accounts
                self.check('manual_owner_authentication')

    def test_scope_expansion_wrong_redirect_and_modified_state_are_not_approved(self):
        for url in (self.url.replace('guilds.members.read', 'guilds.members.read+email'),
                    self.url.replace('discord.com', 'example.invalid'),
                    self.url.replace('%2Fauth%2Fcallback', '%2Fother'),
                    self.url.replace('retained-server-state', ''),
                    self.url.replace('identify+', 'identify+identify+')):
            with self.subTest(url=url):
                self.value.update(oauth_url=url, oauth_url_source='NORMAL_SERVER_AUTH_LOGIN_REDIRECT')
                self.check('hold')

    def test_password_personal_confirmation_and_service_failure_stay_incomplete(self):
        for field in ('requires_password', 'requires_personal_confirmation'):
            self.value[field] = True
            self.check('manual_owner_authentication')
            del self.value[field]
        for code in (429, 500, 502, 503, 504):
            self.value['access']['status'] = code
            self.check('hold')

    def test_stale_identity_other_owner_and_disabled_owner_gate_are_rejected(self):
        for key, bad in (('profile_id', '999999999999999999'), ('owner_only_enabled', False),
                         ('binding_source', 'UNVERIFIED'), ('version_id', 'old-version')):
            with self.subTest(key=key):
                original = copy.deepcopy(self.value)
                self.value['owner_identity'][key] = bad
                self.check('read_fresh_identity')
                self.value = original
        self.value['observed_at'] = (self.now - datetime.timedelta(minutes=6)).isoformat()
        self.check('read_fresh_identity')

    def test_actual_fresh_paired_primary_routes_are_required_after_login(self):
        self.value['access'] = dict(status=200, authorized=True)
        self.check('observe_fresh_routes')
        self.value['route_evidence_source'] = 'D1_PRIMARY_PROTECTED_OWNER_OBSERVATIONS'
        self.value['protected_owner_observations'] = [dict(route=route, status=200, strategy='A_BASE',
            api_contract_verified=int(route.endswith('/access')), version_id='test-version',
            source_commit='a' * 40, observed_at_ms=int(self.now.timestamp() * 1000)) for route in auth.ROUTES]
        self.assertTrue(self.check('continue_normal_acceptance')['ready'])
        for change in ('stale', 'old-version', 'missing', 'failed-contract', 'prior-deployment'):
            with self.subTest(change=change):
                original = copy.deepcopy(self.value)
                if change == 'stale':
                    self.value['protected_owner_observations'][0]['observed_at_ms'] -= 1000000
                elif change == 'old-version':
                    self.value['protected_owner_observations'][0]['version_id'] = 'other'
                elif change == 'missing':
                    self.value['protected_owner_observations'].pop()
                elif change == 'prior-deployment':
                    self.value['protected_owner_observations'][0]['observed_at_ms'] -= 2000
                else:
                    for row in self.value['protected_owner_observations']:
                        if row['route'].endswith('/access'): row['api_contract_verified'] = 0
                self.check('observe_fresh_routes')
                self.value = original


if __name__ == '__main__':
    unittest.main()
